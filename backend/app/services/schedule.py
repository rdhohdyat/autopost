"""SQLite-backed CRUD, calendar queries, and utilities for PublishJob schedules."""
from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Optional, Tuple
from urllib.parse import quote

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config import AppSettings, get_settings, setup_logging
from app.db.bootstrap import compute_sha256
from app.db.database import session_scope
from app.db.models import PublishAttempt, PublishJob, Video, WatchFolder
from app.schemas import (
    PublishAttemptItem,
    ScheduleCreate,
    ScheduleItem,
    ScheduleStats,
    ScheduleUpdate,
)
from app.services.app_settings import get_default_max_retries
from app.services.event_bus import event_bus

logger = setup_logging()

EKST_COVER = (".jpg", ".jpeg", ".png", ".webp")
LOCKED_STATUSES = frozenset({"posted", "uploading", "processing"})
VALID_STATUSES = frozenset(
    {"queued", "scheduled", "uploading", "processing", "retry_wait", "posted", "failed", "cancelled"}
)

FORMAT_WAKTU = (
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%d/%m/%Y %H.%M",
)


def parse_waktu(s: Optional[str], end_of_day_if_date_only: bool = False) -> Optional[datetime]:
    """Parse flexible date/time string (including ISO 8601) into local naive datetime."""
    raw = (s or "").strip()
    if not raw:
        return None

    date_only = len(raw) == 10 and raw[4] == "-" and raw[7] == "-"
    if date_only:
        try:
            dt = datetime.strptime(raw, "%Y-%m-%d")
            return dt.replace(hour=23, minute=59, second=59) if end_of_day_if_date_only else dt
        except ValueError:
            return None

    # Handle ISO 8601 (e.g., FullCalendar sends 2026-12-01T00:00:00+07:00 or ...Z)
    iso_candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt.replace(microsecond=0)
    except ValueError:
        pass

    for fmt in FORMAT_WAKTU:
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def require_waktu(s: str, end_of_day_if_date_only: bool = False) -> datetime:
    dt = parse_waktu(s, end_of_day_if_date_only=end_of_day_if_date_only)
    if dt is None:
        raise ValueError(
            "Format waktu tidak valid. Gunakan YYYY-MM-DD HH:MM atau ISO 8601 (contoh: 2026-12-15 18:00)"
        )
    return dt


def normalize_waktu(s: str) -> str:
    return require_waktu(s).strftime("%Y-%m-%d %H:%M")


def normalize_status(raw_status: Optional[str], has_scheduled_at: bool = True) -> str:
    st = (raw_status or "").strip().lower()
    if not st or st == "pending":
        return "scheduled" if has_scheduled_at else "queued"
    if st == "gagal":
        return "failed"
    if st in VALID_STATUSES:
        return st
    raise ValueError(f"Status tidak valid: {raw_status}")


def ambil_cover(
    cover_value: str,
    video_path: Path,
    settings: Optional[AppSettings] = None,
) -> Tuple[Optional[Path], Optional[int]]:
    """Cover: angka = detik frame video (mis. 3.5), nama file = gambar di THUMB_DIR.
    Kosong = pakai gambar di THUMB_DIR yang namanya sama dengan video kalau ada."""
    cfg = settings or get_settings()
    thumb_dir = cfg.thumb_dir.resolve()
    isi = (cover_value or "").strip()
    if isi:
        try:
            return None, int(float(isi.replace(",", ".")) * 1000)
        except ValueError:
            p = Path(isi)
            if p.is_absolute() and p.is_file():
                return p.resolve(), None
            gambar = (thumb_dir / isi).resolve()
            if not gambar.is_file() or thumb_dir not in gambar.parents:
                raise RuntimeError(f"gambar cover {isi} tidak ditemukan di {thumb_dir}")
            return gambar, None

    for ext in EKST_COVER:
        gambar = (thumb_dir / (video_path.stem + ext)).resolve()
        if gambar.is_file() and thumb_dir in gambar.parents:
            return gambar, None
    return None, None


def ambil_caption(caption: str, video_path: Path) -> str:
    if (caption or "").strip():
        return caption.strip()
    txt = video_path.with_suffix(".txt")
    return txt.read_text(encoding="utf-8").strip() if txt.exists() else ""


