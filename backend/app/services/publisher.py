"""DB-backed serial publisher worker with state machine, exponential backoff retry, and crash recovery."""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload

from app.config import AppSettings, get_settings, setup_logging
from app.db.database import session_scope
from app.db.models import AppSetting, PublishAttempt, PublishJob, WatchFolder
from app.schemas import SchedulerStatusResponse
from app.services.event_bus import event_bus
from app.services.instagram import (
    InstagramApiError,
    get_container_status,
    get_target_account,
    get_valid_token,
    posting_reel,
)
from app.services.schedule import ambil_caption, ambil_cover, compute_stats_db
from app.services.tunnel import Terowongan

logger = setup_logging()

# Exponential retry delays (minutes): attempt 1 -> +2m, attempt 2 -> +10m, attempt 3 -> +30m
RETRY_BACKOFF_MINUTES: Tuple[int, ...] = (2, 10, 30)

TRANSIENT_IG_CODES = frozenset({1, 2, 4, 17, 32, 341, 613})
PERMANENT_IG_CODES = frozenset({10, 100, 190, 200, 36000, 36001, 36002, 36003})


def classify_error(exc: Exception) -> Tuple[str, str]:
    """Classify an error as ('transient' | 'permanent', error_code)."""
    if isinstance(exc, (requests.RequestException, TimeoutError, ConnectionError)):
        return "transient", "NETWORK_ERROR"

    if isinstance(exc, FileNotFoundError):
        return "permanent", "FILE_NOT_FOUND"

    if isinstance(exc, InstagramApiError):
        code_label = f"IG_{exc.code}" if exc.code is not None else f"HTTP_{exc.http_status}"
        if exc.code in TRANSIENT_IG_CODES or exc.http_status >= 500 or exc.http_status == 429:
            return "transient", code_label
        if exc.code in PERMANENT_IG_CODES or exc.http_status in (400, 401, 403):
            return "permanent", code_label
        return "transient", code_label

    msg = str(exc).lower()

    # Permanent configuration / missing file / media validation errors
    permanent_markers = (
        "ig_access_token",
        "file tidak ditemukan",
        "gambar cover",
        "cloudflared tidak ditemukan",
        "token tidak punya akun",
        "tidak ada di token",
        "oauth",
        "access token",
        "expired",
        "unsupported",
        "aspect ratio",
        "duration",
        "invalid media",
        "format",
    )
    if any(marker in msg for marker in permanent_markers):
        if "file tidak ditemukan" in msg or "gambar cover" in msg:
            return "permanent", "FILE_NOT_FOUND"
        if "token" in msg or "oauth" in msg or "akun" in msg:
            return "permanent", "AUTH_ERROR"
        if "cloudflared tidak ditemukan" in msg:
            return "permanent", "CONFIG_ERROR"
        return "permanent", "MEDIA_ERROR"

    # Transient tunnel / timeout / network errors
    transient_markers = (
        "gagal membuat tunnel",
        "tunnel tidak bisa diakses",
        "timeout",
        "timed out",
        "connection",
        "temporarily unavailable",
        "rate limit",
        "please reduce the amount",
        "502",
        "503",
        "504",
    )
    if any(marker in msg for marker in transient_markers):
        return "transient", "TUNNEL_OR_NETWORK_ERROR"

    # Default conservative choice: treat unknown Instagram processing errors as permanent
    return "permanent", "PUBLISH_ERROR"


def compute_backoff_minutes(attempt_count: int) -> int:
    idx = max(0, min(attempt_count - 1, len(RETRY_BACKOFF_MINUTES) - 1))
    return RETRY_BACKOFF_MINUTES[idx]


