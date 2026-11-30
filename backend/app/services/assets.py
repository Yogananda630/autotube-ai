"""Validated project image storage and lifecycle operations."""
import io
import logging
import os
import re
import shutil
import warnings
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Asset, Project, Scene

logger = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_IMAGE_DIMENSION = 8192
MAX_IMAGE_PIXELS = 40_000_000
MAX_PROJECT_IMAGES = 10
FORMATS = {".jpg": ("image/jpeg", "JPEG"), ".jpeg": ("image/jpeg", "JPEG"),
           ".png": ("image/png", "PNG"), ".webp": ("image/webp", "WEBP")}


def clean_filename(filename: str) -> tuple[str, str, str]:
    # Treat both POSIX and Windows separators as untrusted path separators.
    name = filename.replace("\\", "/").split("/")[-1].strip()
    name = "".join(char for char in name if char.isprintable() and char not in "\x00")
    name = re.sub(r"\s+", "_", name)[:255]
    suffix = Path(name).suffix.lower()
    if not name or name in {".", ".."} or suffix not in FORMATS:
        raise HTTPException(415, "Upload a JPEG, PNG, or WebP image with a valid filename.")
    mime, image_format = FORMATS[suffix]
    return name, mime, image_format


def validate_image(data: bytes, filename: str, content_type: str) -> tuple[str, str]:
    _, expected_mime, expected_format = clean_filename(filename)
    if content_type.split(";", 1)[0].strip().lower() != expected_mime:
        raise HTTPException(415, "Upload a JPEG, PNG, or WebP image with a matching content type.")
    if not data:
        raise HTTPException(415, "The uploaded image is empty or invalid.")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Each image must be 12 MB or smaller.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format != expected_format:
                    raise HTTPException(415, "The uploaded file does not match its image format.")
                width, height = image.size
                if width < 1 or height < 1 or width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION or width * height > MAX_IMAGE_PIXELS:
                    raise HTTPException(413, "Image dimensions exceed the supported limit of 8192 pixels per side and 40 megapixels.")
                image.verify()
            # verify() checks container integrity without decoding; load() forces pixel decode.
            with Image.open(io.BytesIO(data)) as decoded:
                decoded.load()
                if decoded.format != expected_format:
                    raise HTTPException(415, "The uploaded file does not match its image format.")
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise HTTPException(415, "The uploaded file is malformed or is not a supported image.") from exc
    return expected_mime, expected_format


def _project_folder(project_id: str) -> Path:
    root = settings.storage_path.resolve()
    folder = (root / "projects" / project_id / "references").resolve()
    if root not in folder.parents:
        raise HTTPException(400, "Invalid project storage path.")
    return folder


def _safe_asset_path(storage_ref: str) -> Path:
    root = settings.storage_path.resolve()
    path = (root / PurePosixPath(storage_ref)).resolve()
    if root not in path.parents:
        raise HTTPException(404, "Reference image not found.")
    return path


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".upload-{uuid4().hex}.tmp"
    try:
        with temporary.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def save_project_image(db: Session, project_id: str, filename: str, content_type: str,
                      data: bytes, scene_id: str | None = None) -> Asset:
    safe_name, _, _ = clean_filename(filename)
    mime_type, _ = validate_image(data, safe_name, content_type)
    if scene_id is not None:
        scene = db.scalar(select(Scene).where(Scene.id == scene_id, Scene.project_id == project_id))
        if scene is None:
            raise HTTPException(404, "Scene not found in this project.")

    # SQLite's write reservation serializes the count-and-create section across
    # threads/processes. It covers both legacy files and database-tracked assets.
    db.rollback()
    if db.bind is not None and db.bind.dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    else:
        db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    folder = _project_folder(project_id)
    tracked = db.scalar(select(func.count(Asset.id)).where(Asset.project_id == project_id)) or 0
    tracked_names = {Path(_safe_asset_path(item.storage_ref)).name for item in db.scalars(
        select(Asset).where(Asset.project_id == project_id)).all()}
    legacy_count = sum(1 for path in folder.iterdir() if path.is_file() and not path.is_symlink()
                       and path.suffix.lower() in FORMATS and path.name not in tracked_names) if folder.is_dir() else 0
    if tracked + legacy_count >= MAX_PROJECT_IMAGES:
        db.rollback()
        raise HTTPException(413, "A project can have at most 10 reference images.")

    asset_id = str(uuid4())
    stored_name = f"{asset_id.replace('-', '')}_{safe_name}"
    target = folder / stored_name
    storage_ref = target.resolve().relative_to(settings.storage_path.resolve()).as_posix()
    _atomic_write(target, data)
    asset = Asset(id=asset_id, project_id=project_id, scene_id=scene_id,
                  original_filename=safe_name, storage_ref=storage_ref,
                  mime_type=mime_type, file_size=len(data))
    try:
        db.add(asset)
        db.commit()
        db.refresh(asset)
        return asset
    except Exception:
        db.rollback()
        target.unlink(missing_ok=True)
        raise


