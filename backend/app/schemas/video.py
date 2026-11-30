from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class VideoCapabilities(BaseModel):
    text_to_video: bool = False
    image_to_video: bool = False
    reference_images: bool = False
    supported_resolutions: list[str] = Field(default_factory=list)
    supported_durations_seconds: list[int] = Field(default_factory=list)


class VideoProviderStatus(BaseModel):
    provider_id: str
    configured: bool
    available: bool
    free_tier_eligibility_verified: bool
    text_to_video_supported: bool
    image_to_video_supported: bool
    reference_image_supported: bool
    supported_resolutions: list[str]
    supported_durations: list[int]
    message: str


class VideoGenerationRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=5000)
    resolution: str
    duration_seconds: int = Field(ge=1, le=3600)


class ImageVideoGenerationRequest(VideoGenerationRequest):
    image_base64: str = Field(min_length=1, max_length=17_000_000)
    content_type: str


class ProjectVideoGenerationRequest(VideoGenerationRequest):
    project_id: str = Field(min_length=36, max_length=36)


class ProjectImageVideoGenerationRequest(ImageVideoGenerationRequest):
    project_id: str = Field(min_length=36, max_length=36)


class CloudJobOut(BaseModel):
    id: str
    project_id: str
    provider_id: str
    provider_job_id: str | None
    status: str
    created_at: datetime
    completed_at: datetime | None
    failure_code: str | None
    quota_state: str


class ProviderJob(BaseModel):
    provider_job_id: str
    status: Literal["queued", "running", "succeeded", "failed"]
    message: str | None = None
    cloud_job_id: str | None = None