def recover_stale_jobs(cfg: Optional[AppSettings] = None) -> List[Dict[str, Any]]:
    """Detect jobs stuck in uploading/processing after a crash or restart and recover safely."""
    settings = cfg or get_settings()
    recovered: List[Dict[str, Any]] = []
    now = datetime.now()

    with session_scope() as session:
        stale_jobs = session.scalars(
            select(PublishJob).where(PublishJob.status.in_(("uploading", "processing")))
        ).all()

        if not stale_jobs:
            return recovered

        token: Optional[str] = None
        try:
            token = get_valid_token(settings)
        except Exception:
            token = None

        for job in stale_jobs:
            prev_status = job.status
            # Close any dangling running attempts for this job
            dangling_attempts = session.scalars(
                select(PublishAttempt).where(
                    PublishAttempt.job_id == job.id,
                    PublishAttempt.status == "running",
                )
            ).all()

            new_status = "failed"
            note = "Terhenti akibat server/PC restart — silakan coba ulang"
            error_code: Optional[str] = "CRASH_RECOVERY"

            if job.external_container_id and token:
                try:
                    st = get_container_status(
                        token,
                        job.external_container_id,
                        api_version=settings.api_version,
                    )
                    kode = str(st.get("status_code") or "").upper()
                    if kode == "PUBLISHED":
                        new_status = "posted"
                        error_code = None
                        job.published_at = job.published_at or now
                        note = (
                            f"{now:%Y-%m-%d %H:%M} terpublikasi sebelum restart "
                            f"(container {job.external_container_id})"
                        )
                    elif kode == "FINISHED":
                        new_status = "failed"
                        error_code = "CONTAINER_FINISHED_ON_CRASH"
                        note = (
                            f"Container Meta ({job.external_container_id}) selesai sebelum restart; "
                            "cek Instagram sebelum mencoba ulang agar tidak duplikat"
                        )
                    elif kode in ("ERROR", "EXPIRED"):
                        new_status = "failed"
                        error_code = f"CONTAINER_{kode}"
                        note = (
                            f"Proses terhenti saat restart (status container: {kode}) — "
                            "silakan coba ulang"
                        )
                    else:
                        new_status = "failed"
                        error_code = "CRASH_RECOVERY"
                        note = (
                            f"Terhenti saat server restart (container {job.external_container_id} "
                            f"status: {kode or 'UNKNOWN'}) — silakan coba ulang"
                        )
                except Exception as exc:
                    logger.warning(
                        f"Crash recovery gagal mengecek container {job.external_container_id}: {exc}"
                    )

            job.status = new_status
            job.current_stage = None
            job.next_retry_at = None
            job.last_error_code = error_code
            job.last_error_message = None if new_status == "posted" else note
            job.notes = note

            for att in dangling_attempts:
                att.finished_at = now
                att.status = new_status
                att.stage_reached = f"Crash recovery (from {prev_status})"
                if new_status == "failed":
                    att.error_category = "transient"
                    att.error_message = note

            info = {
                "job_id": job.id,
                "previous_status": prev_status,
                "recovered_status": new_status,
                "note": note,
            }
            recovered.append(info)
            logger.warning(
                f"Crash recovery job {job.id}: {prev_status} -> {new_status} ({note})"
            )

    for info in recovered:
        event_bus.publish(
            "job_updated",
            {
                "job_id": info["job_id"],
                "status": info["recovered_status"],
                "action": "crash_recovery",
                "note": info["note"],
            },
        )

    return recovered


