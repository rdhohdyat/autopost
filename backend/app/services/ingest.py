"""Video ingestion pipeline: 2-stage SHA-256 deduplication, auto-match .txt/cover, and optional ffprobe."""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import get_settings, setup_logging
from app.db.bootstrap import compute_sha256
from app.db.database import session_scope
from app.db.models import PublishJob, Video, WatchFolder
from app.services.app_settings import get_default_max_retries
from app.services.auto_scheduler import find_next_available_slot, resolve_slots_for_folder
from app.services.event_bus import event_bus

logger = setup_logging()

VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v", ".webm")
TEMP_EXTENSIONS = (".tmp", ".part", ".crdownload", ".partial", ".download")
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")

_ingest_lock = threading.RLock()


@dataclass
class IngestResult:
    outcome: str  # "ingested" | "skipped" | "duplicate" | "ignored" | "error"
    video_id: Optional[int] = None
    job_id: Optional[str] = None
    message: str = ""


@dataclass
class ScanSummary:
    folder_id: int
    folder_path: str
    directory_exists: bool
    scanned: int = 0
    ingested: int = 0
    duplicates: int = 0
    skipped: int = 0
    ignored: int = 0
    missing_marked: int = 0
    errors: int = 0


def is_candidate_video_file(path: Path, thumb_dir: Optional[Path] = None) -> bool:
    """Return True if path looks like a valid, non-temporary video file outside thumb_dir."""
    name = path.name
    if not name or name.startswith(".") or name.startswith("~"):
        return False

    lower_name = name.lower()
    if any(lower_name.endswith(ext) for ext in TEMP_EXTENSIONS):
        return False

    if path.suffix.lower() not in VIDEO_EXTENSIONS:
        return False

    if thumb_dir is not None:
        try:
            resolved = path.resolve()
            resolved_thumb = thumb_dir.resolve()
            if resolved_thumb == resolved or resolved_thumb in resolved.parents:
                return False
        except OSError:
            return False

    return True


def is_file_readable(path: Path) -> bool:
    """Verify file exists, is non-empty, and can be opened for reading without OS lock error."""
    try:
        if not path.is_file():
            return False
        if path.stat().st_size <= 0:
            return False
        with open(path, "rb") as handle:
            handle.read(1)
        return True
    except OSError:
        return False