def _resolve_video_path(job: PublishJob, cfg: AppSettings) -> Tuple[Optional[Path], Optional[str]]:
    video_dir = cfg.video_dir.resolve()

    if job.video is not None and job.video.source_path:
        src = Path(job.video.source_path)
        if src.is_file():
            return src, f"/api/videos/{job.video.id}/stream"

    file_val = (job.file_ref or (job.video.relative_path if job.video else "") or "").strip()
    if file_val:
        candidate = (video_dir / file_val).resolve()
        if candidate.is_file() and video_dir in candidate.parents:
            rel = candidate.relative_to(video_dir).as_posix()
            return candidate, f"/api/media/videos/{quote(rel)}"
    return None, None


def _to_schedule_item(job: PublishJob, cfg: AppSettings) -> ScheduleItem:
    thumb_dir = cfg.thumb_dir.resolve()
    video_path, video_url = _resolve_video_path(job, cfg)
    video_exists = video_path is not None

    cover_preview_url: Optional[str] = None
    cover_val = (job.cover_value or "").strip()
    if cover_val:
        try:
            float(cover_val.replace(",", "."))
        except ValueError:
            c_path = (thumb_dir / cover_val).resolve()
            if c_path.is_file() and thumb_dir in c_path.parents:
                rel_c = c_path.relative_to(thumb_dir).as_posix()
                cover_preview_url = f"/api/media/thumbs/{quote(rel_c)}"
            elif job.video is not None and job.video.detected_cover_path and Path(job.video.detected_cover_path).is_file():
                cover_preview_url = f"/api/videos/{job.video.id}/cover"
    elif job.video is not None and job.video.detected_cover_path and Path(job.video.detected_cover_path).is_file():
        cover_preview_url = f"/api/videos/{job.video.id}/cover"
    elif video_path is not None:
        for ext in EKST_COVER:
            c_path = (thumb_dir / (video_path.stem + ext)).resolve()
            if c_path.is_file() and thumb_dir in c_path.parents:
                rel_c = c_path.relative_to(thumb_dir).as_posix()
                cover_preview_url = f"/api/media/thumbs/{quote(rel_c)}"
                break

    waktu_str = job.scheduled_at.strftime("%Y-%m-%d %H:%M") if job.scheduled_at else ""
    scheduled_iso = job.scheduled_at.isoformat(timespec="seconds") if job.scheduled_at else None
    now = datetime.now()
    is_due = (
        job.status == "scheduled"
        and job.scheduled_at is not None
        and job.scheduled_at <= now
    ) or (
        job.status == "retry_wait"
        and job.next_retry_at is not None
        and job.next_retry_at <= now
    )

    file_display = job.file_ref or (job.video.relative_path if job.video else "") or (
        job.video.filename if job.video else ""
    )
    keterangan = job.notes or job.last_error_message or ""

    return ScheduleItem(
        id=job.id,
        video_id=job.video_id,
        file=file_display,
        caption=job.caption or "",
        waktu=waktu_str,
        scheduled_at=scheduled_iso,
        cover=cover_val,
        label_ai=job.label_ai,
        status=job.status,
        current_stage=job.current_stage,
        attempt_count=job.attempt_count,
        max_retries=job.max_retries,
        next_retry_at=job.next_retry_at.isoformat(timespec="seconds") if job.next_retry_at else None,
        published_at=job.published_at.isoformat(timespec="seconds") if job.published_at else None,
        external_media_id=job.external_media_id,
        last_error_message=job.last_error_message,
        keterangan=keterangan,
        video_exists=video_exists,
        video_url=video_url,
        cover_preview_url=cover_preview_url,
        is_due=is_due,
    )


def compute_stats_from_jobs(jobs: Iterable[PublishJob]) -> ScheduleStats:
    counts = {
        "queued": 0,
        "scheduled": 0,
        "uploading": 0,
        "retry_wait": 0,
        "posted": 0,
        "failed": 0,
    }
    total = 0
    for j in jobs:
        total += 1
        st = (j.status or "").lower()
        if st == "queued":
            counts["queued"] += 1
        elif st in ("scheduled", "pending", ""):
            counts["scheduled"] += 1
        elif st in ("uploading", "processing"):
            counts["uploading"] += 1
        elif st == "retry_wait":
            counts["retry_wait"] += 1
        elif st == "posted":
            counts["posted"] += 1
        elif st in ("failed", "gagal"):
            counts["failed"] += 1

    return ScheduleStats(
        total=total,
        queued=counts["queued"],
        scheduled=counts["scheduled"],
        pending=counts["scheduled"],
        uploading=counts["uploading"],
        retry_wait=counts["retry_wait"],
        posted=counts["posted"],
        failed=counts["failed"],
        gagal=counts["failed"],
    )