class AutopostPublisher:
    """DB-backed serial publisher worker with live SSE progress and exponential backoff retry."""

    def __init__(self, poll_seconds: Optional[float] = None) -> None:
        self._state_lock = threading.RLock()
        self._run_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._loop_thread: Optional[threading.Thread] = None
        self._poll_seconds_override = poll_seconds

        self._loop_running = False
        self._is_posting = False
        self._current_job_id: Optional[str] = None
        self._current_file: Optional[str] = None
        self._current_stage: Optional[str] = None
        self._last_run_at: Optional[str] = None
        self._next_run_at: Optional[str] = None
        self._last_error: Optional[str] = None

    def _get_poll_seconds(self) -> float:
        if self._poll_seconds_override is not None:
            return max(0.1, self._poll_seconds_override)
        try:
            with session_scope() as session:
                setting = session.get(AppSetting, "scheduler_poll_seconds")
                if setting and setting.value:
                    return max(5.0, float(setting.value))
        except Exception:
            pass
        return 20.0

    def _acquire_file_lock(self, cfg: AppSettings) -> bool:
        if cfg.lock_file.exists() and time.time() - cfg.lock_file.stat().st_mtime < 3600:
            logger.info("Proses lain masih berjalan (.autopost.lock aktif), dilewati.")
            return False
        cfg.lock_file.write_text(str(os.getpid()), encoding="utf-8")
        return True

    def _release_file_lock(self, cfg: AppSettings) -> None:
        cfg.lock_file.unlink(missing_ok=True)

    def _broadcast_scheduler_state(self) -> None:
        with self._state_lock:
            payload = {
                "loop_running": self._loop_running,
                "is_posting": self._is_posting,
                "current_job_id": self._current_job_id,
                "current_file": self._current_file,
                "current_stage": self._current_stage,
                "last_run_at": self._last_run_at,
                "next_run_at": self._next_run_at,
                "last_error": self._last_error,
            }
        event_bus.publish("scheduler_state_changed", payload)

    def _set_stage(
        self,
        file_name: Optional[str],
        stage: Optional[str],
        job_id: Optional[str] = None,
        attempt_id: Optional[int] = None,
    ) -> None:
        with self._state_lock:
            self._current_job_id = job_id
            self._current_file = file_name
            self._current_stage = stage

        if job_id is not None:
            with session_scope() as session:
                job = session.get(PublishJob, job_id)
                if job is not None:
                    job.current_stage = stage
                if attempt_id is not None and stage:
                    att = session.get(PublishAttempt, attempt_id)
                    if att is not None:
                        att.stage_reached = stage

            event_bus.publish(
                "job_stage_changed",
                {
                    "job_id": job_id,
                    "file": file_name,
                    "stage": stage,
                },
            )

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
        self._broadcast_scheduler_state()
        return True

    def stop_loop(self) -> bool:
        with self._state_lock:
            if not self._loop_running:
                return False
            self._stop_event.set()
            self._loop_running = False
            self._next_run_at = None
            logger.info("Scheduler otomatis dihentikan.")
        self._broadcast_scheduler_state()
        return True

    def _loop_worker(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.execute_due_sync()
            except Exception as exc:
                logger.error(f"ERROR scheduler loop: {exc}")
                with self._state_lock:
                    self._last_error = str(exc)

            wait_seconds = self._get_poll_seconds()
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
        self._broadcast_scheduler_state()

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
        """Check all scheduled/retry_wait jobs due <= now and publish serially (FIFO)."""
        if not self._run_lock.acquire(blocking=False):
            logger.info("Proses posting lain sedang berjalan, dilewati.")
            return

        cfg = get_settings()
        acquired_file_lock = False
        try:
            if not self._acquire_file_lock(cfg):
                return
            acquired_file_lock = True

            now = datetime.now()
            with session_scope() as session:
                due_at_expr = func.coalesce(PublishJob.next_retry_at, PublishJob.scheduled_at)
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
                    .order_by(due_at_expr.asc(), PublishJob.created_at.asc())
                )
                due_ids = list(session.scalars(stmt).all())

            if not due_ids:
                return

            with self._state_lock:
                self._is_posting = True
                self._last_error = None
                self._current_file = None
                self._current_stage = "Memeriksa jadwal jatuh tempo..."
            self._broadcast_scheduler_state()

            self._post_batch(cfg, due_ids)
        except Exception as exc:
            logger.error(f"ERROR: {exc}")
            with self._state_lock:
                self._last_error = str(exc)
        finally:
            if acquired_file_lock:
                self._release_file_lock(cfg)
            with self._state_lock:
                was_posting = self._is_posting
                self._is_posting = False
                self._current_job_id = None
                self._current_file = None
                self._current_stage = None
                self._last_run_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if was_posting:
                self._broadcast_scheduler_state()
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
                self._current_job_id = item_id
                self._current_stage = "Menyiapkan posting manual..."
            self._broadcast_scheduler_state()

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
                self._current_job_id = None
                self._current_file = None
                self._current_stage = None
                self._last_run_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._broadcast_scheduler_state()
            self._run_lock.release()

    def _collect_extra_tunnel_roots(self) -> Dict[str, Path]:
        roots: Dict[str, Path] = {}
        with session_scope() as session:
            folders = session.scalars(select(WatchFolder)).all()
            for f in folders:
                if f.folder_path and Path(f.folder_path).is_dir():
                    roots[f"wf{f.id}"] = Path(f.folder_path).resolve()
                if f.thumb_path and Path(f.thumb_path).is_dir():
                    roots[f"wt{f.id}"] = Path(f.thumb_path).resolve()
        return roots

    def _record_job_failure(
        self,
        job_id: str,
        attempt_id: int,
        exc: Exception,
        last_stage: str,
    ) -> None:
        category, error_code = classify_error(exc)
        err_text = str(exc)[:500]
        finished = datetime.now()

        with session_scope() as session:
            job = session.get(PublishJob, job_id)
            if job is None:
                return

            if category == "transient" and job.attempt_count < job.max_retries:
                backoff_min = compute_backoff_minutes(job.attempt_count)
                next_retry = finished + timedelta(minutes=backoff_min)
                job.status = "retry_wait"
                job.next_retry_at = next_retry
                job.current_stage = None
                job.last_error_code = error_code
                job.last_error_message = err_text
                job.notes = (
                    f"Retry #{job.attempt_count}/{job.max_retries} pada {next_retry:%H:%M} "
                    f"(+{backoff_min}m): {err_text[:200]}"
                )
                new_status = "retry_wait"
                next_retry_iso = next_retry.isoformat(timespec="seconds")
            else:
                job.status = "failed"
                job.next_retry_at = None
                job.current_stage = None
                job.last_error_code = error_code
                job.last_error_message = err_text
                job.notes = err_text[:300]
                new_status = "failed"
                next_retry_iso = None

            att = session.get(PublishAttempt, attempt_id)
            if att is not None:
                att.finished_at = finished
                att.status = "failed"
                att.stage_reached = last_stage
                att.error_category = category
                att.error_message = err_text

        event_bus.publish(
            "job_updated",
            {
                "job_id": job_id,
                "status": new_status,
                "error_category": category,
                "error_code": error_code,
                "next_retry_at": next_retry_iso,
            },
        )
        logger.error(
            f"  GAGAL [{category}/{error_code}] job {job_id} -> {new_status}: {exc}"
        )

    def _post_batch(self, cfg: AppSettings, job_ids: List[str]) -> None:
        logger.info(f"{len(job_ids)} video siap diposting.")
        video_dir = cfg.video_dir.resolve()
        thumb_dir = cfg.thumb_dir.resolve()

        # Verify auth & account before opening tunnel; if this fails, record failure against batch jobs
        self._set_stage(None, "Memverifikasi token & akun Instagram...")
        try:
            token = get_valid_token(cfg)
            akun = get_target_account(token, cfg.ig_username, cfg.api_version)
            ig_id = akun["id"]
            logger.info(f"Akun tujuan: @{akun.get('username')}")
        except Exception as exc:
            for job_id in job_ids:
                attempt_id = self._begin_job_attempt(job_id, "Verifikasi token & akun Instagram")
                if attempt_id is not None:
                    self._record_job_failure(
                        job_id,
                        attempt_id,
                        exc,
                        "Verifikasi token & akun Instagram",
                    )
            return

        extra_roots = self._collect_extra_tunnel_roots()
        self._set_stage(None, "Membuka Cloudflare Quick Tunnel...")
        try:
            tunnel_cm = Terowongan(
                video_dir,
                thumb_dir,
                cfg.tunnel_port,
                cfg.cloudflared_path,
                extra_roots=extra_roots,
            )
            tunnel = tunnel_cm.__enter__()
        except Exception as exc:
            for job_id in job_ids:
                attempt_id = self._begin_job_attempt(job_id, "Membuka Cloudflare Quick Tunnel")
                if attempt_id is not None:
                    self._record_job_failure(
                        job_id,
                        attempt_id,
                        exc,
                        "Membuka Cloudflare Quick Tunnel",
                    )
            return

        try:
            for job_id in job_ids:
                self._publish_single_job(cfg, tunnel, token, ig_id, job_id)
        finally:
            tunnel_cm.__exit__(None, None, None)

    def _begin_job_attempt(self, job_id: str, initial_stage: str) -> Optional[int]:
        with session_scope() as session:
            job = session.get(PublishJob, job_id)
            if job is None:
                return None
            job.attempt_count += 1
            job.status = "uploading"
            job.next_retry_at = None
            job.current_stage = initial_stage
            attempt = PublishAttempt(
                job_id=job.id,
                attempt_no=job.attempt_count,
                started_at=datetime.now(),
                status="running",
                stage_reached=initial_stage,
            )
            session.add(attempt)
            session.flush()
            attempt_id = attempt.id

        event_bus.publish(
            "job_updated",
            {"job_id": job_id, "status": "uploading", "stage": initial_stage},
        )
        return attempt_id

    def _publish_single_job(
        self,
        cfg: AppSettings,
        tunnel: Terowongan,
        token: str,
        ig_id: str,
        job_id: str,
    ) -> None:
        video_dir = cfg.video_dir.resolve()
        with session_scope() as session:
            job = session.scalar(
                select(PublishJob)
                .options(joinedload(PublishJob.video))
                .where(PublishJob.id == job_id)
            )
            if job is None:
                return
            file_name = job.file_ref or (job.video.relative_path if job.video else "")
            caption_raw = job.caption or ""
            cover_val = job.cover_value or ""
            label_ai = cfg.label_ai if job.label_ai is None else job.label_ai
            video_source = (
                Path(job.video.source_path) if (job.video and job.video.source_path) else None
            )
            detected_cover = (
                Path(job.video.detected_cover_path)
                if (job.video and job.video.detected_cover_path)
                else None
            )

        last_stage = "Menyiapkan video & tunnel..."
        attempt_id = self._begin_job_attempt(job_id, last_stage)
        if attempt_id is None:
            return

        logger.info(f"Memposting {file_name} (job {job_id})")
        self._set_stage(file_name, last_stage, job_id, attempt_id)

        def _on_stage(msg: str) -> None:
            nonlocal last_stage
            last_stage = msg
            self._set_stage(file_name, msg, job_id, attempt_id)

        def _on_container_created(container_id: str) -> None:
            nonlocal last_stage
            last_stage = f"Container {container_id} dibuat, menunggu Instagram memproses..."
            with session_scope() as session:
                job = session.get(PublishJob, job_id)
                if job is not None:
                    job.status = "processing"
                    job.external_container_id = container_id
                    job.current_stage = last_stage
                att = session.get(PublishAttempt, attempt_id)
                if att is not None:
                    att.external_container_id = container_id
                    att.stage_reached = last_stage
            event_bus.publish(
                "job_updated",
                {
                    "job_id": job_id,
                    "status": "processing",
                    "external_container_id": container_id,
                    "stage": last_stage,
                },
            )

        try:
            path = (
                video_source
                if (video_source and video_source.is_file())
                else (video_dir / file_name).resolve()
            )
            if not path.is_file():
                raise FileNotFoundError(f"file tidak ditemukan: {file_name}")

            url = tunnel.resolve_public_url(path)
            if not url:
                raise RuntimeError(f"file tidak ditemukan di folder pantauan tunnel: {path}")

            _on_stage("Menunggu URL video siap diakses...")
            tunnel.tunggu_siap(url)

            gambar, offset = ambil_cover(cover_val, path, cfg)
            if gambar is None and offset is None and detected_cover and detected_cover.is_file():
                gambar = detected_cover

            cover_url = None
            if gambar:
                cover_url = tunnel.resolve_public_url(gambar)
                if cover_url:
                    _on_stage(f"Menyiapkan cover {gambar.name}...")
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
                on_status=_on_stage,
                on_container_created=_on_container_created,
            )

            finished = datetime.now()
            note = f"{finished:%Y-%m-%d %H:%M} media_id {media_id}"
            with session_scope() as session:
                job = session.get(PublishJob, job_id)
                if job is not None:
                    job.status = "posted"
                    job.current_stage = None
                    job.next_retry_at = None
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

            event_bus.publish(
                "job_updated",
                {
                    "job_id": job_id,
                    "status": "posted",
                    "external_media_id": media_id,
                },
            )
            logger.info(f"  BERHASIL: media_id {media_id}")
        except Exception as exc:
            self._record_job_failure(job_id, attempt_id, exc, last_stage)


scheduler = AutopostPublisher()
