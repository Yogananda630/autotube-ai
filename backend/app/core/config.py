
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from app.providers.video import validate_provider_selection

ROOT = Path(__file__).resolve().parents[3]

# Load environment variables from the project root .env file.
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    app_env: str = os.getenv("APP_ENV", "development")

    frontend_url: str = os.getenv(
        "FRONTEND_URL",
        "http://localhost:3000"
    )

    database_url: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(ROOT / 'backend' / 'autotube.db').as_posix()}"
    )

    storage_path: Path = Path(
        os.getenv("STORAGE_PATH", str(ROOT / "storage"))
    ).resolve()

    ai_provider: str = os.getenv(
        "AI_PROVIDER", "ollama"
    ).strip().lower()

    ollama_base_url: str = os.getenv(
        "OLLAMA_BASE_URL",
        "http://localhost:11434"
    ).rstrip("/")

    ollama_model: str = os.getenv(
        "OLLAMA_MODEL", ""
    ).strip()

    comfyui_base_url: str = os.getenv(
        "COMFYUI_BASE_URL",
        "http://localhost:8188"
    ).rstrip("/")

    comfyui_workflow_path: str = os.getenv(
        "COMFYUI_WORKFLOW_PATH", ""
    ).strip()

    comfyui_duration_seconds: str = os.getenv(
        "COMFYUI_DURATION_SECONDS", ""
    ).strip()

    video_fps: int = int(os.getenv("VIDEO_FPS", "24"))

    ffmpeg_path: str = os.getenv(
        "FFMPEG_PATH", "ffmpeg"
    ).strip()

    video_cloud_enabled: bool = os.getenv("VIDEO_CLOUD_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    video_cloud_provider: str = os.getenv("VIDEO_CLOUD_PROVIDER", "none").strip().lower()
    video_cloud_api_key: str = os.getenv("VIDEO_CLOUD_API_KEY", "").strip()

    auth_secret_key: str = os.getenv("AUTH_SECRET_KEY", "").strip()
    auth_access_token_minutes: int = int(os.getenv("AUTH_ACCESS_TOKEN_MINUTES", "30"))
    auth_password_min_length: int = int(os.getenv("AUTH_PASSWORD_MIN_LENGTH", "12"))
    video_monthly_success_quota: int = int(os.getenv("VIDEO_MONTHLY_SUCCESS_QUOTA", "2"))

    max_script_chars: int = 20000

    def __post_init__(self) -> None:
        validate_provider_selection(self.video_cloud_enabled, self.video_cloud_provider)
        if self.auth_access_token_minutes < 1:
            raise ValueError("AUTH_ACCESS_TOKEN_MINUTES must be at least 1.")
        if self.auth_password_min_length < 12:
            raise ValueError("AUTH_PASSWORD_MIN_LENGTH must be at least 12.")
        if self.video_monthly_success_quota < 1:
            raise ValueError("VIDEO_MONTHLY_SUCCESS_QUOTA must be at least 1.")
        if self.app_env.strip().lower() in {"production", "prod"} and len(self.auth_secret_key) < 32:
            raise ValueError("Production requires AUTH_SECRET_KEY with at least 32 characters.")

    @property
    def cors_origins(self) -> list[str]:
        return [
            item.strip()
            for item in self.frontend_url.split(",")
            if item.strip()
        ]


settings = Settings()