def compute_stats_db(session: Session) -> ScheduleStats:
    rows = session.execute(select(PublishJob.status, func.count()).group_by(PublishJob.status)).all()
    counts = {
        "queued": 0,
        "scheduled": 0,
        "uploading": 0,
        "retry_wait": 0,
        "posted": 0,
        "failed": 0,
    }
    total = 0
    for st_raw, cnt in rows:
        total += int(cnt)
        st = (st_raw or "").lower()
        if st == "queued":
            counts["queued"] += int(cnt)
        elif st in ("scheduled", "pending", ""):
            counts["scheduled"] += int(cnt)
        elif st in ("uploading", "processing"):
            counts["uploading"] += int(cnt)
        elif st == "retry_wait":
            counts["retry_wait"] += int(cnt)
        elif st == "posted":
            counts["posted"] += int(cnt)
        elif st in ("failed", "gagal"):
            counts["failed"] += int(cnt)

    return ScheduleStats(
        total=total,
        queued=counts["queued"],
        scheduled=counts["scheduled"],
        pending=counts["scheduled"],
        uploading=counts["uploading"],
        retry_wait=counts["retry_wait"],
        posted=counts["posted"],
        failed=counts["failed"],
        gagal=counts["failed"],
    )


def _apply_status_and_search_filters(stmt, status: Optional[str], search: Optional[str]):
    if status and status.lower() != "all":
        target = status.lower().strip()
        if target in ("pending", "scheduled"):
            stmt = stmt.where(PublishJob.status == "scheduled")
        elif target in ("gagal", "failed"):
            stmt = stmt.where(PublishJob.status == "failed")
        elif target == "uploading":
            stmt = stmt.where(PublishJob.status.in_(("uploading", "processing")))
        else:
            stmt = stmt.where(PublishJob.status == target)

    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                PublishJob.file_ref.ilike(like),
                PublishJob.caption.ilike(like),
                PublishJob.notes.ilike(like),
                PublishJob.last_error_message.ilike(like),
            )
        )
    return stmt


def _link_or_upsert_video(
    session: Session,
    file_ref: str,
    video_id: Optional[int],
    cfg: AppSettings,
) -> Optional[Video]:
    if video_id is not None:
        existing_by_id = session.get(Video, video_id)
        if existing_by_id is None:
            raise ValueError(f"Video ID {video_id} tidak ditemukan")
        return existing_by_id

    cleaned = (file_ref or "").strip()
    if not cleaned:
        return None

    video_dir = cfg.video_dir.resolve()
    candidate = (video_dir / cleaned).resolve()
    source_path_str = str(candidate)

    existing = session.scalar(select(Video).where(Video.source_path == source_path_str))
    if existing is not None:
        return existing

    if not (candidate.is_file() and video_dir in candidate.parents):
        return None

    stat = candidate.stat()
    content_hash = compute_sha256(candidate)
    by_hash = session.scalar(select(Video).where(Video.content_hash == content_hash))
    if by_hash is not None:
        return by_hash

    default_folder = session.scalar(select(WatchFolder).order_by(WatchFolder.id.asc()))
    rel = candidate.relative_to(video_dir).as_posix()
    video = Video(
        watch_folder_id=default_folder.id if default_folder else None,
        source_path=source_path_str,
        filename=candidate.name,
        relative_path=rel,
        file_size_bytes=stat.st_size,
        file_mtime=stat.st_mtime,
        content_hash=content_hash,
        status="ready",
    )
    session.add(video)
    session.flush()
    return video


def list_schedules(
    status: Optional[str] = None,
    search: Optional[str] = None,
) -> Tuple[List[ScheduleItem], ScheduleStats]:
    cfg = get_settings()
    with session_scope() as session:
        stats = compute_stats_db(session)
        stmt = select(PublishJob).options(joinedload(PublishJob.video))
        stmt = _apply_status_and_search_filters(stmt, status, search)
        stmt = stmt.order_by(PublishJob.scheduled_at.asc().nullslast(), PublishJob.created_at.desc())
        jobs = session.scalars(stmt).unique().all()
        items = [_to_schedule_item(j, cfg) for j in jobs]
        return items, stats


