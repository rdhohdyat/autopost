"""Idempotent database bootstrap and one-time migration from legacy CSV/TXT files."""
from __future__ import annotations

import csv
import hashlib
import io
import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import AppSettings, get_settings, setup_logging
from app.db.database import init_db, session_scope
from app.db.models import AppSetting, PublishAttempt, PublishJob, Video, WatchFolder

logger = setup_logging()

LEGACY_TIME_FORMATS = (
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%d/%m/%Y %H.%M",
)

MEDIA_ID_RE = re.compile(r"media_id\s+([A-Za-z0-9_]+)", re.IGNORECASE)
LEADING_DT_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?)")

DEFAULT_APP_SETTINGS: Dict[str, str] = {
    "default_max_retries": "3",
    "default_auto_slots": '["12:00", "18:00"]',
    "scheduler_poll_seconds": "20",
}


@dataclass
class BootstrapSummary:
    watch_folder_created: bool = False
    migration_executed: bool = False
    jobs_migrated: int = 0
    history_only_migrated: int = 0
    backup_created: Optional[str] = None


def parse_legacy_datetime(raw: str) -> Optional[datetime]:
    text = (raw or "").strip()
    if not text:
        return None
    for fmt in LEGACY_TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def compute_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def normalize_legacy_status(raw_status: str, has_scheduled_time: bool) -> str:
    st = (raw_status or "").strip().lower()
    if st in ("", "pending"):
        return "scheduled" if has_scheduled_time else "queued"
    if st == "posted":
        return "posted"
    if st in ("gagal", "failed", "error"):
        return "failed"
    if st in ("queued", "scheduled", "uploading", "processing", "retry_wait", "cancelled"):
        return st
    return "scheduled" if has_scheduled_time else "queued"


def _extract_publish_metadata(keterangan: str) -> Tuple[Optional[datetime], Optional[str]]:
    notes = (keterangan or "").strip()
    media_id: Optional[str] = None
    published_at: Optional[datetime] = None

    m_id = MEDIA_ID_RE.search(notes)
    if m_id:
        media_id = m_id.group(1)

    m_dt = LEADING_DT_RE.search(notes)
    if m_dt:
        published_at = parse_legacy_datetime(m_dt.group(1))

    return published_at, media_id


def _load_riwayat_map(riwayat_file: Path) -> Dict[str, str]:
    result: Dict[str, str] = {}
    if not riwayat_file.is_file():
        return result
    for line in riwayat_file.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        parts = line.split("\t", 1)
        key = parts[0].strip()
        note = parts[1].strip() if len(parts) > 1 else ""
        if key:
            result[key] = note
    return result


def _get_or_create_video(
    session: Session,
    file_ref: str,
    cfg: AppSettings,
    default_folder: Optional[WatchFolder],
) -> Optional[Video]:
    cleaned = (file_ref or "").strip()
    if not cleaned:
        return None

    video_dir = cfg.video_dir.resolve()
    candidate = (video_dir / cleaned).resolve()
    source_path_str = str(candidate)

    existing = session.scalar(select(Video).where(Video.source_path == source_path_str))
    if existing is not None:
        return existing

    file_exists = candidate.is_file()
    content_hash: Optional[str] = None
    file_size = 0
    file_mtime = 0.0
    sidecar_caption: Optional[str] = None
    detected_cover_path: Optional[str] = None

    if file_exists:
        stat = candidate.stat()
        file_size = stat.st_size
        file_mtime = stat.st_mtime
        content_hash = compute_sha256(candidate)

        by_hash = session.scalar(select(Video).where(Video.content_hash == content_hash))
        if by_hash is not None:
            return by_hash

        txt_path = candidate.with_suffix(".txt")
        if txt_path.is_file():
            try:
                sidecar_caption = txt_path.read_text(encoding="utf-8").strip()
            except Exception:
                sidecar_caption = None

        thumb_dir = cfg.thumb_dir.resolve()
        if thumb_dir.is_dir():
            for ext in (".jpg", ".jpeg", ".png", ".webp"):
                c_path = (thumb_dir / (candidate.stem + ext)).resolve()
                if c_path.is_file() and thumb_dir in c_path.parents:
                    detected_cover_path = str(c_path)
                    break

    rel_path = cleaned.replace("\\", "/")
    if video_dir in candidate.parents:
        rel_path = candidate.relative_to(video_dir).as_posix()

    video = Video(
        watch_folder_id=default_folder.id if default_folder else None,
        source_path=source_path_str,
        filename=Path(cleaned).name,
        relative_path=rel_path,
        file_size_bytes=file_size,
        file_mtime=file_mtime,
        content_hash=content_hash,
        detected_cover_path=detected_cover_path,
        sidecar_caption=sidecar_caption,
        status="ready" if file_exists else "missing",
    )
    session.add(video)
    session.flush()
    return video


def _ensure_default_watch_folder(session: Session, cfg: AppSettings) -> Tuple[WatchFolder, bool]:
    existing = session.scalar(select(WatchFolder).order_by(WatchFolder.id.asc()))
    if existing is not None:
        return existing, False

    folder = WatchFolder(
        name="Folder Utama",
        folder_path=str(cfg.video_dir.resolve()),
        thumb_path=str(cfg.thumb_dir.resolve()),
        recursive=True,
        is_active=True,
        schedule_mode="manual",
        auto_slots_json='["12:00", "18:00"]',
    )
    session.add(folder)
    session.flush()
    logger.info(f"WatchFolder default dibuat dari config.env: {folder.folder_path}")
    return folder, True


def _ensure_default_settings(session: Session) -> None:
    for key, value in DEFAULT_APP_SETTINGS.items():
        if session.get(AppSetting, key) is None:
            session.add(AppSetting(key=key, value=value))


