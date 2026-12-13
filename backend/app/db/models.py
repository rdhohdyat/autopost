"""SQLAlchemy 2.0 ORM models for the AutoPost SQLite database."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def _gen_job_id() -> str:
    return uuid.uuid4().hex[:8]


class WatchFolder(Base):
    """Local folder configured for automatic render detection."""

    __tablename__ = "watch_folders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    folder_path: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    thumb_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    recursive: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    schedule_mode: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    auto_slots_json: Mapped[str] = mapped_column(Text, default='["12:00", "18:00"]', nullable=False)
    last_scan_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)

    videos: Mapped[List["Video"]] = relationship(
        "Video",
        back_populates="watch_folder",
        passive_deletes=True,
    )


class Video(Base):
    """Catalog of unique local video files discovered by the watcher or migrated from CSV."""

    __tablename__ = "videos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    watch_folder_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("watch_folders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_path: Mapped[str] = mapped_column(String(1024), unique=True, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    relative_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    file_mtime: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    content_hash: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True)
    duration_sec: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    detected_cover_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    sidecar_caption: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="ready", nullable=False, index=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)

    watch_folder: Mapped[Optional["WatchFolder"]] = relationship(
        "WatchFolder",
        back_populates="videos",
    )
    publish_jobs: Mapped[List["PublishJob"]] = relationship(
        "PublishJob",
        back_populates="video",
        passive_deletes=True,
    )


class PublishJob(Base):
    """Core schedule/queue item displayed on the interactive calendar and processed by the worker."""

    __tablename__ = "publish_jobs"
    __table_args__ = (
        Index("ix_publish_jobs_status_scheduled_at", "status", "scheduled_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_gen_job_id)
    video_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("videos.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    file_ref: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    caption: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cover_value: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    label_ai: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="scheduled", nullable=False, index=True)
    current_stage: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    external_container_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    external_media_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    last_error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        onupdate=datetime.now,
        nullable=False,
    )

    video: Mapped[Optional["Video"]] = relationship("Video", back_populates="publish_jobs")
    attempts: Mapped[List["PublishAttempt"]] = relationship(
        "PublishAttempt",
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="PublishAttempt.attempt_no",
    )


class PublishAttempt(Base):
    """Audit trail for every publish execution attempt of a PublishJob."""

    __tablename__ = "publish_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("publish_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    attempt_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="running", nullable=False)
    stage_reached: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    error_category: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    external_container_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    external_media_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)

    job: Mapped["PublishJob"] = relationship("PublishJob", back_populates="attempts")


class AppSetting(Base):
    """Operational key-value settings persisted in SQLite."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        onupdate=datetime.now,
        nullable=False,
    )
