from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import Base, get_db
from app.main import app
from app.models import CloudVideoJob, Job, Project, User, UserMonthlyQuota
from app.services import auth as auth_service


@pytest.fixture
def auth_client(monkeypatch) -> Generator[TestClient, None, None]:
    monkeypatch.setattr(auth_service, "settings", SimpleNamespace(
        auth_secret_key="test-secret-key-long-enough-for-hmac-signing",
        auth_access_token_minutes=30, auth_password_min_length=12, app_env="development",
    ))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def register(client: TestClient, email="person@example.com", password="Correct-Horse-77"):
    return client.post("/api/auth/register", json={"email": email, "password": password})


def token(client: TestClient, email="person@example.com", password="Correct-Horse-77"):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def test_registration_hashes_password_and_never_exposes_hash(auth_client):
    response = register(auth_client, " Person@Example.com ")
    assert response.status_code == 201
    assert response.json()["email"] == "person@example.com"
    assert "password_hash" not in response.json()
    db = app.dependency_overrides[get_db]()
    session = next(db)
    try:
        user = session.scalar(select(User).where(User.email == "person@example.com"))
        assert user and user.password_hash != "Correct-Horse-77" and user.password_hash.startswith("$argon2")
    finally:
        session.close()


def test_duplicate_registration_and_invalid_password(auth_client):
    assert register(auth_client).status_code == 201
    duplicate = register(auth_client, "PERSON@example.com")
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "EMAIL_ALREADY_REGISTERED"
    invalid = register(auth_client, "other@example.com", "short")
    assert invalid.status_code == 422
    assert invalid.json()["detail"]["code"] == "INVALID_PASSWORD"


def test_login_and_invalid_credentials(auth_client):
    register(auth_client)
    good = auth_client.post("/api/auth/login", json={"email": "person@example.com", "password": "Correct-Horse-77"})
    assert good.status_code == 200 and good.json()["token_type"] == "bearer"
    assert "password_hash" not in good.json()["user"]
    bad = auth_client.post("/api/auth/login", json={"email": "person@example.com", "password": "Wrong-Password-22"})
    assert bad.status_code == 401


def test_authenticated_quota_usage_contract(auth_client):
    register(auth_client)
    headers = {"Authorization": f"Bearer {token(auth_client)}"}
    usage = auth_client.get("/api/auth/usage", headers=headers)
    assert usage.status_code == 200
    assert usage.json()["quota_limit"] == 2
    assert usage.json()["successful_jobs"] == 0
    assert usage.json()["remaining_jobs"] == 2
    assert len(usage.json()["month_utc"]) == 7


def test_expired_and_invalid_tokens_are_rejected(auth_client):
    register(auth_client)
    expired = jwt.encode({"sub": register_user_id(auth_client), "exp": datetime.now(timezone.utc) - timedelta(seconds=1)}, auth_service.settings.auth_secret_key, algorithm="HS256")
    for bearer in ["garbage", expired]:
        response = auth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {bearer}"})
        assert response.status_code == 401
        assert response.json()["detail"]["code"] == "AUTHENTICATION_REQUIRED"


def test_project_routes_require_authentication_in_production(auth_client):
    auth_service.settings.app_env = "production"
    assert auth_client.get("/api/projects").status_code == 401
    response = auth_client.post("/api/projects", json={"title": "anonymous"})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "AUTHENTICATION_REQUIRED"


def register_user_id(client):
    return client.get("/api/auth/me", headers={"Authorization": f"Bearer {token(client)}"}).json()["id"]


def test_project_scene_job_and_cloud_job_are_owner_scoped(auth_client):
    register(auth_client)
    first_token = token(auth_client)
    first_headers = {"Authorization": f"Bearer {first_token}"}
    project = auth_client.post("/api/projects", headers=first_headers, json={"title": "Private"}).json()
    dbgen = app.dependency_overrides[get_db]()
    db = next(dbgen)
    try:
        scene = __import__("app.models", fromlist=["Scene"]).Scene(project_id=project["id"], number=1, description="desc", visual_prompt="prompt")
        local_job = Job(project_id=project["id"])
        cloud_job = CloudVideoJob(owner_id=project_owner(db, project["id"]), project_id=project["id"], provider_id="none", quota_month_utc="2026-11")
        db.add_all([scene, local_job, cloud_job])
        db.commit()
        scene_id, local_job_id, cloud_job_id = scene.id, local_job.id, cloud_job.id
    finally:
        db.close()
    register(auth_client, "other@example.com")
    other_headers = {"Authorization": f"Bearer {token(auth_client, 'other@example.com')}"}
    assert auth_client.get(f"/api/projects/{project['id']}", headers=other_headers).status_code == 404
    assert auth_client.patch(f"/api/projects/{project['id']}/scenes/{scene_id}", headers=other_headers, json={"description": "changed", "visual_prompt": "a sufficiently descriptive prompt", "duration_seconds": 5}).status_code == 404
    assert auth_client.get(f"/api/jobs/{local_job_id}", headers=other_headers).status_code == 404
    assert auth_client.get(f"/api/video/cloud/jobs/{cloud_job_id}", headers=other_headers).status_code == 404
    assert auth_client.get(f"/api/video/cloud/job-records/{cloud_job_id}", headers=other_headers).status_code == 404
    own_records = auth_client.get("/api/video/cloud/job-records", headers=first_headers)
    assert own_records.status_code == 200
    assert [row["id"] for row in own_records.json()] == [cloud_job_id]


def project_owner(db: Session, project_id: str) -> str:
    return db.scalar(select(Project.owner_id).where(Project.id == project_id))
