from pydantic import BaseModel

class HealthResponse(BaseModel):
    status: str
    app: str
    version: str
    ai_provider: str
    video_provider: str
