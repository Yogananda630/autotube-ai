from fastapi import APIRouter
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])

@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", app="AutoTube AI API", version="0.1.0", ai_provider="not_configured", video_provider="not_configured")
