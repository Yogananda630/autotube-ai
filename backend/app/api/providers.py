import base64
import binascii
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.database import get_db
from app.models import CloudVideoJob, Project, User
from app.providers.comfyui import provider_status
from app.providers.video import VideoProviderError, ProviderConfigurationMissing
from app.schemas.video import CloudJobOut, ProjectImageVideoGenerationRequest, ProjectVideoGenerationRequest, ProviderJob, VideoGenerationRequest
from app.services.cloud_video import CloudVideoService, cloud_video_status
from app.services.auth import current_user
from app.services.quota import JobAlreadyRunning, QuotaExceeded, mark_completed, mark_failed, reserve_job
import urllib.error
import urllib.request

router = APIRouter(tags=["providers"])


def _video_error(error: VideoProviderError) -> HTTPException:
    return HTTPException(status_code=error.http_status, detail={"code": error.code, "message": str(error)})

def _ollama_status() -> dict:
    configured = bool(settings.ai_provider == "ollama" and settings.ollama_model)
    if not configured:
        return {"id": "ollama", "label": "Ollama local language model", "configured": False, "connected": False, "model": settings.ollama_model or None, "message": "Set OLLAMA_MODEL and start Ollama to enable local AI. The studio currently uses a clearly labeled local outline fallback."}
    try:
        request = urllib.request.Request(settings.ollama_base_url + "/api/tags")
        with urllib.request.urlopen(request, timeout=1.5) as response:
            connected = response.status == 200
        return {"id": "ollama", "label": "Ollama local language model", "configured": True, "connected": connected, "model": settings.ollama_model, "message": "Connected." if connected else "Ollama did not respond."}
    except (urllib.error.URLError, TimeoutError):
        return {"id": "ollama", "label": "Ollama local language model", "configured": True, "connected": False, "model": settings.ollama_model, "message": "Configured, but Ollama did not respond. Start the local Ollama service."}

@router.get("/providers")
async def providers():
    return {"ai": _ollama_status(), "video": provider_status(), "video_cloud": await cloud_video_status(), "outline": {"id": "local_outline", "label": "Local script outline", "configured": True, "message": "Sentence grouping only; this is not AI analysis."}, "audio": {"id": "none", "label": "Narration and subtitles", "configured": False, "message": "No compatible TTS or subtitle engine is configured."}}

@router.get("/models")
def models():
    return {"language_model": settings.ollama_model or None, "video_workflow": bool(settings.comfyui_workflow_path), "available_video_capabilities": [], "message": "No video model capabilities are advertised until a compatible ComfyUI workflow is configured."}


@router.post("/video/cloud/jobs/text", status_code=status.HTTP_202_ACCEPTED, response_model=ProviderJob)
async def create_cloud_text_video(data: ProjectVideoGenerationRequest, user: User = Depends(current_user), db: Session = Depends(get_db)) -> ProviderJob:
    project = db.scalar(select(Project).where(Project.id == data.project_id, Project.owner_id == user.id))
    if not project:
        raise HTTPException(404, "Project not found")
    service = CloudVideoService()
    provider_status_value = await service.status()
    try:
        record = reserve_job(db, owner_id=user.id, project_id=project.id, provider_id=provider_status_value.provider_id)
    except JobAlreadyRunning as exc:
        raise HTTPException(409, detail={"code": "VIDEO_JOB_ALREADY_RUNNING", "message": "A cloud video job is already running for this account."}) from exc
    except QuotaExceeded as exc:
        raise HTTPException(429, detail={"code": "VIDEO_QUOTA_EXHAUSTED", "message": "Monthly successful video generation quota has been reached."}) from exc
    try:
        request = VideoGenerationRequest(prompt=data.prompt, resolution=data.resolution, duration_seconds=data.duration_seconds)
        result = await service.submit_text_to_video(request)
        record.provider_job_id = result.provider_job_id
        record.status = "RUNNING" if result.status in {"queued", "running"} else "PENDING"
        db.commit()
        result.cloud_job_id = record.id
        return result
    except VideoProviderError as exc:
        mark_failed(db, record, exc.code)
        raise _video_error(exc) from exc


