"""Pydantic request and response schemas for the AutoPost API."""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class ScheduleBase(BaseModel):
    file: str = Field(..., min_length=1, description="Nama/path relatif file video")
    caption: str = Field("", description="Caption Reels (kosong = baca file .txt bernama sama jika ada)")
    waktu: Optional[str] = Field(None, description="Waktu tayang, format YYYY-MM-DD HH:MM atau ISO 8601 (kosong = masuk Inbox)")
    cover: str = Field("", description="Nama file cover di THUMB_DIR atau angka detik frame video")
    label_ai: Optional[bool] = Field(None, description="Override label AI (kosong = ikut pengaturan global)")
    video_id: Optional[int] = Field(None, description="ID video di database (opsional)")


class ScheduleCreate(ScheduleBase):
    status: Optional[str] = Field(None, description="Status awal jadwal (otomatis scheduled/queued jika kosong)")


class ScheduleUpdate(BaseModel):
    file: Optional[str] = None
    caption: Optional[str] = None
    waktu: Optional[str] = None
    cover: Optional[str] = None
    label_ai: Optional[bool] = None
    status: Optional[str] = None
    keterangan: Optional[str] = None


class JobRescheduleRequest(BaseModel):
    scheduled_at: str = Field(..., min_length=1, description="Waktu tayang baru (YYYY-MM-DD HH:MM atau ISO 8601)")


class ScheduleItem(BaseModel):
    id: str
    video_id: Optional[int] = None
    file: str
    caption: str
    waktu: str
    scheduled_at: Optional[str] = None
    cover: str
    label_ai: Optional[bool] = None
    status: str
    current_stage: Optional[str] = None
    attempt_count: int = 0
    max_retries: int = 3
    next_retry_at: Optional[str] = None
    published_at: Optional[str] = None
    external_media_id: Optional[str] = None
    last_error_message: Optional[str] = None
    keterangan: str
    video_exists: bool = False
    video_url: Optional[str] = None
    cover_preview_url: Optional[str] = None
    is_due: bool = False


class ScheduleStats(BaseModel):
    total: int
    queued: int = 0
    scheduled: int = 0
    pending: int = 0
    uploading: int = 0
    retry_wait: int = 0
    posted: int = 0
    failed: int = 0
    gagal: int = 0


class ScheduleListResponse(BaseModel):
    items: List[ScheduleItem]
    stats: ScheduleStats


class CalendarResponse(BaseModel):
    start: str
    end: str
    items: List[ScheduleItem]
    stats: ScheduleStats


class PublishAttemptItem(BaseModel):
    id: int
    job_id: str
    attempt_no: int
    started_at: str
    finished_at: Optional[str] = None
    status: str
    stage_reached: Optional[str] = None
    error_category: Optional[str] = None
    error_message: Optional[str] = None
    external_container_id: Optional[str] = None
    external_media_id: Optional[str] = None


class MediaFileItem(BaseModel):
    name: str
    relative_path: str
    size_bytes: int
    modified_at: str
    url: str
    caption_txt: Optional[str] = None
    matched_cover: Optional[str] = None
    matched_cover_url: Optional[str] = None


class MediaListResponse(BaseModel):
    directory: str
    directory_exists: bool
    items: List[MediaFileItem]


class InstagramAccount(BaseModel):
    id: str
    username: Optional[str] = None


class SystemCheckResponse(BaseModel):
    ok: bool
    token_configured: bool
    accounts: List[InstagramAccount] = []
    target_account: Optional[InstagramAccount] = None
    video_dir: str
    video_dir_exists: bool
    thumb_dir: str
    thumb_dir_exists: bool
    jadwal_file: str
    jadwal_exists: bool
    cloudflared_found: bool
    cloudflared_path: Optional[str] = None
    label_ai: bool
    error: Optional[str] = None


class SettingsResponse(BaseModel):
    token_configured: bool
    ig_access_token_masked: str
    ig_username: str
    video_dir: str
    thumb_dir: str
    jadwal_file: str
    interval_menit: int
    label_ai: bool
    api_version: str
    tunnel_port: int
    cloudflared_path: str
    max_retries: int = 3


