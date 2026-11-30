from uuid import UUID
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from app.core.config import settings
from app.database import get_db
from app.models import Job, Project, Scene
from app.models import User
from app.services.auth import project_actor
from app.schemas.projects import AnalyzeRequest, JobOut, ProjectCreate, ProjectOut, ProjectUpdate, SceneUpdate
from app.services.analysis import analyze_script
from app.providers.comfyui import provider_status, video_setup_message
from app.services.video_jobs import generate_project_video
from app.services import assets as asset_service

router = APIRouter(prefix="/projects", tags=["projects"])

def _uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise HTTPException(404, "Project not found") from exc

def _visible_project(db: Session, project_id: str, actor: User | None) -> Project | None:
    query = select(Project).where(Project.id == _uuid(project_id))
    query = query.where(Project.owner_id == actor.id) if actor else query.where(Project.owner_id.is_(None))
    return db.scalar(query)

@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectCreate, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project = Project(**data.model_dump(), owner_id=actor.id if actor else None)
    db.add(project)
    db.commit()
    db.refresh(project)
    return project

@router.get("", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    query = select(Project).options(selectinload(Project.scenes), selectinload(Project.jobs))
    query = query.where(Project.owner_id == actor.id) if actor else query.where(Project.owner_id.is_(None))
    return db.scalars(query.order_by(Project.updated_at.desc())).all()

@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project = _visible_project(db, project_id, actor)
    if project:
        db.refresh(project, attribute_names=["scenes", "jobs"])
    if not project:
        raise HTTPException(404, "Project not found")
    return project

@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project = _visible_project(db, project_id, actor)
    if not project:
        raise HTTPException(404, "Project not found")
    asset_service.delete_project_storage(db, project)
    return Response(status_code=204)


@router.put("/{project_id}", response_model=ProjectOut)
def update_project(project_id: str, data: ProjectUpdate, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project = _visible_project(db, project_id, actor)
    if not project:
        raise HTTPException(404, "Project not found")
    for key, value in data.model_dump().items():
        setattr(project, key, value)
    db.commit()
    db.refresh(project)
    return project
@router.post("/{project_id}/analyze-script", response_model=dict)
def analyze_project(project_id: str, data: AnalyzeRequest, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project = _visible_project(db, project_id, actor)
    if not project:
        raise HTTPException(404, "Project not found")
    if len(data.script.strip()) < 20:
        raise HTTPException(422, "Enter at least 20 non-space characters so the script can be outlined.")
    if len(data.script) > settings.max_script_chars:
        raise HTTPException(413, f"Scripts are limited to {settings.max_script_chars} characters.")
    result, mode, warning = analyze_script(data.script, data.language, data.title or project.title)
    project.script = data.script
    project.language = data.language
    project.title = result.title[:160]
    project.scenes.clear()
    for scene in result.scenes:
        project.scenes.append(Scene(**scene.model_dump(exclude={"characters"})))
    db.commit()
    db.refresh(project)
    return {"project": ProjectOut.model_validate(project), "summary": result.summary, "analysis_mode": mode, "warning": warning}

@router.patch("/{project_id}/scenes/{scene_id}", response_model=dict)
def update_scene(project_id: str, scene_id: str, data: SceneUpdate, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    if not _visible_project(db, project_id, actor):
        raise HTTPException(404, "Project not found")
    scene = db.scalar(select(Scene).where(Scene.id == scene_id, Scene.project_id == _uuid(project_id)))
    if not scene:
        raise HTTPException(404, "Scene not found")
    for key, value in data.model_dump().items():
        setattr(scene, key, value)
    db.commit()
    db.refresh(scene)
    return {"scene": {"id": scene.id, "number": scene.number, **data.model_dump()}}

@router.get("/{project_id}/images", response_model=list[dict])
def list_project_images(project_id: str, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project_id = _uuid(project_id)
    if not _visible_project(db, project_id, actor):
        raise HTTPException(404, "Project not found")
    return asset_service.list_project_images(db, project_id)

@router.post("/{project_id}/images", status_code=201)
async def upload_project_image(project_id: str, request: Request, filename: str, scene_id: str | None = None, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project_id = _uuid(project_id)
    if not _visible_project(db, project_id, actor):
        raise HTTPException(404, "Project not found")
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > asset_service.MAX_IMAGE_BYTES:
            raise HTTPException(413, "Each image must be 12 MB or smaller.")
    asset = asset_service.save_project_image(db, project_id, filename, request.headers.get("content-type", ""), bytes(chunks), scene_id)
    stored_name = asset.storage_ref.rsplit("/", 1)[-1]
    return {"filename": stored_name, "name": asset.original_filename, "size": asset.file_size,
            "url": f"/projects/{project_id}/images/{stored_name}", "scene_id": asset.scene_id}

@router.get("/{project_id}/images/{filename}")
def get_project_image(project_id: str, filename: str, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project_id = _uuid(project_id)
    if not _visible_project(db, project_id, actor):
        raise HTTPException(404, "Project not found")
    from fastapi.responses import FileResponse
    path, media_type = asset_service.get_project_image(db, project_id, filename)
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "private, no-store, max-age=0", "Pragma": "no-cache", "X-Content-Type-Options": "nosniff"})

@router.delete("/{project_id}/images/{filename}", status_code=204)
def delete_project_image(project_id: str, filename: str, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project_id = _uuid(project_id)
    if not _visible_project(db, project_id, actor):
        raise HTTPException(404, "Project not found")
    asset_service.delete_project_image(db, project_id, filename)
    return Response(status_code=204)

@router.post("/{project_id}/generate-video", response_model=dict, status_code=202)
def generate_video(project_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project = _visible_project(db, project_id, actor)
    if not project:
        raise HTTPException(404, "Project not found")
    if not project.scenes:
        raise HTTPException(409, "Analyze the script and create scenes before requesting video generation.")
    engine = provider_status()
    if engine["ready"]:
        job = Job(project_id=project.id, status="PENDING", stage="Queued for local ComfyUI")
    else:
        job = Job(project_id=project.id, status="FAILED", stage="Video engine unavailable", error_code="VIDEO_ENGINE_UNAVAILABLE", error_message=video_setup_message())
    db.add(job)
    db.commit()
    db.refresh(job)
    if engine["ready"]:
        background_tasks.add_task(generate_project_video, job.id)
    return {"job": JobOut.model_validate(job), "engine_message": video_setup_message()}
@router.get("/{project_id}/video")
def get_video(project_id: str, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    project = _visible_project(db, project_id, actor)
    if not project:
        raise HTTPException(404, "Project not found")
    job = db.scalar(select(Job).where(Job.project_id == project.id, Job.status == "COMPLETED", Job.video_path.is_not(None)).order_by(Job.updated_at.desc()))
    if not job or not job.video_path:
        raise HTTPException(404, "No rendered MP4 exists for this project yet.")
    file_path = (settings.storage_path / job.video_path).resolve()
    if settings.storage_path not in file_path.parents or not file_path.is_file():
        raise HTTPException(404, "The rendered video file is not available.")
    from fastapi.responses import FileResponse
    return FileResponse(file_path, media_type="video/mp4", filename=f"{project.title[:60]}.mp4")

@router.get("/{project_id}/download")
def download_video(project_id: str, db: Session = Depends(get_db), actor: User | None = Depends(project_actor)):
    return get_video(project_id, db, actor)