def bootstrap_database(settings: Optional[AppSettings] = None) -> BootstrapSummary:
    """Initialize tables, seed defaults, and perform one-time CSV/TXT migration."""
    cfg = settings or get_settings()
    init_db()
    summary = BootstrapSummary()

    with session_scope() as session:
        _ensure_default_settings(session)
        default_folder, created_folder = _ensure_default_watch_folder(session, cfg)
        summary.watch_folder_created = created_folder

        migrated_flag = session.get(AppSetting, "csv_migrated_at")
        if migrated_flag is not None:
            return summary

        riwayat_map = _load_riwayat_map(cfg.riwayat_file)
        seen_history_keys: set[str] = set()
        used_job_ids: set[str] = set(session.scalars(select(PublishJob.id)).all())

        if cfg.jadwal_file.is_file():
            raw_text = cfg.jadwal_file.read_text(encoding="utf-8-sig")
            first_line = raw_text.splitlines()[0] if raw_text else ""
            delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
            rows = list(csv.DictReader(io.StringIO(raw_text), delimiter=delimiter))

            for row in rows:
                file_ref = (row.get("file") or "").strip()
                caption = (row.get("caption") or "").strip()
                waktu_raw = (row.get("waktu") or "").strip()
                cover = (row.get("cover") or "").strip()
                status_raw = (row.get("status") or "").strip()
                keterangan = (row.get("keterangan") or "").strip()
                raw_id = (row.get("id") or "").strip()

                if not file_ref and not caption and not waktu_raw:
                    continue

                scheduled_dt = parse_legacy_datetime(waktu_raw)
                history_key = f"{file_ref}|{waktu_raw}"
                seen_history_keys.add(history_key)

                status_norm = normalize_legacy_status(status_raw, scheduled_dt is not None)
                if history_key in riwayat_map:
                    status_norm = "posted"
                    if not keterangan:
                        keterangan = riwayat_map[history_key] or "tercatat di riwayat"

                published_at, media_id = _extract_publish_metadata(keterangan)
                job_id = raw_id if (raw_id and raw_id not in used_job_ids) else uuid.uuid4().hex[:8]
                while job_id in used_job_ids:
                    job_id = uuid.uuid4().hex[:8]
                used_job_ids.add(job_id)

                video = _get_or_create_video(session, file_ref, cfg, default_folder)

                job = PublishJob(
                    id=job_id,
                    video_id=video.id if video else None,
                    file_ref=file_ref,
                    caption=caption,
                    cover_value=cover,
                    scheduled_at=scheduled_dt,
                    status=status_norm,
                    attempt_count=1 if status_norm in ("posted", "failed") else 0,
                    published_at=published_at if status_norm == "posted" else None,
                    external_media_id=media_id if status_norm == "posted" else None,
                    last_error_message=keterangan if status_norm == "failed" else None,
                    notes=keterangan,
                )
                session.add(job)
                session.flush()

                if status_norm in ("posted", "failed"):
                    attempt_time = published_at or scheduled_dt or datetime.now()
                    session.add(
                        PublishAttempt(
                            job_id=job.id,
                            attempt_no=1,
                            started_at=attempt_time,
                            finished_at=attempt_time,
                            status=status_norm,
                            stage_reached="Migrated from legacy jadwal.csv",
                            error_category="permanent" if status_norm == "failed" else None,
                            error_message=keterangan if status_norm == "failed" else None,
                            external_media_id=media_id if status_norm == "posted" else None,
                        )
                    )

                summary.jobs_migrated += 1

            # Create non-destructive backup once
            backup_path = cfg.jadwal_file.with_suffix(cfg.jadwal_file.suffix + ".bak")
            if not backup_path.exists():
                shutil.copy2(cfg.jadwal_file, backup_path)
                summary.backup_created = str(backup_path)

        # Import any riwayat_posting.txt entries not already represented in jadwal.csv
        for key, note in riwayat_map.items():
            if key in seen_history_keys or "|" not in key:
                continue
            file_ref, waktu_raw = key.split("|", 1)
            file_ref = file_ref.strip()
            waktu_raw = waktu_raw.strip()
            scheduled_dt = parse_legacy_datetime(waktu_raw)
            published_at, media_id = _extract_publish_metadata(note)

            job_id = uuid.uuid4().hex[:8]
            while job_id in used_job_ids:
                job_id = uuid.uuid4().hex[:8]
            used_job_ids.add(job_id)

            video = _get_or_create_video(session, file_ref, cfg, default_folder)
            job = PublishJob(
                id=job_id,
                video_id=video.id if video else None,
                file_ref=file_ref,
                caption="",
                cover_value="",
                scheduled_at=scheduled_dt,
                status="posted",
                attempt_count=1,
                published_at=published_at or scheduled_dt,
                external_media_id=media_id,
                notes=note or "tercatat di riwayat",
            )
            session.add(job)
            session.flush()
            session.add(
                PublishAttempt(
                    job_id=job.id,
                    attempt_no=1,
                    started_at=published_at or scheduled_dt or datetime.now(),
                    finished_at=published_at or scheduled_dt or datetime.now(),
                    status="posted",
                    stage_reached="Migrated from legacy riwayat_posting.txt",
                    external_media_id=media_id,
                )
            )
            summary.history_only_migrated += 1

        session.add(
            AppSetting(
                key="csv_migrated_at",
                value=datetime.now().isoformat(timespec="seconds"),
            )
        )
        summary.migration_executed = True

        total_jobs = session.scalar(select(func.count()).select_from(PublishJob)) or 0
        logger.info(
            f"Migrasi awal ke SQLite selesai: {summary.jobs_migrated} dari jadwal.csv, "
            f"{summary.history_only_migrated} dari riwayat_posting.txt (total {total_jobs} job)."
        )

    return summary