class SettingsUpdateRequest(BaseModel):
    ig_access_token: Optional[str] = None
    ig_username: Optional[str] = None
    video_dir: Optional[str] = None
    thumb_dir: Optional[str] = None
    jadwal_file: Optional[str] = None
    interval_menit: Optional[int] = Field(None, ge=1, le=1440)
    label_ai: Optional[bool] = None
    api_version: Optional[str] = None
    tunnel_port: Optional[int] = Field(None, ge=1024, le=65535)
    cloudflared_path: Optional[str] = None
    max_retries: Optional[int] = Field(None, ge=0, le=10)


class SchedulerStatusResponse(BaseModel):
    loop_running: bool
    is_posting: bool
    current_file: Optional[str] = None
    current_stage: Optional[str] = None
    interval_menit: int
    last_run_at: Optional[str] = None
    next_run_at: Optional[str] = None
    last_error: Optional[str] = None
    stats: ScheduleStats


class LogsResponse(BaseModel):
    lines: List[str]
    total_lines: int
    matched_lines: int = 0


class ActionResponse(BaseModel):
    ok: bool
    message: str


class WatchFolderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    folder_path: str = Field(..., min_length=1)
    thumb_path: Optional[str] = None
    recursive: bool = True
    is_active: bool = True
    schedule_mode: str = Field("manual", description="'manual' atau 'auto_slot'")
    auto_slots: List[str] = Field(default_factory=lambda: ["12:00", "18:00"])
    scan_now: bool = True


class WatchFolderUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    folder_path: Optional[str] = Field(None, min_length=1)
    thumb_path: Optional[str] = None
    recursive: Optional[bool] = None
    is_active: Optional[bool] = None
    schedule_mode: Optional[str] = None
    auto_slots: Optional[List[str]] = None


class WatchFolderItem(BaseModel):
    id: int
    name: str
    folder_path: str
    folder_exists: bool
    thumb_path: Optional[str] = None
    thumb_exists: bool = False
    recursive: bool
    is_active: bool
    schedule_mode: str
    auto_slots: List[str]
    video_count: int = 0
    queued_count: int = 0
    last_scan_at: Optional[str] = None
    created_at: str


class WatchFolderListResponse(BaseModel):
    watcher_running: bool
    watched_count: int
    pending_stability_count: int
    items: List[WatchFolderItem]


class WatchFolderValidateRequest(BaseModel):
    path: str = Field(..., min_length=1)
    recursive: bool = True


class WatchFolderValidateResponse(BaseModel):
    path: str
    resolved_path: str
    exists: bool
    is_dir: bool
    readable: bool
    video_count: int = 0
    message: str


class WatchFolderScanResponse(BaseModel):
    folder_id: int
    folder_path: str
    directory_exists: bool
    scanned: int
    ingested: int
    duplicates: int
    skipped: int
    ignored: int
    missing_marked: int
    errors: int


class VideoInboxItem(BaseModel):
    video_id: int
    job_id: str
    watch_folder_id: Optional[int] = None
    watch_folder_name: Optional[str] = None
    filename: str
    relative_path: str
    source_path: str
    file_size_bytes: int
    duration_sec: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    sidecar_caption: Optional[str] = None
    caption: str = ""
    cover_value: str = ""
    cover_url: Optional[str] = None
    stream_url: str
    video_exists: bool = True
    detected_at: str


class VideoInboxResponse(BaseModel):
    total: int
    items: List[VideoInboxItem]


class IgnoredVideoItem(BaseModel):
    video_id: int
    watch_folder_id: Optional[int] = None
    watch_folder_name: Optional[str] = None
    filename: str
    relative_path: str
    source_path: str
    file_size_bytes: int
    duration_sec: Optional[float] = None
    cover_url: Optional[str] = None
    video_exists: bool
    detected_at: str


class IgnoredVideoListResponse(BaseModel):
    total: int
    items: List[IgnoredVideoItem]


class VideoRestoreResponse(BaseModel):
    ok: bool
    message: str
    video_id: int
    job_id: Optional[str] = None
    created_job: bool
    video_exists: bool
