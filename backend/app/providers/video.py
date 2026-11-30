from abc import ABC, abstractmethod
from typing import Protocol

from app.schemas.video import ProviderJob, VideoCapabilities, VideoGenerationRequest


VERIFIED_FREE_CLOUD_PROVIDER_IDS: frozenset[str] = frozenset()
PAID_PROVIDER_IDS: frozenset[str] = frozenset({"replicate", "fal", "fal.ai", "runway"})


class VideoProviderError(RuntimeError):
    code = "VIDEO_PROVIDER_ERROR"
    http_status = 502


class ProviderConfigurationMissing(VideoProviderError):
    code = "VIDEO_PROVIDER_NOT_CONFIGURED"
    http_status = 503


class ProviderUnavailable(VideoProviderError):
    code = "VIDEO_PROVIDER_UNAVAILABLE"
    http_status = 503


class FreeQuotaExhausted(VideoProviderError):
    code = "VIDEO_FREE_QUOTA_EXHAUSTED"
    http_status = 429


class UnsupportedVideoInput(VideoProviderError):
    code = "VIDEO_UNSUPPORTED_INPUT"
    http_status = 422


class VideoGenerationFailed(VideoProviderError):
    code = "VIDEO_GENERATION_FAILED"
    http_status = 502


class InvalidVideoOutput(VideoProviderError):
    code = "VIDEO_INVALID_OUTPUT"
    http_status = 502


class ProviderNetworkError(VideoProviderError):
    code = "VIDEO_PROVIDER_NETWORK_ERROR"
    http_status = 502


class VideoProvider(Protocol):
    """Async contract implemented by a cloud provider after free eligibility review."""

    provider_id: str

    async def availability(self) -> bool: ...

    def capabilities(self) -> VideoCapabilities: ...

    async def submit_text_to_video(self, request: VideoGenerationRequest) -> ProviderJob: ...

    async def submit_image_to_video(
        self, request: VideoGenerationRequest, image: bytes, content_type: str
    ) -> ProviderJob: ...

    async def get_job_status(self, provider_job_id: str) -> ProviderJob: ...

    async def retrieve_video(self, provider_job_id: str) -> bytes: ...


class VideoProviderRegistry:
    """Production registry starts empty and accepts only explicitly verified free providers."""

    def __init__(self, verified_provider_ids: frozenset[str] = VERIFIED_FREE_CLOUD_PROVIDER_IDS) -> None:
        self.verified_provider_ids = verified_provider_ids
        self._providers: dict[str, VideoProvider] = {}

    def register(self, provider: VideoProvider) -> None:
        provider_id = provider.provider_id.strip().lower()
        if provider_id in PAID_PROVIDER_IDS:
            raise ValueError(f"Paid video provider '{provider_id}' is not permitted.")
        if provider_id not in self.verified_provider_ids or not getattr(provider, "free_tier_eligibility_verified", False):
            raise ValueError(f"Video provider '{provider_id}' has no verified free eligibility and cannot be registered.")
        self._providers[provider_id] = provider

    def get(self, provider_id: str) -> VideoProvider | None:
        return self._providers.get(provider_id.strip().lower())

    def clear(self) -> None:
        self._providers.clear()


video_provider_registry = VideoProviderRegistry()


def validate_provider_selection(enabled: bool, provider_id: str) -> None:
    """Reject paid and unverified selections; an empty selection remains not configured."""
    normalized = provider_id.strip().lower()
    if normalized in PAID_PROVIDER_IDS:
        raise ValueError(f"Paid video provider '{normalized}' is not permitted.")
    if normalized and normalized != "none" and normalized not in VERIFIED_FREE_CLOUD_PROVIDER_IDS:
        raise ValueError(f"Video provider '{normalized}' has no verified free eligibility and is not permitted.")


class FreeOnlyVideoProvider(ABC):
    """Convenience base class that makes eligibility an explicit provider declaration."""

    provider_id: str
    free_tier_eligibility_verified: bool = False

    @abstractmethod
    async def availability(self) -> bool: ...

    @abstractmethod
    def capabilities(self) -> VideoCapabilities: ...

    @abstractmethod
    async def submit_text_to_video(self, request: VideoGenerationRequest) -> ProviderJob: ...

    @abstractmethod
    async def submit_image_to_video(
        self, request: VideoGenerationRequest, image: bytes, content_type: str
    ) -> ProviderJob: ...

    @abstractmethod
    async def get_job_status(self, provider_job_id: str) -> ProviderJob: ...

    @abstractmethod
    async def retrieve_video(self, provider_job_id: str) -> bytes: ...
