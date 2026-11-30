from datetime import datetime, timezone
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app.core.config import settings
from app.database import SessionLocal
from app.models import CloudVideoJob, UserMonthlyQuota


class QuotaExceeded(Exception):
    pass


class JobAlreadyRunning(Exception):
    pass


def utc_month(now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc).strftime("%Y-%m")


def reserve_job(db: Session, *, owner_id: str, project_id: str, provider_id: str, quota_limit: int | None = None, now: datetime | None = None) -> CloudVideoJob:
    month = utc_month(now)
    limit = quota_limit if quota_limit is not None else settings.video_monthly_success_quota
    # SQLite serializes writers before we read quota, making reservation atomic across requests.
    if db.bind and db.bind.dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    else:
        db.begin()
    try:
        running = db.scalar(select(CloudVideoJob.id).where(CloudVideoJob.owner_id == owner_id, CloudVideoJob.status.in_(["PENDING", "RUNNING"])))
        if running:
            raise JobAlreadyRunning
        quota = db.scalar(select(UserMonthlyQuota).where(UserMonthlyQuota.user_id == owner_id, UserMonthlyQuota.month_utc == month))
        if not quota:
            quota = UserMonthlyQuota(user_id=owner_id, month_utc=month, reserved_count=0, successful_count=0)
            db.add(quota)
            db.flush()
        if quota.successful_count + quota.reserved_count >= limit:
            raise QuotaExceeded
        quota.reserved_count += 1
        job = CloudVideoJob(owner_id=owner_id, project_id=project_id, provider_id=provider_id, status="PENDING", quota_month_utc=month, quota_state="reserved")
        db.add(job)
        db.commit()
        db.refresh(job)
        return job
    except Exception:
        db.rollback()
        raise


def mark_failed(db: Session, job: CloudVideoJob, failure_code: str) -> CloudVideoJob:
    quota = db.scalar(select(UserMonthlyQuota).where(UserMonthlyQuota.user_id == job.owner_id, UserMonthlyQuota.month_utc == job.quota_month_utc))
    if job.quota_state == "reserved" and quota:
        quota.reserved_count = max(0, quota.reserved_count - 1)
        job.quota_state = "released"
    job.status = "FAILED"
    job.failure_code = failure_code
    job.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    return job


def mark_completed(db: Session, job: CloudVideoJob, output_ref: str) -> CloudVideoJob:
    quota = db.scalar(select(UserMonthlyQuota).where(UserMonthlyQuota.user_id == job.owner_id, UserMonthlyQuota.month_utc == job.quota_month_utc))
    if job.quota_state != "reserved" or not quota:
        raise RuntimeError("Cloud job has no active quota reservation.")
    quota.reserved_count = max(0, quota.reserved_count - 1)
    quota.successful_count += 1
    job.quota_state = "consumed"
    job.status = "COMPLETED"
    job.output_storage_ref = output_ref
    job.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    return job
