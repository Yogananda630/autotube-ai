from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict

class ProjectCreate(BaseModel):
    title: str = Field(default="Untitled video", min_length=1, max_length=160)
    script: str = Field(default="", max_length=20000)
    language: str = Field(default="en", pattern="^(en|te)$")
    aspect_ratio: str = Field(default="16:9", pattern="^(16:9|9:16|1:1)$")
    options: dict[str, bool] = Field(default_factory=dict)

class ProjectUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    script: str = Field(max_length=20000)
    language: str = Field(pattern="^(en|te)$")
    aspect_ratio: str = Field(pattern="^(16:9|9:16|1:1)$")
    options: dict[str, bool] = Field(default_factory=dict)

class SceneUpdate(BaseModel):
    description: str = Field(min_length=1, max_length=3000)
    visual_prompt: str = Field(min_length=1, max_length=5000)
    duration_seconds: int = Field(ge=1, le=30)
    camera_movement: str = Field(default="", max_length=200)
    lighting: str = Field(default="", max_length=200)
    narration: str = Field(default="", max_length=3000)

class SceneOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    number: int
    description: str
    visual_prompt: str
    camera_movement: str
    lighting: str
    duration_seconds: int
    narration: str
    clip_available: bool = False

class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    kind: str
    status: str
    stage: str
    error_code: str | None
    error_message: str | None
    video_available: bool = False
    created_at: datetime

class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    script: str
    language: str
    aspect_ratio: str
    options: dict
    created_at: datetime
    updated_at: datetime
    scenes: list[SceneOut]
    jobs: list[JobOut]

class AnalyzeRequest(BaseModel):
    script: str = Field(min_length=20, max_length=20000)
    language: str = Field(default="en", pattern="^(en|te)$")
    title: str | None = Field(default=None, max_length=160)

class CharacterDescription(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    visual_description: str = Field(min_length=20, max_length=500)

class ScenePlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: int = Field(ge=1)
    description: str = Field(min_length=1, max_length=3000)
    visual_prompt: str = Field(min_length=30, max_length=5000)
    camera_movement: str = Field(min_length=5, max_length=200)
    lighting: str = Field(min_length=5, max_length=200)
    duration_seconds: int = Field(default=5, ge=1, le=30)
    narration: str = Field(min_length=1, max_length=20000)
    characters: list[str] = Field(default_factory=list, max_length=20)

class AnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(max_length=1000)
    scenes: list[ScenePlan] = Field(min_length=1, max_length=30)
    characters: list[CharacterDescription] = Field(default_factory=list, max_length=30)