@router.post("/video/cloud/jobs/image", status_code=status.HTTP_202_ACCEPTED, response_model=ProviderJob)
async def create_cloud_image_video(data: ProjectImageVideoGenerationRequest, user: User = Depends(current_user), db: Session = Depends(get_db)) -> ProviderJob:
    project = db.scalar(select(Project).where(Project.id == data.project_id, Project.owner_id == user.id))
    if not project:
        raise HTTPException(404, "Project not found")
    service = CloudVideoService()
    provider_status_value = await service.status()
    try:
        record = reserve_job(db, owner_id=user.id, project_id=project.id, provider_id=provider_status_value.provider_id)
    except JobAlreadyRunning as exc:
        raise HTTPException(409, detail={"code": "VIDEO_JOB_ALREADY_RUNNING", "message": "A cloud video job is already running for this account."}) from exc
    except QuotaExceeded as exc:
        raise HTTPException(429, detail={"code": "VIDEO_QUOTA_EXHAUSTED", "message": "Monthly successful video generation quota has been reached."}) from exc
    try:
        image = base64.b64decode(data.image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail={"code": "VIDEO_UNSUPPORTED_INPUT", "message": "image_base64 must contain valid base64 data."}) from exc
    try:
        request = VideoGenerationRequest(prompt=data.prompt, resolution=data.resolution, duration_seconds=data.duration_seconds)
        result = await service.submit_image_to_video(request, image, data.content_type)
        record.provider_job_id = result.provider_job_id
        record.status = "RUNNING" if result.status in {"queued", "running"} else "PENDING"
        db.commit()
        result.cloud_job_id = record.id
        return result
    except HTTPException as exc:
        mark_failed(db, record, (exc.detail.get("code") if isinstance(exc.detail, dict) else "VIDEO_UNSUPPORTED_INPUT"))
        raise
    except VideoProviderError as exc:
        mark_failed(db, record, exc.code)
        raise _video_error(exc) from exc


@router.get("/video/cloud/job-records", response_model=list[CloudJobOut])
def list_cloud_job_records(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[CloudVideoJob]:
    return db.scalars(select(CloudVideoJob).where(CloudVideoJob.owner_id == user.id).order_by(CloudVideoJob.created_at.desc())).all()


@router.get("/video/cloud/job-records/{cloud_job_id}", response_model=CloudJobOut)
def get_cloud_job_record(cloud_job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> CloudVideoJob:
    record = db.scalar(select(CloudVideoJob).where(CloudVideoJob.id == cloud_job_id, CloudVideoJob.owner_id == user.id))
    if not record:
        raise HTTPException(404, "Cloud video job not found")
    return record


@router.get("/video/cloud/jobs/{provider_job_id}", response_model=ProviderJob)
async def get_cloud_video_job(provider_job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> ProviderJob:
    record = db.scalar(select(CloudVideoJob).where(CloudVideoJob.owner_id == user.id, (CloudVideoJob.id == provider_job_id) | (CloudVideoJob.provider_job_id == provider_job_id)))
    if not record:
        raise HTTPException(404, "Cloud video job not found")
    try:
        result = await CloudVideoService().get_job_status(record.provider_job_id or provider_job_id)
        if result.status == "failed":
            mark_failed(db, record, "VIDEO_GENERATION_FAILED")
        elif result.status == "succeeded" and record.quota_state == "reserved":
            data = await CloudVideoService().retrieve_video(record.provider_job_id or provider_job_id)
            try:
                root = settings.storage_path.resolve()
                folder = (root / "cloud-videos").resolve()
                path = (folder / f"{record.id}.mp4").resolve()
                if root not in folder.parents or folder not in path.parents:
                    raise OSError("Output path is outside configured storage.")
                folder.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            except OSError as exc:
                mark_failed(db, record, "VIDEO_OUTPUT_STORAGE_FAILED")
                raise HTTPException(502, detail={"code": "VIDEO_OUTPUT_STORAGE_FAILED", "message": "The generated video could not be safely stored."}) from exc
            mark_completed(db, record, str(path.relative_to(settings.storage_path.resolve())))
        result.cloud_job_id = record.id
        return result
    except VideoProviderError as exc:
        mark_failed(db, record, exc.code)
        raise _video_error(exc) from exc


@router.get("/video/cloud/jobs/{provider_job_id}/video")
async def download_cloud_video(provider_job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    record = db.scalar(select(CloudVideoJob).where(CloudVideoJob.owner_id == user.id, (CloudVideoJob.id == provider_job_id) | (CloudVideoJob.provider_job_id == provider_job_id)))
    if not record or record.status != "COMPLETED" or not record.output_storage_ref:
        raise HTTPException(404, "No validated video exists for this job.")
    path = (settings.storage_path / record.output_storage_ref).resolve()
    if settings.storage_path.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "The validated video file is unavailable.")
    return FileResponse(path, media_type="video/mp4", filename="generated.mp4")
