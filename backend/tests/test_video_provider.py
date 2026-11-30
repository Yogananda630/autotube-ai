import asyncio
from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.providers import comfyui
from app.providers.video import (
    FreeQuotaExhausted,
    InvalidVideoOutput,
    ProviderConfigurationMissing,
    ProviderNetworkError,
    ProviderUnavailable,
    UnsupportedVideoInput,
    VideoProviderRegistry,
    VideoGenerationFailed,
    validate_provider_selection,
)
from app.schemas.video import ProviderJob, VideoCapabilities, VideoGenerationRequest
from app.services import cloud_video
from app.services.cloud_video import CloudVideoService


def make_config(*, enabled=True, provider="test-free", api_key="test-secret"):
    return SimpleNamespace(video_cloud_enabled=enabled, video_cloud_provider=provider, video_cloud_api_key=api_key)


def mp4_bytes():
    def box(kind: bytes, payload: bytes) -> bytes:
        return (len(payload) + 8).to_bytes(4, "big") + kind + payload

    return box(b"ftyp", b"isom\x00\x00\x02\x00isom") + box(b"moov", b"\x00\x00\x00\x08free") + box(b"mdat", b"video")


class MockFreeProvider:
    provider_id = "test-free"
    free_tier_eligibility_verified = True

    def __init__(self, *, available=True, capabilities=None, submit_error=None, job_status="queued", video=None):
        self.is_available = available
        self.caps = capabilities or VideoCapabilities(
            text_to_video=True, image_to_video=True, reference_images=True,
            supported_resolutions=["720p"], supported_durations_seconds=[5],
        )
        self.submit_error = submit_error
        self.job_status = job_status
        self.video = mp4_bytes() if video is None else video

    async def availability(self):
        return self.is_available

    def capabilities(self):
        return self.caps

    async def submit_text_to_video(self, request):
        if self.submit_error:
            raise self.submit_error
        return ProviderJob(provider_job_id="mock-job-1", status=self.job_status)

    async def submit_image_to_video(self, request, image, content_type):
        return ProviderJob(provider_job_id="mock-job-2", status="queued")

    async def get_job_status(self, provider_job_id):
        return ProviderJob(provider_job_id=provider_job_id, status=self.job_status)

    async def retrieve_video(self, provider_job_id):
        return self.video


def service(provider=None, *, enabled=True, api_key="test-secret", verified=True):
    provider = provider or MockFreeProvider()
    verified_ids = {provider.provider_id} if verified else set()
    return CloudVideoService(provider, make_config(enabled=enabled, api_key=api_key), verified_ids)


REQUEST = VideoGenerationRequest(prompt="A paper boat crosses a quiet stream at dusk.", resolution="720p", duration_seconds=5)


def test_missing_configuration_and_credentials_are_rejected():
    disabled = service(enabled=False)
    with pytest.raises(ProviderConfigurationMissing):
        asyncio.run(disabled.submit_text_to_video(REQUEST))

    missing_credentials = service(api_key="")
    with pytest.raises(ProviderConfigurationMissing, match="credentials are missing"):
        asyncio.run(missing_credentials.submit_text_to_video(REQUEST))


def test_provider_unavailable_is_not_submitted():
    unavailable = service(MockFreeProvider(available=False))
    with pytest.raises(ProviderUnavailable):
        asyncio.run(unavailable.submit_text_to_video(REQUEST))


def test_paid_and_unverified_provider_configurations_are_rejected():
    with pytest.raises(ValueError, match="Paid video provider"):
        validate_provider_selection(True, "replicate")
    with pytest.raises(ValueError, match="no verified free eligibility"):
        validate_provider_selection(True, "unknown-provider")
    with pytest.raises(ValueError, match="Paid video provider"):
        Settings(video_cloud_enabled=True, video_cloud_provider="replicate")


def test_free_eligibility_is_not_assumed_from_provider_name():
    unverified = service(verified=False)
    status = asyncio.run(unverified.status())
    assert status.free_tier_eligibility_verified is False
    assert status.configured is False
    assert status.text_to_video_supported is False
    assert "not passed" in status.message