def list_project_images(db: Session, project_id: str) -> list[dict]:
    rows = db.scalars(select(Asset).where(Asset.project_id == project_id, Asset.cleanup_pending.is_(False))).all()
    tracked_names: set[str] = set()
    result: list[dict] = []
    for asset in rows:
        path = _safe_asset_path(asset.storage_ref)
        if path.is_file() and not path.is_symlink():
            tracked_names.add(path.name)
            result.append({"filename": path.name, "name": asset.original_filename, "size": asset.file_size,
                           "url": f"/projects/{project_id}/images/{path.name}", "scene_id": asset.scene_id})
    folder = _project_folder(project_id)
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            if path.is_file() and not path.is_symlink() and path.suffix.lower() in FORMATS and path.name not in tracked_names:
                result.append({"filename": path.name, "name": path.name.split("_", 1)[-1], "size": path.stat().st_size,
                               "url": f"/projects/{project_id}/images/{path.name}", "scene_id": None})
    return sorted(result, key=lambda item: item["filename"])


def get_project_image(db: Session, project_id: str, filename: str) -> tuple[Path, str]:
    safe_filename = Path(filename.replace("\\", "/")).name
    folder = _project_folder(project_id)
    expected_ref = (folder / safe_filename).relative_to(settings.storage_path.resolve()).as_posix()
    asset = db.scalar(select(Asset).where(Asset.project_id == project_id, Asset.cleanup_pending.is_(False),
                                          Asset.storage_ref == expected_ref))
    path = _safe_asset_path(asset.storage_ref) if asset else (folder / safe_filename).resolve()
    if folder not in path.parents or not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Reference image not found.")
    mime_type = asset.mime_type if asset else FORMATS.get(path.suffix.lower(), ("application/octet-stream", ""))[0]
    return path, mime_type


def delete_project_image(db: Session, project_id: str, filename: str) -> None:
    path, _ = get_project_image(db, project_id, filename)
    expected_ref = path.relative_to(settings.storage_path.resolve()).as_posix()
    asset = db.scalar(select(Asset).where(Asset.project_id == project_id, Asset.storage_ref == expected_ref))
    # Rename first so a failed database commit can restore the original file.
    tombstone = path.parent / f".delete-{uuid4().hex}"
    os.replace(path, tombstone)
    if asset is None:
        asset = Asset(project_id=project_id, original_filename=path.name.split("_", 1)[-1][:255],
                      storage_ref=tombstone.relative_to(settings.storage_path.resolve()).as_posix(),
                      mime_type=FORMATS[path.suffix.lower()][0], file_size=0, cleanup_pending=True)
        db.add(asset)
    else:
        asset.storage_ref = tombstone.relative_to(settings.storage_path.resolve()).as_posix()
        asset.project_id = None
        asset.scene_id = None
        asset.cleanup_pending = True
    try:
        db.commit()
    except Exception:
        db.rollback()
        os.replace(tombstone, path)
        raise
    try:
        tombstone.unlink(missing_ok=True)
        db.delete(asset)
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("Image deletion cleanup deferred for asset %s", asset.id)


