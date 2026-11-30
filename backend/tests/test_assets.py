import io
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException
from PIL import Image
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Asset, Project, Scene, User
from app.services import assets as asset_service
from app.services import auth as auth_service


def image_bytes(fmt="PNG", size=(4, 3)):
    stream = io.BytesIO()
    Image.new("RGB", size, (20, 90, 160)).save(stream, format=fmt)
    return stream.getvalue()


@pytest.fixture
def asset_client(monkeypatch, tmp_path) -> Generator[TestClient, None, None]:
    monkeypatch.setattr(asset_service, "settings", SimpleNamespace(storage_path=tmp_path))
    monkeypatch.setattr(auth_service, "settings", SimpleNamespace(
        auth_secret_key="stage4a-test-secret-long-enough-for-hmac", auth_access_token_minutes=30,
        auth_password_min_length=12, app_env="development",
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
    app.state.testing_session_factory = sessions
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    del app.state.testing_session_factory
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_upload_list_retrieve_delete_and_private_cache(asset_client):
    project = asset_client.post("/api/projects", json={"title": "Asset project"}).json()
    project_id = project["id"]
    payload = image_bytes()
    uploaded = asset_client.post(f"/api/projects/{project_id}/images?filename=portrait.png",
                                 content=payload, headers={"Content-Type": "image/png"})
    assert uploaded.status_code == 201, uploaded.text
    result = uploaded.json()
    assert result["name"] == "portrait.png" and result["size"] == len(payload)
    listed = asset_client.get(f"/api/projects/{project_id}/images").json()
    assert len(listed) == 1 and listed[0]["filename"] == result["filename"]
    fetched = asset_client.get(f"/api{result['url']}")
    assert fetched.status_code == 200 and fetched.content == payload
    assert fetched.headers["cache-control"] == "private, no-store, max-age=0"
    assert fetched.headers["x-content-type-options"] == "nosniff"
    db = app.state.testing_session_factory()
    try:
        row = db.scalar(select(Asset).where(Asset.project_id == project_id))
        assert row and row.original_filename == "portrait.png" and row.mime_type == "image/png"
        assert row.file_size == len(payload) and row.storage_ref.startswith(f"projects/{project_id}/references/")
    finally:
        db.close()
    assert asset_client.delete(f"/api/projects/{project_id}/images/{result['filename']}").status_code == 204
    assert asset_client.get(f"/api{result['url']}").status_code == 404
    assert asset_client.get(f"/api/projects/{project_id}/images").json() == []


@pytest.mark.parametrize("fmt,extension,mime", [
    ("JPEG", "jpg", "image/jpeg"), ("PNG", "png", "image/png"), ("WEBP", "webp", "image/webp"),
])
def test_supported_decodable_image_formats(asset_client, fmt, extension, mime):
    project_id = asset_client.post("/api/projects", json={"title": "Formats"}).json()["id"]
    response = asset_client.post(f"/api/projects/{project_id}/images?filename=still.{extension}",
                                 content=image_bytes(fmt), headers={"Content-Type": mime})
    assert response.status_code == 201, response.text


def test_malformed_mime_mismatch_oversize_and_dimensions_rejected(asset_client):
    project_id = asset_client.post("/api/projects", json={"title": "Validation"}).json()["id"]
    base = f"/api/projects/{project_id}/images?filename=bad.png"
    assert asset_client.post(base, content=b"not an image", headers={"Content-Type": "image/png"}).status_code == 415
    assert asset_client.post(base, content=image_bytes(), headers={"Content-Type": "image/jpeg"}).status_code == 415
    assert asset_client.post(base, content=b"x" * (12 * 1024 * 1024 + 1), headers={"Content-Type": "image/png"}).status_code == 413
    wide = image_bytes(size=(8193, 1))
    assert asset_client.post(base, content=wide, headers={"Content-Type": "image/png"}).status_code == 413


def test_scene_association_is_optional_and_project_scoped(asset_client):
    project_id = asset_client.post("/api/projects", json={"title": "Scenes"}).json()["id"]
    db: Session = app.state.testing_session_factory()
    try:
        scene = Scene(project_id=project_id, number=1, description="A scene", visual_prompt="A detailed image prompt")
        other_project = Project(title="Other")
        db.add(other_project)
        db.flush()
        other_scene = Scene(project_id=other_project.id, number=1, description="Other", visual_prompt="Other prompt")
        db.add_all([scene, other_scene])
        db.commit()
        scene_id, other_scene_id = scene.id, other_scene.id
    finally:
        db.close()
    url = f"/api/projects/{project_id}/images?filename=scene.png&scene_id="
    accepted = asset_client.post(url + scene_id, content=image_bytes(), headers={"Content-Type": "image/png"})
    assert accepted.status_code == 201 and accepted.json()["scene_id"] == scene_id
    rejected = asset_client.post(url + other_scene_id, content=image_bytes(), headers={"Content-Type": "image/png"})
    assert rejected.status_code == 404


def test_image_endpoints_enforce_project_owner(asset_client):
    db: Session = app.state.testing_session_factory()
    try:
        owner = User(email="owner@example.com", password_hash="not-used")
        outsider = User(email="outsider@example.com", password_hash="not-used")
        db.add_all([owner, outsider])
        db.flush()
        project = Project(owner_id=owner.id, title="Private assets")
        db.add(project)
        db.commit()
        owner_id, outsider_id, project_id = owner.id, outsider.id, project.id
    finally:
        db.close()
    from app.services.auth import create_access_token
    db = app.state.testing_session_factory()
    try:
        owner_token = create_access_token(db.get(User, owner_id))
        outsider_token = create_access_token(db.get(User, outsider_id))
    finally:
        db.close()
    own_headers = {"Authorization": f"Bearer {owner_token}"}
    other_headers = {"Authorization": f"Bearer {outsider_token}"}
    upload = asset_client.post(f"/api/projects/{project_id}/images?filename=private.png", content=image_bytes(), headers={**own_headers, "Content-Type": "image/png"})
    assert upload.status_code == 201
    filename = upload.json()["filename"]
    assert asset_client.get(f"/api/projects/{project_id}/images", headers=other_headers).status_code == 404
    assert asset_client.post(f"/api/projects/{project_id}/images?filename=x.png", content=image_bytes(), headers={**other_headers, "Content-Type": "image/png"}).status_code == 404
    assert asset_client.get(f"/api/projects/{project_id}/images/{filename}", headers=other_headers).status_code == 404
    assert asset_client.delete(f"/api/projects/{project_id}/images/{filename}", headers=other_headers).status_code == 404


def test_legacy_files_remain_listed_and_project_delete_cleans_storage(asset_client):
    project_id = asset_client.post("/api/projects", json={"title": "Legacy"}).json()["id"]
    folder = asset_service.settings.storage_path / "projects" / project_id / "references"
    folder.mkdir(parents=True)
    (folder / "legacy_portrait.png").write_bytes(image_bytes())
    assert asset_client.get(f"/api/projects/{project_id}/images").json()[0]["filename"] == "legacy_portrait.png"
    assert asset_client.delete(f"/api/projects/{project_id}").status_code == 204
    assert not (asset_service.settings.storage_path / "projects" / project_id).exists()
    assert asset_client.get(f"/api/projects/{project_id}").status_code == 404


def test_project_cleanup_failure_is_persisted_and_recovered(asset_client, monkeypatch):
    project_id = asset_client.post("/api/projects", json={"title": "Retry cleanup"}).json()["id"]
    upload = asset_client.post(f"/api/projects/{project_id}/images?filename=retry.png", content=image_bytes(), headers={"Content-Type": "image/png"})
    assert upload.status_code == 201
    original_rmtree = asset_service.shutil.rmtree
    monkeypatch.setattr(asset_service.shutil, "rmtree", lambda _path: (_ for _ in ()).throw(PermissionError("busy")))
    assert asset_client.delete(f"/api/projects/{project_id}").status_code == 204
    db: Session = app.state.testing_session_factory()
    try:
        pending = db.scalars(select(Asset).where(Asset.cleanup_pending.is_(True))).all()
        assert len(pending) == 1 and pending[0].project_id is None
    finally:
        db.close()
    monkeypatch.setattr(asset_service.shutil, "rmtree", original_rmtree)
    asset_service.recover_pending_asset_cleanup(app.state.testing_session_factory)
    db = app.state.testing_session_factory()
    try:
        assert db.scalar(select(func.count(Asset.id))) == 0
    finally:
        db.close()


def test_concurrent_uploads_cannot_exceed_project_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(asset_service, "settings", SimpleNamespace(storage_path=tmp_path))
    engine = create_engine(f"sqlite:///{tmp_path / 'concurrent.db'}", connect_args={"check_same_thread": False, "timeout": 15})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with sessions() as db:
        project = Project(title="At limit")
        db.add(project)
        db.commit()
        project_id = project.id
    folder = tmp_path / "projects" / project_id / "references"
    folder.mkdir(parents=True)
    for index in range(9):
        (folder / f"legacy-{index}.png").write_bytes(b"legacy")

    def try_upload(_):
        with sessions() as db:
            try:
                asset_service.save_project_image(db, project_id, "new.png", "image/png", image_bytes())
                return "created"
            except HTTPException as exc:
                assert exc.status_code == 413
                return "limited"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(try_upload, range(2)))
    assert outcomes.count("created") == 1 and outcomes.count("limited") == 1
    with sessions() as db:
        tracked = db.scalar(select(func.count(Asset.id)).where(Asset.project_id == project_id))
    assert tracked + 9 == 10
    engine.dispose()
