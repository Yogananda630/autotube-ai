from collections.abc import Iterable

from app.core.config import Settings, settings
from app.providers.video import (
    FreeQuotaExhausted,
    InvalidVideoOutput,
    ProviderConfigurationMissing,
    ProviderNetworkError,
    ProviderUnavailable,
    UnsupportedVideoInput,
    VideoGenerationFailed,
    VideoProvider,
    VideoProviderError,
    video_provider_registry,
)
from app.schemas.video import ProviderJob, VideoCapabilities, VideoGenerationRequest, VideoProviderStatus


SUPPORTED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_REFERENCE_IMAGE_BYTES = 12 * 1024 * 1024


def validate_mp4_bytes(data: bytes) -> None:
    """Reject truncated or non-MP4 output; require a structurally valid ftyp/moov/mdat."""
    if not isinstance(data, bytes) or len(data) < 24:
        raise InvalidVideoOutput("Provider returned an empty or truncated video file.")
    offset = 0
    boxes: set[bytes] = set()
    while offset + 8 <= len(data):
        size = int.from_bytes(data[offset : offset + 4], "big")
        box_type = data[offset + 4 : offset + 8]
        header_size = 8
        if size == 1:
            if offset + 16 > len(data):
                raise InvalidVideoOutput("Provider returned a truncated MP4 box header.")
            size = int.from_bytes(data[offset + 8 : offset + 16], "big")
            header_size = 16
        elif size == 0:
            size = len(data) - offset
        if size < header_size or offset + size > len(data):
            raise InvalidVideoOutput("Provider returned an MP4 with invalid box lengths.")
        boxes.add(box_type)
        offset += size
    if offset != len(data) or not {b"ftyp", b"moov", b"mdat"}.issubset(boxes):
        raise InvalidVideoOutput("Provider output is not a complete MP4 video (ftyp, moov, and mdat are required).")