def register_legacy_project_images(db: Session, project_id: str) -> None:
    folder = _project_folder(project_id)
    known = {Path(_safe_asset_path(row.storage_ref)).name for row in db.scalars(select(Asset).where(Asset.project_id == project_id)).all()}
    if not folder.is_dir():
        return
    for path in folder.iterdir():
        if not path.is_file() or path.is_symlink() or path.name in known or path.suffix.lower() not in FORMATS:
            continue
        mime_type = FORMATS[path.suffix.lower()][0]
        db.add(Asset(project_id=project_id, original_filename=path.name.split("_", 1)[-1][:255],
                     storage_ref=path.resolve().relative_to(settings.storage_path.resolve()).as_posix(),
                     mime_type=mime_type, file_size=path.stat().st_size))
    db.flush()


def delete_project_storage(db: Session, project: Project) -> None:
    """Tombstone project storage, commit DB deletion, then purge; leftovers retry at startup."""
    project_id = project.id
    project_folder = (settings.storage_path / "projects" / project_id).resolve()
    projects_root = (settings.storage_path / "projects").resolve()
    if projects_root not in project_folder.parents:
        raise HTTPException(500, "Project storage path is unsafe; project was not deleted.")
    trash = projects_root / f".trash-{project_id}-{uuid4().hex}"
    try:
        if project_folder.exists():
            register_legacy_project_images(db, project_id)
            os.replace(project_folder, trash)
        for asset in db.scalars(select(Asset).where(Asset.project_id == project_id)).all():
            old_path = _safe_asset_path(asset.storage_ref)
            if project_folder not in old_path.parents:
                raise HTTPException(500, "Project asset metadata points outside its project storage; project was not deleted.")
            if trash.exists():
                asset.storage_ref = (trash / old_path.relative_to(project_folder)).resolve().relative_to(settings.storage_path.resolve()).as_posix()
            asset.project_id = None
            asset.scene_id = None
            asset.cleanup_pending = True
            asset.updated_at = datetime.now(timezone.utc)
        db.delete(project)
        db.commit()
    except Exception:
        db.rollback()
        if trash.exists():
            os.replace(trash, project_folder)
        raise
    try:
        if trash.exists():
            shutil.rmtree(trash)
        db.execute(text("DELETE FROM assets WHERE cleanup_pending = 1 AND project_id IS NULL AND storage_ref LIKE :prefix"),
                   {"prefix": f"projects/.trash-{project_id}-%"})
        for asset in db.scalars(select(Asset).where(Asset.cleanup_pending.is_(True), Asset.project_id.is_(None))).all():
            if not _safe_asset_path(asset.storage_ref).exists():
                db.delete(asset)
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning("Project storage cleanup deferred for project %s; pending assets will retry on startup (%s)", project_id, type(exc).__name__)


def recover_pending_asset_cleanup(session_factory=None) -> None:
    """Retry persistent project tombstones; failures remain on disk and in asset rows."""
    if session_factory is None:
        from app.database import SessionLocal
        session_factory = SessionLocal
    projects_root = settings.storage_path / "projects"
    if not projects_root.is_dir():
        return
    with session_factory() as db:
        for trash in projects_root.glob(".trash-*"):
            try:
                shutil.rmtree(trash)
                db.execute(text("DELETE FROM assets WHERE cleanup_pending = 1 AND storage_ref LIKE :prefix"),
                           {"prefix": trash.relative_to(settings.storage_path).as_posix() + "/%"})
                db.commit()
            except Exception as exc:
                db.rollback()
                logger.warning("Deferred asset cleanup remains for tombstone %s (%s)", trash.name, type(exc).__name__)
        # Orphaned assets whose project folder was already removed are safe to clear.
        pending = db.scalars(select(Asset).where(Asset.cleanup_pending.is_(True))).all()
        for asset in pending:
            try:
                path = _safe_asset_path(asset.storage_ref)
                if path.is_file():
                    path.unlink()
                db.delete(asset)
            except Exception as exc:
                logger.warning("Deferred asset cleanup remains for asset %s (%s)", asset.id, type(exc).__name__)
        db.commit()
        # Single-image deletion tombstones have no parent project trash directory.
        for tombstone in settings.storage_path.glob("projects/*/references/.delete-*"):
            try:
                tombstone.unlink(missing_ok=True)
            except Exception as exc:
                logger.warning("Deferred image deletion remains for tombstone %s (%s)", tombstone.name, type(exc).__name__)