def list_calendar_jobs(
    start: str,
    end: str,
    status: Optional[str] = None,
    search: Optional[str] = None,
) -> Tuple[datetime, datetime, List[ScheduleItem], ScheduleStats]:
    start_dt = require_waktu(start, end_of_day_if_date_only=False)
    end_dt = require_waktu(end, end_of_day_if_date_only=True)
    if end_dt < start_dt:
        raise ValueError("Tanggal akhir (end) tidak boleh lebih kecil dari tanggal awal (start)")

    cfg = get_settings()
    with session_scope() as session:
        base_range = (
            select(PublishJob)
            .options(joinedload(PublishJob.video))
            .where(
                PublishJob.scheduled_at.is_not(None),
                PublishJob.scheduled_at >= start_dt,
                PublishJob.scheduled_at <= end_dt,
            )
        )
        all_in_range = session.scalars(base_range).unique().all()
        stats = compute_stats_from_jobs(all_in_range)

        filtered_stmt = _apply_status_and_search_filters(base_range, status, search).order_by(
            PublishJob.scheduled_at.asc()
        )
        jobs = session.scalars(filtered_stmt).unique().all()
        items = [_to_schedule_item(j, cfg) for j in jobs]
        return start_dt, end_dt, items, stats


def get_schedule(item_id: str) -> Optional[ScheduleItem]:
    cfg = get_settings()
    with session_scope() as session:
        stmt = (
            select(PublishJob)
            .options(joinedload(PublishJob.video))
            .where(PublishJob.id == item_id)
        )
        job = session.scalar(stmt)
        return _to_schedule_item(job, cfg) if job is not None else None


def create_schedule(payload: ScheduleCreate) -> ScheduleItem:
    cfg = get_settings()
    scheduled_dt = require_waktu(payload.waktu) if (payload.waktu and payload.waktu.strip()) else None
    status_norm = normalize_status(payload.status, has_scheduled_at=scheduled_dt is not None)
    if status_norm == "scheduled" and scheduled_dt is None:
        raise ValueError("Waktu tayang wajib diisi untuk status scheduled")

    with session_scope() as session:
        video = _link_or_upsert_video(session, payload.file, payload.video_id, cfg)
        file_ref = payload.file.strip() or (video.relative_path if video else "")
        job = PublishJob(
            id=uuid.uuid4().hex[:8],
            video_id=video.id if video else None,
            file_ref=file_ref,
            caption=(payload.caption or "").strip(),
            cover_value=(payload.cover or "").strip(),
            label_ai=payload.label_ai,
            scheduled_at=scheduled_dt,
            status=status_norm,
            max_retries=get_default_max_retries(session),
            notes="",
        )
        session.add(job)
        session.flush()
        session.refresh(job)
        if job.video_id:
            _ = job.video
        result = _to_schedule_item(job, cfg)
    event_bus.publish("job_updated", {"job_id": result.id, "status": result.status, "action": "created"})
    return result


def update_schedule(item_id: str, payload: ScheduleUpdate) -> Optional[ScheduleItem]:
    cfg = get_settings()
    with session_scope() as session:
        stmt = (
            select(PublishJob)
            .options(joinedload(PublishJob.video))
            .where(PublishJob.id == item_id)
        )
        job = session.scalar(stmt)
        if job is None:
            return None

        if payload.file is not None:
            new_file = payload.file.strip()
            job.file_ref = new_file
            linked = _link_or_upsert_video(session, new_file, None, cfg)
            if linked is not None:
                job.video_id = linked.id
                job.video = linked
        if payload.caption is not None:
            job.caption = payload.caption.strip()
        if payload.waktu is not None:
            if payload.waktu.strip() == "":
                job.scheduled_at = None
            else:
                job.scheduled_at = require_waktu(payload.waktu)
        if payload.cover is not None:
            job.cover_value = payload.cover.strip()
        if payload.label_ai is not None:
            job.label_ai = payload.label_ai
        if payload.status is not None:
            job.status = normalize_status(payload.status, has_scheduled_at=job.scheduled_at is not None)
        if payload.keterangan is not None:
            job.notes = payload.keterangan.strip()

        session.flush()
        result = _to_schedule_item(job, cfg)
    event_bus.publish("job_updated", {"job_id": result.id, "status": result.status, "action": "updated"})
    return result