def probe_video_metadata(path: Path) -> Tuple[Optional[float], Optional[int], Optional[int]]:
    """Extract (duration_sec, width, height) using ffprobe if available on PATH."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None, None, None

    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=15,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None, None, None

        data = json.loads(proc.stdout)
        width: Optional[int] = None
        height: Optional[int] = None
        duration: Optional[float] = None

        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video":
                if stream.get("width") is not None:
                    width = int(stream["width"])
                if stream.get("height") is not None:
                    height = int(stream["height"])
                if stream.get("duration") is not None:
                    try:
                        duration = round(float(stream["duration"]), 2)
                    except (TypeError, ValueError):
                        pass
                break

        if duration is None:
            fmt_dur = (data.get("format") or {}).get("duration")
            if fmt_dur is not None:
                try:
                    duration = round(float(fmt_dur), 2)
                except (TypeError, ValueError):
                    pass

        return duration, width, height
    except Exception:
        return None, None, None


def find_sidecar_caption(video_path: Path) -> Optional[str]:
    """Read UTF-8 caption from a matching .txt file beside the video, if present."""
    txt_path = video_path.with_suffix(".txt")
    if not txt_path.is_file():
        return None
    try:
        text = txt_path.read_text(encoding="utf-8").strip()
        return text or None
    except Exception:
        return None


def find_matching_cover(
    video_path: Path,
    thumb_dir: Optional[Path] = None,
) -> Tuple[Optional[Path], str]:
    """Find matching cover image in thumb_dir or beside the video.

    Returns (absolute_cover_path, cover_value_for_job).
    """
    if thumb_dir is not None and thumb_dir.is_dir():
        resolved_thumb = thumb_dir.resolve()
        for ext in IMAGE_EXTENSIONS:
            candidate = (resolved_thumb / (video_path.stem + ext)).resolve()
            if candidate.is_file() and resolved_thumb in candidate.parents:
                return candidate, candidate.relative_to(resolved_thumb).as_posix()

    for ext in IMAGE_EXTENSIONS:
        beside = (video_path.parent / (video_path.stem + ext)).resolve()
        if beside.is_file():
            return beside, str(beside)

    return None, ""


def ingest_video_file(
    video_path: Path,
    watch_folder_id: Optional[int] = None,
    on_ingested: Optional[Callable[[dict], None]] = None,
) -> IngestResult:
    """Ingest a single stabilized video file into SQLite with 2-stage deduplication."""
    cfg = get_settings()
    try:
        resolved = video_path.resolve()
    except OSError as exc:
        return IngestResult(outcome="error", message=f"Path tidak dapat diakses: {exc}")

    if not is_file_readable(resolved):
        return IngestResult(outcome="skipped", message="File belum siap dibaca atau kosong")

    with _ingest_lock:
        try:
            stat = resolved.stat()
        except OSError as exc:
            return IngestResult(outcome="error", message=f"Gagal membaca stat file: {exc}")

        source_path_str = str(resolved)
        base_dir: Path = resolved.parent
        thumb_dir: Optional[Path] = cfg.thumb_dir.resolve() if cfg.thumb_dir else None

        # Stage 1 (Fast Skip): O(1) lookup by (source_path, size, mtime)
        with session_scope() as session:
            folder: Optional[WatchFolder] = None
            if watch_folder_id is not None:
                folder = session.get(WatchFolder, watch_folder_id)
                if folder is not None:
                    base_dir = Path(folder.folder_path).resolve()
                    if folder.thumb_path:
                        thumb_dir = Path(folder.thumb_path).resolve()

            if not is_candidate_video_file(resolved, thumb_dir=thumb_dir):
                return IngestResult(outcome="skipped", message="Bukan file video kandidat")

            existing = session.scalar(select(Video).where(Video.source_path == source_path_str))
            if existing is not None:
                if existing.status == "ignored":
                    return IngestResult(
                        outcome="ignored",
                        video_id=existing.id,
                        message="Video ditandai diabaikan",
                    )
                if (
                    existing.status == "ready"
                    and existing.file_size_bytes == stat.st_size
                    and abs(existing.file_mtime - stat.st_mtime) < 1e-6
                ):
                    return IngestResult(
                        outcome="skipped",
                        video_id=existing.id,
                        message="Video sudah terdaftar dan tidak berubah",
                    )

        # Stage 2 (Accurate): Streaming SHA-256 content hash outside DB write transaction
        try:
            content_hash = compute_sha256(resolved)
        except OSError as exc:
            return IngestResult(outcome="error", message=f"Gagal menghitung SHA-256: {exc}")

        sidecar_caption = find_sidecar_caption(resolved)
        cover_path, cover_value = find_matching_cover(resolved, thumb_dir=thumb_dir)
        duration_sec, width, height = probe_video_metadata(resolved)

        try:
            rel_path = (
                resolved.relative_to(base_dir).as_posix()
                if base_dir in resolved.parents
                else resolved.name
            )
        except ValueError:
            rel_path = resolved.name

        try:
            with session_scope() as session:
                # Re-check by source_path inside transaction
                existing_path = session.scalar(select(Video).where(Video.source_path == source_path_str))
                if existing_path is not None:
                    if existing_path.status == "ignored":
                        return IngestResult(outcome="ignored", video_id=existing_path.id)
                    # File reappeared or metadata changed on same path: update metadata without duplicate job
                    existing_path.file_size_bytes = stat.st_size
                    existing_path.file_mtime = stat.st_mtime
                    if existing_path.content_hash is None:
                        dup_other = session.scalar(
                            select(Video).where(
                                Video.content_hash == content_hash,
                                Video.id != existing_path.id,
                            )
                        )
                        if dup_other is None:
                            existing_path.content_hash = content_hash
                    existing_path.status = "ready"
                    if sidecar_caption and not existing_path.sidecar_caption:
                        existing_path.sidecar_caption = sidecar_caption
                    if cover_path and not existing_path.detected_cover_path:
                        existing_path.detected_cover_path = str(cover_path)
                    return IngestResult(
                        outcome="skipped",
                        video_id=existing_path.id,
                        message="Metadata video diperbarui tanpa duplikasi job",
                    )

                # Duplicate rule: a video is identified by its FILE NAME (case-insensitive).
                # A copy saved under a different name is a new video (even with identical
                # content), so its own thumbnail/caption — matched by that same name — is used.
                same_name = session.scalars(
                    select(Video).where(
                        func.lower(Video.filename) == resolved.name.lower(),
                        Video.source_path != source_path_str,
                    )
                ).all()
                for other in same_name:
                    if other.status == "ignored":
                        return IngestResult(
                            outcome="ignored",
                            video_id=other.id,
                            message=f"Nama file sama dengan video yang diabaikan ({other.filename})",
                        )
                live_same_name = next(
                    (o for o in same_name if Path(o.source_path).is_file()), None
                )
                if live_same_name is not None:
                    logger.info(
                        f"Duplikat video dilewati: {resolved.name} "
                        f"(nama file sama dengan {live_same_name.source_path})"
                    )
                    return IngestResult(
                        outcome="duplicate",
                        video_id=live_same_name.id,
                        message=f"Nama file sama dengan {live_same_name.source_path}",
                    )
                if same_name:
                    # Old file is gone: the video was moved/re-saved. Re-point the record
                    # instead of creating a second job.
                    moved = same_name[0]
                    moved.source_path = source_path_str
                    moved.relative_path = rel_path
                    moved.watch_folder_id = watch_folder_id
                    moved.file_size_bytes = stat.st_size
                    moved.file_mtime = stat.st_mtime
                    moved.status = "ready"
                    if sidecar_caption:
                        moved.sidecar_caption = sidecar_caption
                    if cover_path:
                        moved.detected_cover_path = str(cover_path)
                    logger.info(f"Video dipindah, data diperbarui: {resolved.name}")
                    return IngestResult(
                        outcome="skipped",
                        video_id=moved.id,
                        message="Video dipindah; data lama diperbarui tanpa job baru",
                    )

                # content_hash is UNIQUE in the schema: identical content under another
                # name is allowed, so only store the hash when no other video has it.
                hash_taken = session.scalar(
                    select(Video.id).where(Video.content_hash == content_hash)
                )
                if hash_taken is not None:
                    logger.info(
                        f"Isi {resolved.name} identik dengan video lain, tetap dimasukkan (nama berbeda)"
                    )
                stored_hash = None if hash_taken is not None else content_hash

                video = Video(
                    watch_folder_id=watch_folder_id,
                    source_path=source_path_str,
                    filename=resolved.name,
                    relative_path=rel_path,
                    file_size_bytes=stat.st_size,
                    file_mtime=stat.st_mtime,
                    content_hash=stored_hash,
                    duration_sec=duration_sec,
                    width=width,
                    height=height,
                    detected_cover_path=str(cover_path) if cover_path else None,
                    sidecar_caption=sidecar_caption,
                    status="ready",
                )
                session.add(video)
                session.flush()

                scheduled_at = None
                job_status = "queued"
                if watch_folder_id is not None:
                    folder_in_tx = session.get(WatchFolder, watch_folder_id)
                    if folder_in_tx is not None and folder_in_tx.schedule_mode == "auto_slot":
                        slots = resolve_slots_for_folder(session, folder=folder_in_tx)
                        scheduled_at = find_next_available_slot(session, slots=slots)
                        job_status = "scheduled"

                job = PublishJob(
                    id=uuid.uuid4().hex[:8],
                    video_id=video.id,
                    file_ref=rel_path,
                    caption=sidecar_caption or "",
                    cover_value=cover_value,
                    scheduled_at=scheduled_at,
                    status=job_status,
                    max_retries=get_default_max_retries(session),
                    notes="",
                )
                session.add(job)
                session.flush()

                vid_id = video.id
                job_id = job.id
                payload = {
                    "video_id": vid_id,
                    "job_id": job_id,
                    "filename": video.filename,
                    "watch_folder_id": watch_folder_id,
                    "status": job_status,
                    "scheduled_at": scheduled_at.isoformat(timespec="seconds") if scheduled_at else None,
                }
        except IntegrityError:
            logger.info(f"Duplikat terdeteksi oleh constraint DB untuk {resolved.name}")
            return IngestResult(outcome="duplicate", message="Duplikat terdeteksi oleh constraint DB")

        if payload["status"] == "scheduled":
            logger.info(
                f"Video baru terdeteksi & auto-scheduled ({payload['scheduled_at']}): "
                f"{resolved.name} (job {job_id})"
            )
        else:
            logger.info(f"Video baru terdeteksi & masuk Inbox: {resolved.name} (job {job_id})")

        event_bus.publish("video_detected", payload)
        if on_ingested is not None:
            try:
                on_ingested(payload)
            except Exception:
                pass
        return IngestResult(
            outcome="ingested",
            video_id=vid_id,
            job_id=job_id,
            message=(
                f"Video baru otomatis dijadwalkan ke {payload['scheduled_at']}"
                if payload["status"] == "scheduled"
                else "Video baru berhasil masuk antrean Inbox"
            ),
        )


def scan_watch_folder(
    watch_folder_id: int,
    on_ingested: Optional[Callable[[dict], None]] = None,
) -> ScanSummary:
    """Reconciliation scan of one WatchFolder: ingest new files and mark missing files."""
    with session_scope() as session:
        folder = session.get(WatchFolder, watch_folder_id)
        if folder is None:
            raise ValueError(f"WatchFolder {watch_folder_id} tidak ditemukan")
        folder_path = Path(folder.folder_path).resolve()
        thumb_dir = Path(folder.thumb_path).resolve() if folder.thumb_path else None
        recursive = folder.recursive

    summary = ScanSummary(
        folder_id=watch_folder_id,
        folder_path=str(folder_path),
        directory_exists=folder_path.is_dir(),
    )

    if not folder_path.is_dir():
        return summary

    iterator = folder_path.rglob("*") if recursive else folder_path.glob("*")
    candidates = [
        p for p in iterator if p.is_file() and is_candidate_video_file(p, thumb_dir=thumb_dir)
    ]
    candidates.sort(key=lambda p: p.stat().st_mtime)

    for candidate in candidates:
        summary.scanned += 1
        res = ingest_video_file(candidate, watch_folder_id=watch_folder_id, on_ingested=on_ingested)
        if res.outcome == "ingested":
            summary.ingested += 1
        elif res.outcome == "duplicate":
            summary.duplicates += 1
        elif res.outcome == "ignored":
            summary.ignored += 1
        elif res.outcome == "skipped":
            summary.skipped += 1
        else:
            summary.errors += 1
        # Pick up a caption .txt that was added/edited after the video was ingested.
        if res.outcome == "skipped":
            sidecar = candidate.with_suffix(".txt")
            if sidecar.is_file():
                sync_sidecar_caption(sidecar)
            # Pick up a thumbnail added/renamed after the video was ingested.
            sync_cover_for_video_path(candidate)

    # Reconcile missing files for this folder
    with session_scope() as session:
        known_videos = session.scalars(
            select(Video).where(
                Video.watch_folder_id == watch_folder_id,
                Video.status == "ready",
            )
        ).all()
        for vid in known_videos:
            if not Path(vid.source_path).is_file():
                vid.status = "missing"
                summary.missing_marked += 1

        folder = session.get(WatchFolder, watch_folder_id)
        if folder is not None:
            folder.last_scan_at = datetime.now()

    return summary


ACTIVE_JOB_STATUSES = frozenset({"queued", "scheduled", "uploading", "processing", "retry_wait"})


@dataclass
class RestoreResult:
    video_id: int
    filename: str
    job_id: Optional[str]
    created_job: bool
    video_exists: bool


def restore_ignored_video(video_id: int) -> RestoreResult:
    """Undo "ignore": mark the video ready again and put it back in the Inbox.

    A new queued job is created (sidecar caption and cover re-detected) unless the
    video still has an active job, so restoring never produces duplicate schedules.
    Raises LookupError if the video does not exist, ValueError if it is not ignored.
    """
    cfg = get_settings()
    with _ingest_lock, session_scope() as session:
        video = session.get(Video, video_id)
        if video is None:
            raise LookupError("Video tidak ditemukan")
        if video.status != "ignored":
            raise ValueError(f"Video '{video.filename}' tidak sedang diabaikan")

        src = Path(video.source_path)
        exists = src.is_file()
        video.status = "ready" if exists else "missing"

        active_job = session.scalar(
            select(PublishJob).where(
                PublishJob.video_id == video.id,
                PublishJob.status.in_(ACTIVE_JOB_STATUSES),
            )
        )

        job_id: Optional[str] = active_job.id if active_job else None
        created = False
        if active_job is None:
            caption = video.sidecar_caption or ""
            cover_value = ""
            if exists:
                thumb_dir: Optional[Path] = cfg.thumb_dir.resolve() if cfg.thumb_dir else None
                folder = session.get(WatchFolder, video.watch_folder_id) if video.watch_folder_id else None
                if folder is not None and folder.thumb_path:
                    thumb_dir = Path(folder.thumb_path).resolve()
                caption = find_sidecar_caption(src) or caption
                cover_path, cover_value = find_matching_cover(src, thumb_dir=thumb_dir)
                video.sidecar_caption = caption or None
                video.detected_cover_path = str(cover_path) if cover_path else None

            job = PublishJob(
                id=uuid.uuid4().hex[:8],
                video_id=video.id,
                file_ref=video.relative_path or video.filename,
                caption=caption,
                cover_value=cover_value or "",
                scheduled_at=None,
                status="queued",
                max_retries=get_default_max_retries(session),
                notes="",
            )
            session.add(job)
            session.flush()
            job_id = job.id
            created = True

        result = RestoreResult(
            video_id=video.id,
            filename=video.filename,
            job_id=job_id,
            created_job=created,
            video_exists=exists,
        )

    logger.info(f"Video dikembalikan dari daftar abaikan: {result.filename} (job {result.job_id})")
    event_bus.publish(
        "video_detected",
        {
            "video_id": result.video_id,
            "job_id": result.job_id,
            "filename": result.filename,
            "status": "queued",
            "restored": True,
        },
    )
    return result


CAPTION_SYNC_JOB_STATUSES = frozenset({"queued", "scheduled", "retry_wait", "failed"})


def sync_sidecar_caption(txt_path: Path) -> int:
    """Apply a sidecar ``<video>.txt`` written/edited AFTER its video was ingested.

    The caption of every not-yet-published job of the matching video is replaced,
    unless the user already edited that caption by hand (i.e. it differs from both
    empty and the previously detected sidecar text). Returns the number of jobs updated.
    """
    try:
        resolved_txt = txt_path.resolve()
    except OSError:
        return 0
    if resolved_txt.suffix.lower() != ".txt":
        return 0

    stem = resolved_txt.stem.lower()
    parent = resolved_txt.parent
    new_caption = find_sidecar_caption(resolved_txt.with_suffix(".mp4")) or ""

    updated_jobs: list[str] = []
    with _ingest_lock, session_scope() as session:
        candidates = session.scalars(
            select(Video).where(func.lower(Video.filename).like(f"{stem}.%"))
        ).all()
        for video in candidates:
            vpath = Path(video.source_path)
            if vpath.parent != parent or vpath.stem.lower() != stem:
                continue
            old_caption = (video.sidecar_caption or "").strip()
            if new_caption.strip() == old_caption:
                continue
            video.sidecar_caption = new_caption or None
            for job in video.publish_jobs:
                if job.status not in CAPTION_SYNC_JOB_STATUSES:
                    continue
                current = (job.caption or "").strip()
                if current and current != old_caption:
                    continue  # edited manually in the dashboard: keep the user's text
                job.caption = new_caption
                updated_jobs.append(job.id)

    for job_id in updated_jobs:
        event_bus.publish("job_updated", {"job_id": job_id, "action": "caption_synced"})
    if updated_jobs:
        logger.info(f"Caption diperbarui dari {resolved_txt.name} ({len(updated_jobs)} jadwal)")
    return len(updated_jobs)


def _folder_thumb_dir(session, video: Video) -> Optional[Path]:
    cfg = get_settings()
    thumb_dir: Optional[Path] = cfg.thumb_dir.resolve() if cfg.thumb_dir else None
    if video.watch_folder_id:
        folder = session.get(WatchFolder, video.watch_folder_id)
        if folder is not None and folder.thumb_path:
            thumb_dir = Path(folder.thumb_path).resolve()
    return thumb_dir


def _apply_cover_to_video(session, video: Video) -> list[str]:
    """Re-detect the cover of one video and push it to jobs that still use the
    auto-detected cover (or none). Returns ids of jobs whose cover changed."""
    vpath = Path(video.source_path)
    if not vpath.is_file():
        return []
    thumb_dir = _folder_thumb_dir(session, video)
    new_path, new_value = find_matching_cover(vpath, thumb_dir=thumb_dir)
    old_path = Path(video.detected_cover_path) if video.detected_cover_path else None
    if (str(new_path) if new_path else None) == (str(old_path) if old_path else None):
        return []

    # Values a job could hold if its cover was set automatically from the old file.
    auto_values = {""}
    if old_path is not None:
        auto_values.update({str(old_path), old_path.name})
        if thumb_dir is not None:
            try:
                auto_values.add(old_path.resolve().relative_to(thumb_dir).as_posix())
            except ValueError:
                pass

    video.detected_cover_path = str(new_path) if new_path else None
    changed: list[str] = []
    for job in video.publish_jobs:
        if job.status not in CAPTION_SYNC_JOB_STATUSES:
            continue
        if (job.cover_value or "").strip() not in auto_values:
            continue  # cover chosen manually in the dashboard: keep it
        job.cover_value = new_value or ""
        changed.append(job.id)
    return changed


def sync_sidecar_cover(image_path: Path) -> int:
    """Attach a thumbnail ``<video>.png/.jpg/...`` that appeared AFTER its video was ingested.

    Matches by file name: the image must sit beside the video or in the folder's
    thumbnail directory. Returns the number of jobs whose cover was updated.
    """
    try:
        resolved = image_path.resolve()
    except OSError:
        return 0
    if resolved.suffix.lower() not in IMAGE_EXTENSIONS:
        return 0

    stem = resolved.stem.lower()
    changed: list[str] = []
    with _ingest_lock, session_scope() as session:
        candidates = session.scalars(
            select(Video).where(func.lower(Video.filename).like(f"{stem}.%"))
        ).all()
        for video in candidates:
            vpath = Path(video.source_path)
            if vpath.stem.lower() != stem:
                continue
            thumb_dir = _folder_thumb_dir(session, video)
            if resolved.parent != vpath.parent and resolved.parent != thumb_dir:
                continue
            changed.extend(_apply_cover_to_video(session, video))

    for job_id in changed:
        event_bus.publish("job_updated", {"job_id": job_id, "action": "cover_synced"})
    if changed:
        logger.info(f"Thumbnail dipasang dari {resolved.name} ({len(changed)} jadwal)")
    return len(changed)


def sync_cover_for_video_path(video_path: Path) -> int:
    """Re-check the thumbnail of an already-ingested video (used by reconciliation scans)."""
    try:
        source = str(video_path.resolve())
    except OSError:
        return 0
    with _ingest_lock, session_scope() as session:
        video = session.scalar(select(Video).where(Video.source_path == source))
        if video is None or video.status == "ignored":
            return 0
        changed = _apply_cover_to_video(session, video)
    for job_id in changed:
        event_bus.publish("job_updated", {"job_id": job_id, "action": "cover_synced"})
    if changed:
        logger.info(f"Thumbnail diperbarui untuk {video_path.name} ({len(changed)} jadwal)")
    return len(changed)
