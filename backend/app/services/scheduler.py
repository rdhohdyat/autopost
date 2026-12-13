"""Background scheduler & SQLite-backed posting runner with live status tracking."""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional
from urllib.parse import quote

from sqlalchemy import or_, select
from sqlalchemy.orm import joinedload

from app.config import AppSettings, get_settings, setup_logging
from app.db.database import session_scope
from app.db.models import PublishAttempt, PublishJob
from app.schemas import SchedulerStatusResponse
from app.services.instagram import get_target_account, get_valid_token, posting_reel
from app.services.schedule import ambil_caption, ambil_cover, compute_stats_db
from app.services.tunnel import Terowongan

logger = setup_logging()


class AutopostScheduler:
    """Manages periodic due-schedule checks and on-demand manual posting using SQLite."""

    def __init__(self) -> None:
        self._state_lock = threading.RLock()
        self._run_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._loop_thread: Optional[threading.Thread] = None

        self._loop_running = False
        self._is_posting = False
        self._current_file: Optional[str] = None
        self._current_stage: Optional[str] = None
        self._last_run_at: Optional[str] = None
        self._next_run_at: Optional[str] = None
        self._last_error: Optional[str] = None

    def _acquire_file_lock(self, cfg: AppSettings) -> bool:
        if cfg.lock_file.exists() and time.time() - cfg.lock_file.stat().st_mtime < 3600:
            logger.info("Proses lain masih berjalan (.autopost.lock aktif), dilewati.")
            return False
        cfg.lock_file.write_text(str(os.getpid()), encoding="utf-8")
        return True

    def _release_file_lock(self, cfg: AppSettings) -> None:
        cfg.lock_file.unlink(missing_ok=True)

    def _set_stage(self, file_name: Optional[str], stage: Optional[str], job_id: Optional[str] = None) -> None:
        with self._state_lock:
            self._current_file = file_name
            self._current_stage = stage
        if job_id is not None:
            with session_scope() as session:
                job = session.get(PublishJob, job_id)
                if job is not None:
                    job.current_stage = stage

    def get_status(self) -> SchedulerStatusResponse:
        cfg = get_settings()
        with session_scope() as session:
            stats = compute_stats_db(session)
        with self._state_lock:
            return SchedulerStatusResponse(
                loop_running=self._loop_running,
                is_posting=self._is_posting,
                current_file=self._current_file,
                current_stage=self._current_stage,
                interval_menit=cfg.interval_menit,
                last_run_at=self._last_run_at,
                next_run_at=self._next_run_at,
                last_error=self._last_error,
                stats=stats,
            )

    def start_loop(self) -> bool:
        with self._state_lock:
            if self._loop_running and self._loop_thread and self._loop_thread.is_alive():
                return False
            self._stop_event.clear()
            self._loop_running = True
            self._loop_thread = threading.Thread(
                target=self._loop_worker,
                name="ig-autopost-scheduler",
                daemon=True,
            )
            self._loop_thread.start()
            logger.info("Scheduler otomatis dijalankan.")
            return True

    def stop_loop(self) -> bool:
        with self._state_lock:
            if not self._loop_running:
                return False
            self._stop_event.set()
            self._loop_running = False
            self._next_run_at = None
            logger.info("Scheduler otomatis dihentikan.")
            return True

    def _loop_worker(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.execute_due_sync()
            except Exception as exc:
                logger.error(f"ERROR scheduler loop: {exc}")
                with self._state_lock:
                    self._last_error = str(exc)

            cfg = get_settings()
            wait_seconds = max(1, cfg.interval_menit) * 60
            next_dt = datetime.now() + timedelta(seconds=wait_seconds)
            with self._state_lock:
                if self._loop_running:
                    self._next_run_at = next_dt.strftime("%Y-%m-%d %H:%M:%S")
                else:
                    self._next_run_at = None

            if self._stop_event.wait(timeout=wait_seconds):
                break

        with self._state_lock:
            self._loop_running = False
            self._next_run_at = None

    def trigger_run_due_async(self) -> bool:
        """Kick off a due-check in a background thread immediately."""
        with self._state_lock:
            if self._is_posting:
                return False

        t = threading.Thread(target=self.execute_due_sync, name="ig-autopost-manual", daemon=True)
        t.start()
        return True

    def trigger_post_single_async(self, item_id: str) -> bool:
        """Immediately post one specific schedule row in a background thread."""
        with self._state_lock:
            if self._is_posting:
                return False

        t = threading.Thread(
            target=self.execute_single_sync,
            args=(item_id,),
            name=f"ig-autopost-single-{item_id}",
            daemon=True,
        )
        t.start()
        return True

    def execute_due_sync(self) -> None:
        """Check all scheduled/retry_wait jobs due <= now and post them."""
        if not self._run_lock.acquire(blocking=False):
            logger.info("Proses posting lain sedang berjalan, dilewati.")
            return

        cfg = get_settings()
        acquired_file_lock = False
        try:
            if not self._acquire_file_lock(cfg):
                return
            acquired_file_lock = True

            with self._state_lock:
                self._is_posting = True
                self._last_error = None
                self._current_file = None
                self._current_stage = "Memeriksa jadwal jatuh tempo..."

            now = datetime.now()
            with session_scope() as session:
                stmt = (
                    select(PublishJob.id)
                    .where(
                        or_(
                            (PublishJob.status == "scheduled")
                            & (PublishJob.scheduled_at.is_not(None))
                            & (PublishJob.scheduled_at <= now),
                            (PublishJob.status == "retry_wait")
                            & (PublishJob.next_retry_at.is_not(None))
                            & (PublishJob.next_retry_at <= now),
                        )
                    )
                    .order_by(PublishJob.scheduled_at.asc().nullslast(), PublishJob.created_at.asc())
                )
                due_ids = list(session.scalars(stmt).all())

            if not due_ids:
                logger.info("Tidak ada jadwal yang jatuh tempo.")
                return

            self._post_batch(cfg, due_ids)
        except Exception as exc:
            logger.error(f"ERROR: {exc}")
            with self._state_lock:
                self._last_error = str(exc)
        finally:
            if acquired_file_lock:
                self._release_file_lock(cfg)
            with self._state_lock:
                self._is_posting = False
                self._current_file = None
                self._current_stage = None
                self._last_run_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._run_lock.release()

    def execute_single_sync(self, item_id: str) -> None:
        """Post one specific schedule item immediately regardless of its scheduled time."""
        if not self._run_lock.acquire(blocking=False):
            logger.info("Proses posting lain sedang berjalan, dilewati.")
            return

        cfg = get_settings()
        acquired_file_lock = False
        try:
            if not self._acquire_file_lock(cfg):
                return
            acquired_file_lock = True

            with self._state_lock:
                self._is_posting = True
                self._last_error = None
                self._current_stage = "Menyiapkan posting manual..."

            with session_scope() as session:
                if session.get(PublishJob, item_id) is None:
                    raise RuntimeError(f"Jadwal {item_id} tidak ditemukan")

            self._post_batch(cfg, [item_id])
        except Exception as exc:
            logger.error(f"ERROR post-now ({item_id}): {exc}")
            with self._state_lock:
                self._last_error = str(exc)
        finally:
            if acquired_file_lock:
                self._release_file_lock(cfg)
            with self._state_lock:
                self._is_posting = False
                self._current_file = None
                self._current_stage = None
                self._last_run_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._run_lock.release()

    def _post_batch(self, cfg: AppSettings, job_ids: List[str]) -> None:
        logger.info(f"{len(job_ids)} video siap diposting.")
        self._set_stage(None, "Memverifikasi token & akun Instagram...")
        token = get_valid_token(cfg)
        akun = get_target_account(token, cfg.ig_username, cfg.api_version)
        ig_id = akun["id"]
        logger.info(f"Akun tujuan: @{akun.get('username')}")

        self._set_stage(None, "Membuka Cloudflare Quick Tunnel...")
        video_dir = cfg.video_dir.resolve()
        thumb_dir = cfg.thumb_dir.resolve()

        with Terowongan(video_dir, thumb_dir, cfg.tunnel_port, cfg.cloudflared_path) as tunnel:
            for job_id in job_ids:
                with session_scope() as session:
                    job = session.scalar(
                        select(PublishJob)
                        .options(joinedload(PublishJob.video))
                        .where(PublishJob.id == job_id)
                    )
                    if job is None:
                        continue
                    file_name = job.file_ref or (job.video.relative_path if job.video else "")
                    caption_raw = job.caption or ""
                    cover_val = job.cover_value or ""
                    label_ai = cfg.label_ai if job.label_ai is None else job.label_ai
                    video_source = Path(job.video.source_path) if (job.video and job.video.source_path) else None

                    job.attempt_count += 1
                    attempt_no = job.attempt_count
                    job.status = "uploading"
                    job.current_stage = "Menyiapkan video & tunnel..."
                    attempt = PublishAttempt(
                        job_id=job.id,
                        attempt_no=attempt_no,
                        started_at=datetime.now(),
                        status="running",
                        stage_reached="Menyiapkan video & tunnel...",
                    )
                    session.add(attempt)
                    session.flush()
                    attempt_id = attempt.id

                logger.info(f"Memposting {file_name} (job {job_id}, attempt #{attempt_no})")
                self._set_stage(file_name, "Menyiapkan video & tunnel...", job_id)
                try:
                    path = video_source if (video_source and video_source.is_file()) else (video_dir / file_name).resolve()
                    if not path.is_file() or video_dir not in path.parents:
                        raise RuntimeError(f"file tidak ditemukan di {video_dir}")

                    rel = path.relative_to(video_dir).as_posix()
                    url = f"{tunnel.url}/v/{quote(rel)}"
                    self._set_stage(file_name, "Menunggu URL video siap diakses...", job_id)
                    tunnel.tunggu_siap(url)

                    gambar, offset = ambil_cover(cover_val, path, cfg)
                    cover_url = None
                    if gambar:
                        cover_url = f"{tunnel.url}/t/{quote(gambar.relative_to(thumb_dir).as_posix())}"
                        self._set_stage(file_name, f"Menyiapkan cover {gambar.name}...", job_id)
                        tunnel.tunggu_siap(cover_url)
                        logger.info(f"  cover: {gambar.name}")
                    elif offset is not None:
                        logger.info(f"  cover: frame detik {offset / 1000:g}")

                    media_id = posting_reel(
                        token=token,
                        ig_id=ig_id,
                        video_url=url,
                        caption=ambil_caption(caption_raw, path),
                        api_version=cfg.api_version,
                        cover_url=cover_url,
                        thumb_offset_ms=offset,
                        label_ai=label_ai,
                        on_status=lambda msg, fn=file_name, jid=job_id: self._set_stage(fn, msg, jid),
                    )
                    finished = datetime.now()
                    note = f"{finished:%Y-%m-%d %H:%M} media_id {media_id}"
                    with session_scope() as session:
                        job = session.get(PublishJob, job_id)
                        if job is not None:
                            job.status = "posted"
                            job.current_stage = None
                            job.published_at = finished
                            job.external_media_id = media_id
                            job.last_error_code = None
                            job.last_error_message = None
                            job.notes = note
                        att = session.get(PublishAttempt, attempt_id)
                        if att is not None:
                            att.finished_at = finished
                            att.status = "posted"
                            att.stage_reached = "Published"
                            att.external_media_id = media_id
                    logger.info(f"  BERHASIL: media_id {media_id}")
                except Exception as exc:
                    err_text = str(exc)[:500]
                    finished = datetime.now()
                    with session_scope() as session:
                        job = session.get(PublishJob, job_id)
                        if job is not None:
                            job.status = "failed"
                            job.current_stage = None
                            job.last_error_message = err_text
                            job.notes = err_text[:300]
                        att = session.get(PublishAttempt, attempt_id)
                        if att is not None:
                            att.finished_at = finished
                            att.status = "failed"
                            att.error_message = err_text
                    logger.error(f"  GAGAL: {exc}")


scheduler = AutopostScheduler()