def reschedule_job(item_id: str, scheduled_at_raw: str) -> Optional[ScheduleItem]:
    """Quick drag-and-drop reschedule for calendar events or Inbox items."""
    new_dt = require_waktu(scheduled_at_raw)
    cfg = get_settings()
    with session_scope() as session:
        stmt = (
            select(PublishJob)
            .options(joinedload(PublishJob.video))
            .where(PublishJob.id == item_id)
        )
        job = session.scalar(stmt)
        if job is None:
            return None
        if job.status in LOCKED_STATUSES:
            raise ValueError(
                f"Jadwal dengan status '{job.status}' tidak dapat diubah waktunya"
            )

        job.scheduled_at = new_dt
        if job.status in ("queued", "failed", "retry_wait", "cancelled"):
            job.status = "scheduled"
            job.next_retry_at = None
            job.last_error_message = None
            job.last_error_code = None
            job.current_stage = None
        session.flush()
        result = _to_schedule_item(job, cfg)
    event_bus.publish(
        "job_updated",
        {
            "job_id": result.id,
            "status": result.status,
            "scheduled_at": result.scheduled_at,
            "action": "rescheduled",
        },
    )
    return result


def unschedule_job(item_id: str) -> Optional[ScheduleItem]:
    """Move a scheduled/failed job back to the unscheduled Inbox (queued)."""
    cfg = get_settings()
    with session_scope() as session:
        stmt = (
            select(PublishJob)
            .options(joinedload(PublishJob.video))
            .where(PublishJob.id == item_id)
        )
        job = session.scalar(stmt)
        if job is None:
            return None
        if job.status in LOCKED_STATUSES:
            raise ValueError(
                f"Jadwal dengan status '{job.status}' tidak dapat dikembalikan ke Inbox"
            )

        job.scheduled_at = None
        job.status = "queued"
        job.next_retry_at = None
        job.current_stage = None
        session.flush()
        result = _to_schedule_item(job, cfg)
    event_bus.publish("job_updated", {"job_id": result.id, "status": "queued", "action": "unscheduled"})
    return result


def delete_schedule(item_id: str) -> bool:
    with session_scope() as session:
        job = session.get(PublishJob, item_id)
        if job is None:
            return False
        if job.status in ("uploading", "processing"):
            raise ValueError("Jadwal sedang diproses upload dan tidak dapat dihapus saat ini")
        session.delete(job)
    event_bus.publish("job_updated", {"job_id": item_id, "status": "deleted", "action": "deleted"})
    return True


def reset_schedule_to_pending(item_id: str) -> Optional[ScheduleItem]:
    """Reset a failed/posted job back to scheduled (or queued if no time set)."""
    cfg = get_settings()
    with session_scope() as session:
        stmt = (
            select(PublishJob)
            .options(joinedload(PublishJob.video))
            .where(PublishJob.id == item_id)
        )
        job = session.scalar(stmt)
        if job is None:
            return None
        if job.status in ("uploading", "processing"):
            raise ValueError("Jadwal sedang diproses upload")

        job.status = "scheduled" if job.scheduled_at is not None else "queued"
        job.attempt_count = 0
        job.next_retry_at = None
        job.current_stage = None
        job.last_error_code = None
        job.last_error_message = None
        job.notes = ""
        session.flush()
        result = _to_schedule_item(job, cfg)
    event_bus.publish("job_updated", {"job_id": result.id, "status": result.status, "action": "retried"})
    return result


def list_job_attempts(item_id: str) -> Optional[List[PublishAttemptItem]]:
    with session_scope() as session:
        job = session.get(PublishJob, item_id)
        if job is None:
            return None
        stmt = (
            select(PublishAttempt)
            .where(PublishAttempt.job_id == item_id)
            .order_by(PublishAttempt.attempt_no.desc(), PublishAttempt.id.desc())
        )
        attempts = session.scalars(stmt).all()
        return [
            PublishAttemptItem(
                id=a.id,
                job_id=a.job_id,
                attempt_no=a.attempt_no,
                started_at=a.started_at.isoformat(timespec="seconds"),
                finished_at=a.finished_at.isoformat(timespec="seconds") if a.finished_at else None,
                status=a.status,
                stage_reached=a.stage_reached,
                error_category=a.error_category,
                error_message=a.error_message,
                external_container_id=a.external_container_id,
                external_media_id=a.external_media_id,
            )
            for a in attempts
        ]
