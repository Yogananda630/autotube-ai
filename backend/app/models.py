from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base

def now_utc() -> datetime:
    return datetime.now(timezone.utc)

class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(160), default="Untitled video")
    script: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String(8), default="en")
    aspect_ratio: Mapped[str] = mapped_column(String(8), default="16:9")
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)
    scenes: Mapped[list["Scene"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="Scene.number")
    jobs: Mapped[list["Job"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="Job.created_at.desc()")
    assets: Mapped[list["Asset"]] = relationship(back_populates="project", passive_deletes=True)
    owner: Mapped["User | None"] = relationship(back_populates="projects")


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    projects: Mapped[list[Project]] = relationship(back_populates="owner")
    cloud_jobs: Mapped[list["CloudVideoJob"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    monthly_quotas: Mapped[list["UserMonthlyQuota"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UserMonthlyQuota(Base):
    __tablename__ = "user_monthly_quotas"
    __table_args__ = (UniqueConstraint("user_id", "month_utc", name="uq_user_monthly_quota"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    month_utc: Mapped[str] = mapped_column(String(7))
    reserved_count: Mapped[int] = mapped_column(Integer, default=0)
    successful_count: Mapped[int] = mapped_column(Integer, default=0)
    user: Mapped[User] = relationship(back_populates="monthly_quotas")


class CloudVideoJob(Base):
    __tablename__ = "cloud_video_jobs"
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    provider_id: Mapped[str] = mapped_column(String(80), default="none")
    provider_job_id: Mapped[str | None] = mapped_column(String(200), nullable=True, unique=True)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    output_storage_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    quota_month_utc: Mapped[str] = mapped_column(String(7))
    quota_state: Mapped[str] = mapped_column(String(16), default="reserved")
    owner: Mapped[User] = relationship(back_populates="cloud_jobs")
    project: Mapped[Project] = relationship()

class Scene(Base):
    __tablename__ = "scenes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text)
    visual_prompt: Mapped[str] = mapped_column(Text)
    camera_movement: Mapped[str] = mapped_column(String(200), default="")
    lighting: Mapped[str] = mapped_column(String(200), default="")
    duration_seconds: Mapped[int] = mapped_column(Integer, default=5)
    narration: Mapped[str] = mapped_column(Text, default="")
    clip_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    project: Mapped[Project] = relationship(back_populates="scenes")
    assets: Mapped[list["Asset"]] = relationship(back_populates="scene", passive_deletes=True)

    @property
    def clip_available(self) -> bool:
        return bool(self.clip_path)


class Asset(Base):
    """Project-owned image metadata; rows with project_id=None await cleanup."""
    __tablename__ = "assets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True, nullable=True)
    scene_id: Mapped[str | None] = mapped_column(ForeignKey("scenes.id", ondelete="SET NULL"), index=True, nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    storage_ref: Mapped[str] = mapped_column(String(1000), unique=True)
    mime_type: Mapped[str] = mapped_column(String(32))
    file_size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)
    cleanup_pending: Mapped[bool] = mapped_column(default=False, index=True)
    project: Mapped[Project | None] = relationship(back_populates="assets")
    scene: Mapped[Scene | None] = relationship(back_populates="assets")

class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40), default="video_generation")
    status: Mapped[str] = mapped_column(String(32), default="PENDING")
    stage: Mapped[str] = mapped_column(String(80), default="Queued")
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    video_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)
    project: Mapped[Project] = relationship(back_populates="jobs")

    @property
    def video_available(self) -> bool:
        return bool(self.video_path)