def test_image_to_video_rejects_unsupported_capability():
    caps = VideoCapabilities(text_to_video=True, image_to_video=False, reference_images=False,
                             supported_resolutions=["720p"], supported_durations_seconds=[5])
    unsupported = service(MockFreeProvider(capabilities=caps))
    with pytest.raises(UnsupportedVideoInput, match="Image-to-video is not supported"):
        asyncio.run(unsupported.submit_image_to_video(REQUEST, b"image", "image/png"))


def test_provider_quota_and_failed_generation_are_meaningful_errors():
    quota = service(MockFreeProvider(submit_error=FreeQuotaExhausted("Daily free quota exhausted.")))
    with pytest.raises(FreeQuotaExhausted, match="Daily free quota exhausted"):
        asyncio.run(quota.submit_text_to_video(REQUEST))

    failed = service(MockFreeProvider(job_status="failed"))
    with pytest.raises(VideoGenerationFailed):
        asyncio.run(failed.submit_text_to_video(REQUEST))


def test_network_errors_are_normalized():
    network_failure = service(MockFreeProvider(submit_error=OSError("offline")))
    with pytest.raises(ProviderNetworkError):
        asyncio.run(network_failure.submit_text_to_video(REQUEST))


def test_invalid_output_is_rejected_and_valid_mp4_is_retrievable():
    invalid = service(MockFreeProvider(job_status="succeeded", video=b"not an mp4"))
    with pytest.raises(InvalidVideoOutput):
        asyncio.run(invalid.retrieve_video("mock-job-1"))

    valid = service(MockFreeProvider(job_status="succeeded"))
    assert asyncio.run(valid.retrieve_video("mock-job-1")) == mp4_bytes()


def test_provider_status_api_reports_mocked_verified_free_provider(monkeypatch):
    mock = MockFreeProvider()
    registry = VideoProviderRegistry(frozenset({mock.provider_id}))
    registry.register(mock)
    monkeypatch.setattr(cloud_video, "video_provider_registry", registry)
    monkeypatch.setattr(cloud_video, "settings", make_config())

    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        status = client.get("/api/providers").json()["video_cloud"]

    assert status["provider_id"] == "test-free"
    assert status["configured"] is True
    assert status["available"] is True
    assert status["free_tier_eligibility_verified"] is True
    assert status["text_to_video_supported"] is True
    assert status["image_to_video_supported"] is True
    assert status["reference_image_supported"] is True
    assert status["supported_resolutions"] == ["720p"]
    assert status["supported_durations"] == [5]
    assert "test-secret" not in str(status)


def test_cloud_generation_api_returns_explicit_not_configured_error():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database import Base, get_db
    from app.models import Project
    from app.services import auth as auth_service

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(auth_service, "settings", SimpleNamespace(auth_secret_key="test-secret-key-long-enough-for-hmac-signing", auth_access_token_minutes=30, auth_password_min_length=12, app_env="development"))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = override_db

    with TestClient(app) as client:
        user_response = client.post("/api/auth/register", json={"email": "cloud@example.com", "password": "Correct-Horse-77"})
        assert user_response.status_code == 201
        login = client.post("/api/auth/login", json={"email": "cloud@example.com", "password": "Correct-Horse-77"}).json()
        headers = {"Authorization": f"Bearer {login['access_token']}"}
        project = client.post("/api/projects", headers=headers, json={"title": "cloud"}).json()
        response = client.post("/api/video/cloud/jobs/text", headers=headers, json={**REQUEST.model_dump(), "project_id": project["id"]})

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "VIDEO_PROVIDER_NOT_CONFIGURED"
    assert "disabled" in response.json()["detail"]["message"]
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()
    monkeypatch.undo()


def test_local_comfyui_cannot_report_ready_in_production(monkeypatch):
    monkeypatch.setattr(comfyui, "settings", SimpleNamespace(app_env="production"))
    monkeypatch.setattr(comfyui.ComfyUIProvider, "status", lambda self: {"id": "comfyui", "ready": True, "message": "Ready"})

    status = comfyui.provider_status()

    assert status["ready"] is False
    assert status["public_cloud_eligible"] is False
    assert "disabled in production" in status["message"]