class CloudVideoService:
    """Free-only async facade. Production has no provider registered until eligibility is verified."""

    def __init__(
        self,
        provider: VideoProvider | None = None,
        config: Settings | None = None,
        verified_provider_ids: Iterable[str] | None = None,
    ) -> None:
        config = settings if config is None else config
        self.provider = provider
        self.config = config
        if self.provider is None and config.video_cloud_enabled:
            self.provider = video_provider_registry.get(config.video_cloud_provider)
        self.verified_provider_ids = frozenset(
            video_provider_registry.verified_provider_ids if verified_provider_ids is None else verified_provider_ids
        )

    def _eligibility_verified(self) -> bool:
        return bool(
            self.provider
            and self.provider.provider_id in self.verified_provider_ids
            and getattr(self.provider, "free_tier_eligibility_verified", False)
        )

    async def status(self) -> VideoProviderStatus:
        provider_id = self.config.video_cloud_provider if self.config.video_cloud_enabled else "none"
        caps = self.provider.capabilities() if self.provider else VideoCapabilities()
        eligible = self._eligibility_verified()
        configured = bool(
            self.config.video_cloud_enabled
            and self.provider
            and self.config.video_cloud_provider == self.provider.provider_id
            and self.config.video_cloud_api_key
            and eligible
        )
        available = False
        if configured:
            try:
                available = bool(await self.provider.availability())
            except Exception:
                available = False
        if not self.config.video_cloud_enabled:
            message = "Free cloud video generation is disabled."
        elif provider_id == "none" or not self.provider:
            message = "No verified free cloud video provider is registered or configured."
        elif not eligible:
            message = "The selected provider has not passed free-tier eligibility verification; it is disabled."
        elif not self.config.video_cloud_api_key:
            message = "Provider credentials are missing; set VIDEO_CLOUD_API_KEY in the backend environment."
        elif not available:
            message = "The verified free provider is configured but currently unavailable."
        else:
            message = "Verified free provider is available. Generation still requires provider job and MP4 validation."
        return VideoProviderStatus(
            provider_id=provider_id,
            configured=configured,
            available=available,
            free_tier_eligibility_verified=eligible,
            text_to_video_supported=bool(caps.text_to_video and eligible),
            image_to_video_supported=bool(caps.image_to_video and eligible),
            reference_image_supported=bool(caps.reference_images and eligible),
            supported_resolutions=caps.supported_resolutions if eligible else [],
            supported_durations=caps.supported_durations_seconds if eligible else [],
            message=message,
        )

    async def _require_provider(self) -> VideoProvider:
        status = await self.status()
        if not self.config.video_cloud_enabled or not self.provider or not status.configured:
            raise ProviderConfigurationMissing(status.message)
        if not status.available:
            raise ProviderUnavailable(status.message)
        return self.provider

    async def _submit(self, method: str, request: VideoGenerationRequest, image: bytes | None = None, content_type: str | None = None) -> ProviderJob:
        provider = await self._require_provider()
        caps = provider.capabilities()
        if request.resolution not in caps.supported_resolutions or request.duration_seconds not in caps.supported_durations_seconds:
            raise UnsupportedVideoInput("The requested resolution or duration is not supported by this provider.")
        if method == "text" and not caps.text_to_video:
            raise UnsupportedVideoInput("Text-to-video is not supported by this provider.")
        if method == "image":
            if not caps.image_to_video:
                raise UnsupportedVideoInput("Image-to-video is not supported by this provider.")
            if not caps.reference_images:
                raise UnsupportedVideoInput("Reference images are not supported by this provider.")
            if not image or not content_type or content_type.lower() not in SUPPORTED_IMAGE_TYPES:
                raise UnsupportedVideoInput("A JPEG, PNG, or WebP reference image is required.")
            if len(image) > MAX_REFERENCE_IMAGE_BYTES:
                raise UnsupportedVideoInput("Reference images must be 12 MB or smaller.")
            signatures = {
                "image/jpeg": image.startswith(b"\xff\xd8\xff"),
                "image/png": image.startswith(b"\x89PNG\r\n\x1a\n"),
                "image/webp": len(image) >= 12 and image[:4] == b"RIFF" and image[8:12] == b"WEBP",
            }
            if not signatures[content_type.lower()]:
                raise UnsupportedVideoInput("Reference image content does not match its declared JPEG, PNG, or WebP type.")
        try:
            if method == "text":
                job = await provider.submit_text_to_video(request)
            else:
                job = await provider.submit_image_to_video(request, image or b"", content_type or "")
        except VideoProviderError:
            raise
        except Exception as exc:
            raise ProviderNetworkError("Could not submit the video request to the provider.") from exc
        if job.status == "failed":
            raise VideoGenerationFailed(job.message or "The provider reported that video generation failed.")
        return job

    async def submit_text_to_video(self, request: VideoGenerationRequest) -> ProviderJob:
        return await self._submit("text", request)

    async def submit_image_to_video(self, request: VideoGenerationRequest, image: bytes, content_type: str) -> ProviderJob:
        return await self._submit("image", request, image, content_type)

    async def get_job_status(self, provider_job_id: str) -> ProviderJob:
        provider = await self._require_provider()
        try:
            job = await provider.get_job_status(provider_job_id)
        except VideoProviderError:
            raise
        except Exception as exc:
            raise ProviderNetworkError("Could not retrieve the provider job status.") from exc
        return job

    async def retrieve_video(self, provider_job_id: str) -> bytes:
        provider = await self._require_provider()
        job = await self.get_job_status(provider_job_id)
        if job.status != "succeeded":
            raise VideoGenerationFailed("The provider job has not completed successfully; no video is available.")
        try:
            data = await provider.retrieve_video(provider_job_id)
        except VideoProviderError:
            raise
        except Exception as exc:
            raise ProviderNetworkError("Could not retrieve the generated video from the provider.") from exc
        validate_mp4_bytes(data)
        return data


async def cloud_video_status() -> dict:
    """Status view for the configured production provider (currently fail-closed)."""
    service = CloudVideoService()
    if service.provider is None and settings.video_cloud_enabled and settings.video_cloud_provider == "none":
        status = VideoProviderStatus(
            provider_id="none", configured=False, available=False,
            free_tier_eligibility_verified=False, text_to_video_supported=False,
            image_to_video_supported=False, reference_image_supported=False,
            supported_resolutions=[], supported_durations=[],
            message="No verified free cloud video provider is currently registered or configured.",
        )
        return status.model_dump()
    return (await service.status()).model_dump()
