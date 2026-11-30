from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.health import router as health_router
from app.api.auth import router as auth_router
from app.api.jobs import router as jobs_router
from app.api.projects import router as projects_router
from app.api.providers import router as providers_router
from app.core.config import settings
from app.database import Base, engine
from app.migrations import run_migrations
from app import models  # Register SQLAlchemy tables before create_all.
from app.services.assets import recover_pending_asset_cleanup

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
    recover_pending_asset_cleanup()
    yield

app = FastAPI(title="AutoTube AI API", version="0.2.0", description="Local-first script-to-video workspace API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False, allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"], allow_headers=["Content-Type", "Authorization"])
app.include_router(health_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(projects_router, prefix="/api")
app.include_router(jobs_router, prefix="/api")
app.include_router(providers_router, prefix="/api")

@app.get("/", tags=["meta"])
def root() -> dict[str, str]:
    return {"name": "AutoTube AI API", "docs": "/docs", "health": "/api/health"}
