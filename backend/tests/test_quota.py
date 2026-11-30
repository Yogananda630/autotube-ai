from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import CloudVideoJob, Project, User, UserMonthlyQuota
from app.services.quota import JobAlreadyRunning, QuotaExceeded, mark_completed, mark_failed, reserve_job, utc_month


def quota_db(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'quota.db'}", connect_args={"check_same_thread": False, "timeout": 15})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory.begin() as db:
        user = User(email=f"{uuid4()}@example.com", password_hash="test")
        project = Project(title="quota", owner=user)
        db.add_all([user, project])
    return engine, factory, user.id, project.id


def test_quota_reservation_exhaustion_and_failed_job_release(tmp_path):
    engine, factory, user_id, project_id = quota_db(tmp_path)
    with factory() as db:
        job = reserve_job(db, owner_id=user_id, project_id=project_id, provider_id="mock", quota_limit=1)
        try:
            reserve_job(db, owner_id=user_id, project_id=project_id, provider_id="mock", quota_limit=1)
            assert False, "second concurrent/account reservation should be rejected"
        except JobAlreadyRunning:
            pass
        mark_failed(db, job, "VIDEO_GENERATION_FAILED")
        assert job.quota_state == "released"
        retry = reserve_job(db, owner_id=user_id, project_id=project_id, provider_id="mock", quota_limit=1)
        assert retry.status == "PENDING"
    engine.dispose()


def test_concurrent_quota_reservations_are_atomic(tmp_path):
    engine, factory, user_id, project_id = quota_db(tmp_path)
    def attempt():
        with factory() as db:
            try:
                reserve_job(db, owner_id=user_id, project_id=project_id, provider_id="mock", quota_limit=1)
                return "reserved"
            except (QuotaExceeded, JobAlreadyRunning):
                return "rejected"
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: attempt(), range(2)))
    assert outcomes.count("reserved") == 1
    assert outcomes.count("rejected") == 1
    engine.dispose()


def test_monthly_quota_uses_utc_calendar_boundary_and_new_month_is_available(tmp_path):
    assert utc_month(datetime(2026, 12, 1, 0, 30, tzinfo=timezone.utc)) == "2026-12"
    assert utc_month(datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc)) == "2026-11"
    engine, factory, user_id, project_id = quota_db(tmp_path)
    with factory() as db:
        previous = reserve_job(db, owner_id=user_id, project_id=project_id, provider_id="mock", quota_limit=1, now=datetime(2026, 11, 30, 23, 59, tzinfo=timezone.utc))
        mark_completed(db, previous, "cloud-videos/previous.mp4")
        new = reserve_job(db, owner_id=user_id, project_id=project_id, provider_id="mock", quota_limit=1, now=datetime(2026, 12, 1, 0, 1, tzinfo=timezone.utc))
        assert new.quota_month_utc == "2026-12"
    engine.dispose()


def test_successful_jobs_exhaust_monthly_quota(tmp_path):
    engine, factory, user_id, project_id = quota_db(tmp_path)
    with factory() as db:
        job = reserve_job(db, owner_id=user_id, project_id=project_id, provider_id="mock", quota_limit=1)
        mark_completed(db, job, "cloud-videos/valid.mp4")
        try:
            reserve_job(db, owner_id=user_id, project_id=project_id, provider_id="mock", quota_limit=1)
            assert False, "successful job must consume quota"
        except QuotaExceeded:
            pass
    engine.dispose()
