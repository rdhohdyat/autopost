"""Real-time folder watcher (watchdog), Render Stability Guard, and reconciliation scanner."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from sqlalchemy import select
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from app.config import setup_logging
from app.db.database import session_scope
from app.db.models import WatchFolder
from app.services.ingest import (
    ingest_video_file,
    is_candidate_video_file,
    is_file_readable,
    IMAGE_EXTENSIONS,
    scan_watch_folder,
    sync_sidecar_caption,
    sync_sidecar_cover,
)

logger = setup_logging()


@dataclass
class _PendingFile:
    path: Path
    watch_folder_id: int
    last_size: int = -1
    last_mtime: float = -1.0
    stable_count: int = 0
    first_seen_at: float = 0.0


class StabilityGuard:
    """Debounce guard that holds newly detected files until size & mtime stabilize and read lock clears."""

    def __init__(
        self,
        check_interval_sec: float = 2.0,
        required_stable_checks: int = 3,
        max_wait_sec: float = 3600.0,
    ) -> None:
        self.check_interval_sec = max(0.05, check_interval_sec)
        self.required_stable_checks = max(1, required_stable_checks)
        self.max_wait_sec = max(1.0, max_wait_sec)
        self._lock = threading.RLock()
        self._pending: Dict[Path, _PendingFile] = {}

    def track(self, path: Path, watch_folder_id: int) -> None:
        resolved = path.resolve()
        now = time.monotonic()
        with self._lock:
            existing = self._pending.get(resolved)
            if existing is not None:
                # Reset stability counter on fresh write/move event
                existing.stable_count = 0
                existing.watch_folder_id = watch_folder_id
            else:
                self._pending[resolved] = _PendingFile(
                    path=resolved,
                    watch_folder_id=watch_folder_id,
                    first_seen_at=now,
                )

    def pending_count(self) -> int:
        with self._lock:
            return len(self._pending)

    def clear(self) -> None:
        with self._lock:
            self._pending.clear()

    def poll_once(self) -> List[Tuple[Path, int]]:
        """Evaluate all pending files once; return those confirmed stable & readable."""
        ready: List[Tuple[Path, int]] = []
        now = time.monotonic()

        with self._lock:
            items = list(self._pending.items())

        to_remove: List[Path] = []
        for path, entry in items:
            if not path.is_file():
                to_remove.append(path)
                continue

            if now - entry.first_seen_at > self.max_wait_sec:
                logger.warning(f"StabilityGuard timeout, melepas pantauan: {path.name}")
                to_remove.append(path)
                continue

            try:
                stat = path.stat()
            except OSError:
                entry.stable_count = 0
                continue

            size = stat.st_size
            mtime = stat.st_mtime

            if size <= 0:
                entry.last_size = size
                entry.last_mtime = mtime
                entry.stable_count = 0
                continue

            if size == entry.last_size and abs(mtime - entry.last_mtime) < 1e-6:
                if is_file_readable(path):
                    entry.stable_count += 1
                    if entry.stable_count >= self.required_stable_checks:
                        ready.append((path, entry.watch_folder_id))
                        to_remove.append(path)
                else:
                    entry.stable_count = 0
            else:
                entry.last_size = size
                entry.last_mtime = mtime
                entry.stable_count = 0

        if to_remove:
            with self._lock:
                for p in to_remove:
                    self._pending.pop(p, None)

        return ready


class _VideoEventHandler(FileSystemEventHandler):
    """Watchdog event handler that filters candidates and feeds them into StabilityGuard."""

    def __init__(
        self,
        watch_folder_id: int,
        thumb_dir: Optional[Path],
        guard: StabilityGuard,
    ) -> None:
        super().__init__()
        self.watch_folder_id = watch_folder_id
        self.thumb_dir = thumb_dir
        self.guard = guard

    def _sync_side_file(self, path: Path) -> bool:
        """Handle caption (.txt) and thumbnail (image) side files; True if handled."""
        suffix = path.suffix.lower()
        if suffix == ".txt":
            sync = sync_sidecar_caption
        elif suffix in IMAGE_EXTENSIONS:
            sync = sync_sidecar_cover
        else:
            return False
        try:
            sync(path)
        except Exception as exc:  # never let a side file break the watcher thread
            logger.info(f"Gagal sinkron {path.name}: {exc}")
        return True

    def _handle_path(self, raw_path: str) -> None:
        path = Path(raw_path)
        if self._sync_side_file(path):
            return
        if not is_candidate_video_file(path, thumb_dir=self.thumb_dir):
            return
        self.guard.track(path, self.watch_folder_id)

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._handle_path(event.src_path)

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory and getattr(event, "dest_path", None):
            self._handle_path(event.dest_path)

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            path = Path(event.src_path)
            if self._sync_side_file(path):
                return
            if is_candidate_video_file(path, thumb_dir=self.thumb_dir):
                # Only reset stability if file is already being tracked by guard
                with self.guard._lock:
                    if path.resolve() in self.guard._pending:
                        self.guard.track(path, self.watch_folder_id)


class FolderWatcherService:
    """Coordinates OS-level Watchdog observers, StabilityGuard, and periodic reconciliation."""

    def __init__(
        self,
        check_interval_sec: float = 2.0,
        required_stable_checks: int = 3,
        reconcile_interval_sec: float = 300.0,
    ) -> None:
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._observer: Optional[Observer] = None
        self._stability_thread: Optional[threading.Thread] = None
        self._reconcile_thread: Optional[threading.Thread] = None
        self._watched_folder_ids: List[int] = []
        self._running = False
        self._reconcile_interval_sec = max(5.0, reconcile_interval_sec)
        self._on_ingested: Optional[Callable[[dict], None]] = None
        self.stability_guard = StabilityGuard(
            check_interval_sec=check_interval_sec,
            required_stable_checks=required_stable_checks,
        )

    def set_on_ingested(self, callback: Optional[Callable[[dict], None]]) -> None:
        self._on_ingested = callback

    def start(self, run_startup_scan: bool = True) -> None:
        with self._lock:
            if self._running:
                return
            self._stop_event.clear()
            self._observer = Observer()
            self._schedule_active_folders_locked()
            self._observer.start()
            self._running = True

            self._stability_thread = threading.Thread(
                target=self._stability_loop,
                name="autopost-stability-guard",
                daemon=True,
            )
            self._stability_thread.start()

            self._reconcile_thread = threading.Thread(
                target=self._reconcile_loop,
                args=(run_startup_scan,),
                name="autopost-folder-reconcile",
                daemon=True,
            )
            self._reconcile_thread.start()
            logger.info(
                f"FolderWatcher aktif memantau {len(self._watched_folder_ids)} folder."
            )

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._stop_event.set()
            observer = self._observer
            self._observer = None
            self._running = False
            self._watched_folder_ids = []

        if observer is not None:
            try:
                observer.stop()
                observer.join(timeout=5)
            except Exception:
                pass
        self.stability_guard.clear()
        logger.info("FolderWatcher dihentikan.")

    def reload(self) -> None:
        """Dynamically reload watched folders from SQLite without restarting FastAPI."""
        with self._lock:
            if not self._running or self._observer is None:
                return
            self._observer.unschedule_all()
            self._schedule_active_folders_locked()
            logger.info(
                f"FolderWatcher dimuat ulang: {len(self._watched_folder_ids)} folder aktif."
            )

    def _schedule_active_folders_locked(self) -> None:
        assert self._observer is not None
        watched: List[int] = []
        with session_scope() as session:
            folders = session.scalars(
                select(WatchFolder).where(WatchFolder.is_active.is_(True)).order_by(WatchFolder.id.asc())
            ).all()

        for folder in folders:
            folder_path = Path(folder.folder_path).resolve()
            if not folder_path.is_dir():
                logger.warning(f"Folder pantauan tidak ditemukan, dilewati: {folder_path}")
                continue
            thumb_dir = Path(folder.thumb_path).resolve() if folder.thumb_path else None
            handler = _VideoEventHandler(
                watch_folder_id=folder.id,
                thumb_dir=thumb_dir,
                guard=self.stability_guard,
            )
            try:
                self._observer.schedule(handler, str(folder_path), recursive=folder.recursive)
                watched.append(folder.id)
            except Exception as exc:
                logger.error(f"Gagal memantau folder {folder_path}: {exc}")

        self._watched_folder_ids = watched

    def _stability_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                ready_files = self.stability_guard.poll_once()
                for path, folder_id in ready_files:
                    ingest_video_file(
                        path,
                        watch_folder_id=folder_id,
                        on_ingested=self._on_ingested,
                    )
            except Exception as exc:
                logger.error(f"ERROR stability loop: {exc}")

            if self._stop_event.wait(timeout=self.stability_guard.check_interval_sec):
                break

    def reconcile_all_active(self) -> None:
        """Run a reconciliation scan across all active watch folders."""
        with session_scope() as session:
            folder_ids = list(
                session.scalars(
                    select(WatchFolder.id).where(WatchFolder.is_active.is_(True))
                ).all()
            )
        for fid in folder_ids:
            if self._stop_event.is_set():
                break
            try:
                summary = scan_watch_folder(fid, on_ingested=self._on_ingested)
                if summary.ingested > 0 or summary.missing_marked > 0:
                    logger.info(
                        f"Reconciliation folder #{fid}: +{summary.ingested} baru, "
                        f"{summary.duplicates} duplikat, {summary.missing_marked} hilang."
                    )
            except Exception as exc:
                logger.error(f"ERROR reconciliation folder #{fid}: {exc}")

    def _reconcile_loop(self, run_startup_scan: bool) -> None:
        if run_startup_scan and not self._stop_event.is_set():
            self.reconcile_all_active()

        while not self._stop_event.wait(timeout=self._reconcile_interval_sec):
            self.reconcile_all_active()

    def get_status(self) -> dict:
        with self._lock:
            return {
                "running": self._running,
                "watched_folder_ids": list(self._watched_folder_ids),
                "watched_count": len(self._watched_folder_ids),
                "pending_stability_count": self.stability_guard.pending_count(),
                "reconcile_interval_sec": self._reconcile_interval_sec,
            }


folder_watcher = FolderWatcherService()
