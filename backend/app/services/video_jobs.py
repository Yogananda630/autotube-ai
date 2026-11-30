import shutil
import subprocess
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from app.core.config import settings
from app.database import SessionLocal
from app.models import Job, Project, Scene
from app.providers.comfyui import ComfyUIProvider, VideoEngineError


def _cancelled(job_id: str) -> bool:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        return job is None or job.status == "CANCELLED"


def _update_job(job_id: str, *, status: str | None = None, stage: str | None = None, error_code: str | None = None, error_message: str | None = None, video_path: str | None = None) -> None:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if not job or job.status == "CANCELLED":
            return
        if status is not None:
            job.status = status
        if stage is not None:
            job.stage = stage
        if error_code is not None:
            job.error_code = error_code
        if error_message is not None:
            job.error_message = error_message
        if video_path is not None:
            job.video_path = video_path
        db.commit()


def _render_mp4(clips: list[Path], output: Path, aspect_ratio: str) -> None:
    ffmpeg = shutil.which(settings.ffmpeg_path) if settings.ffmpeg_path else None
    if not ffmpeg:
        raise VideoEngineError("FFmpeg is not installed or FFMPEG_PATH does not point to it.")
    width, height = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (720, 720)}.get(aspect_ratio, (1280, 720))
    filters = []
    for index in range(len(clips)):
        filters.append(f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={settings.video_fps},format=yuv420p,setsar=1[v{index}]")
    inputs = "".join(f"[v{index}]" for index in range(len(clips)))
    filters.append(f"{inputs}concat=n={len(clips)}:v=1:a=0[outv]")
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    for clip in clips:
        command.extend(["-i", str(clip)])
    command.extend(["-filter_complex", ";".join(filters), "-map", "[outv]", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-movflags", "+faststart", str(output)])
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=1800, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VideoEngineError("FFmpeg could not finish rendering the project.") from exc
    if completed.returncode != 0 or not output.is_file() or output.stat().st_size < 12:
        raise VideoEngineError("FFmpeg failed to render a valid final MP4. Check the local FFmpeg output.")
    with output.open("rb") as stream:
        stream.seek(4)
        if stream.read(4) != b"ftyp":
            raise VideoEngineError("The rendered file is not a valid MP4 container.")
    validation = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(output), "-f", "null", "-"], capture_output=True, text=True, timeout=1800, check=False)
    if validation.returncode != 0:
        raise VideoEngineError("The final MP4 failed FFmpeg playback validation.")


def generate_project_video(job_id: str) -> None:
    provider = ComfyUIProvider()
    try:
        with SessionLocal() as db:
            job = db.get(Job, job_id)
            if not job or job.status == "CANCELLED":
                return
            project = db.scalar(select(Project).where(Project.id == job.project_id).options(selectinload(Project.scenes)))
            if not project or not project.scenes:
                raise VideoEngineError("The project has no scenes to send to the video engine.")
            project_id = project.id
            aspect_ratio = project.aspect_ratio
            reference_folder = settings.storage_path / "projects" / project_id / "references"
            reference_paths = sorted(path for path in reference_folder.iterdir() if path.is_file()) if reference_folder.is_dir() else []
            scenes = [{"id": scene.id, "number": scene.number, "description": scene.description, "visual_prompt": scene.visual_prompt, "camera_movement": scene.camera_movement, "lighting": scene.lighting, "duration_seconds": scene.duration_seconds} for scene in project.scenes]
        if not provider.status()["ready"]:
            raise VideoEngineError("ComfyUI, its prompt workflow, or FFmpeg is not ready. No video was created.")
        project_folder = settings.storage_path / "projects" / project_id
        scene_folder = project_folder / "scenes"
        scene_folder.mkdir(parents=True, exist_ok=True)
        reference_names: list[str] = []
        if reference_paths:
            if not provider.supports_reference_images():
                raise VideoEngineError("Uploaded images are saved with the project, but this ComfyUI workflow does not support them. Add {{REFERENCE_IMAGE}} to a Load Image node in the workflow.")
            _update_job(job_id, status="VIDEO_GENERATION", stage="Uploading reference images")
            reference_names = [provider.upload_reference_image(path) for path in reference_paths]
        clips: list[Path] = []
        for index, scene in enumerate(scenes, 1):
            if _cancelled(job_id):
                return
            _update_job(job_id, status="VIDEO_GENERATION", stage=f"Generating scene {index} of {len(scenes)}")
            prompt = ", ".join(part for part in (scene["visual_prompt"], scene["camera_movement"], scene["lighting"]) if part)
            image = reference_names[(index - 1) % len(reference_names)] if reference_names else None
            prompt_id = provider.queue_scene(prompt, aspect_ratio, scene["duration_seconds"], image)
            data = provider.wait_for_clip(prompt_id, lambda: _cancelled(job_id))
            clip = scene_folder / f"scene-{index:03d}-{scene['id']}.mp4"
            clip.write_bytes(data)
            clips.append(clip)
            with SessionLocal() as db:
                row = db.get(Scene, scene["id"])
                if row:
                    row.clip_path = clip.relative_to(settings.storage_path).as_posix()
                    db.commit()
        if _cancelled(job_id):
            return
        _update_job(job_id, status="RENDERING", stage="Combining and validating MP4")
        output = project_folder / "final.mp4"
        _render_mp4(clips, output, aspect_ratio)
        if _cancelled(job_id):
            return
        _update_job(job_id, status="COMPLETED", stage="MP4 ready", video_path=output.relative_to(settings.storage_path).as_posix())
    except VideoEngineError as exc:
        _update_job(job_id, status="FAILED", stage="Video generation failed", error_code="VIDEO_GENERATION_FAILED", error_message=str(exc))
    except Exception:
        _update_job(job_id, status="FAILED", stage="Video generation failed", error_code="VIDEO_GENERATION_FAILED", error_message="The local video workflow failed unexpectedly. Check the local backend and ComfyUI logs.")
