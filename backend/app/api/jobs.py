from uuid import UUID
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Job
from app.models import Project, User
from app.services.auth import project_actor
from app.schemas.projects import JobOut
from app.providers.comfyui import provider_status, video_setup_message
from app.services.video_jobs import generate_project_video

router = APIRouter(prefix="/jobs", tags=["jobs"])

def _get_job(job_id: str, db: Session, actor: User | None) -> Job:
    try:
        valid_id = str(UUID(job_id))
    except ValueError as exc:
        raise HTTPException(404, "Job not found") from exc
    job = db.get(Job, valid_id)
    if not job or not db.scalar(select(Project.id).where(Project.id == job.project_id, Project.owner_id == (actor.id if actor else None))):
        raise HTTPException(404, "Job not found")
    return job

@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: str, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)) -> Job:
    return _get_job(job_id, db, actor)

@router.post("/{job_id}/retry", status_code=202, response_model=dict)
def retry_job(job_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)) -> dict:
    previous = _get_job(job_id, db, actor)
    if previous.status not in {"FAILED", "CANCELLED"}:
        raise HTTPException(409, "Only failed or cancelled jobs can be retried.")
    engine = provider_status()
    job = Job(project_id=previous.project_id, status="PENDING" if engine["ready"] else "FAILED", stage="Queued for local ComfyUI" if engine["ready"] else "Video engine unavailable", error_code=None if engine["ready"] else "VIDEO_ENGINE_UNAVAILABLE", error_message=None if engine["ready"] else video_setup_message())
    db.add(job)
    db.commit()
    db.refresh(job)
    return {"job": JobOut.model_validate(job), "engine_message": video_setup_message()}

@router.post("/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: str, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)) -> Job:
    job = _get_job(job_id, db, actor)
    if job.status not in {"PENDING", "ANALYZING", "SCENE_GENERATION", "VIDEO_GENERATION", "AUDIO_GENERATION", "RENDERING"}:
        raise HTTPException(409, "This job is no longer active and cannot be cancelled.")
    job.status = "CANCELLED"
    job.stage = "Cancelled by user"
    db.commit()
    db.refresh(job)
    return job
