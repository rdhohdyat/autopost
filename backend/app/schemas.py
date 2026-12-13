"""Pydantic request and response schemas for the IG Autopost API."""
from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field


class ScheduleBase(BaseModel):
    file: str = Field(..., min_length=1, description="Nama file video di VIDEO_DIR")
    caption: str = Field("", description="Caption Reels (kosong = baca file .txt bernama sama jika ada)")
    waktu: str = Field(..., min_length=1, description="Waktu tayang, format YYYY-MM-DD HH:MM")
    cover: str = Field("", description="Nama file cover di THUMB_DIR atau angka detik frame video")


class ScheduleCreate(ScheduleBase):
    status: str = Field("pending", description="Status awal jadwal")


class ScheduleUpdate(BaseModel):
    file: Optional[str] = None
    caption: Optional[str] = None
    waktu: Optional[str] = None
    cover: Optional[str] = None
    status: Optional[str] = None
    keterangan: Optional[str] = None


class ScheduleItem(BaseModel):
    id: str
    file: str
    caption: str
    waktu: str
    cover: str
    status: str
    keterangan: str
    video_exists: bool = False
    video_url: Optional[str] = None
    cover_preview_url: Optional[str] = None
    is_due: bool = False


class ScheduleStats(BaseModel):
    total: int
    pending: int
    posted: int
    gagal: int


class ScheduleListResponse(BaseModel):
    items: List[ScheduleItem]
    stats: ScheduleStats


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


class ActionResponse(BaseModel):
    ok: bool
    message: str
