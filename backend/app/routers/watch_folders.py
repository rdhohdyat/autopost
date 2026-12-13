"""Watch folder CRUD, path validation, and manual scan endpoints."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db.database import session_scope
from app.db.models import PublishJob, Video, WatchFolder
from app.schemas import (
    ActionResponse,
    WatchFolderCreate,
    WatchFolderItem,
    WatchFolderListResponse,
    WatchFolderScanResponse,
    WatchFolderUpdate,
    WatchFolderValidateRequest,
    WatchFolderValidateResponse,
)
from app.services.ingest import is_candidate_video_file, scan_watch_folder
from app.services.watcher import folder_watcher

router = APIRouter(prefix="/watch-folders", tags=["Watch Folders"])

TIME_SLOT_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
VALID_SCHEDULE_MODES = frozenset({"manual", "auto_slot"})


def _parse_slots(raw_json: str) -> List[str]:
    try:
        parsed = json.loads(raw_json or "[]")
        if isinstance(parsed, list):
            return [str(x) for x in parsed if isinstance(x, str)]
    except ValueError:
        pass
    return ["12:00", "18:00"]


def _validate_slots(slots: List[str]) -> List[str]:
    cleaned: List[str] = []
    for item in slots:
        s = item.strip()
        if not TIME_SLOT_RE.match(s):
            raise ValueError(f"Format slot jam tidak valid: '{item}'. Gunakan HH:MM (contoh: 18:00)")
        if s not in cleaned:
            cleaned.append(s)
    return sorted(cleaned)


def _validate_mode(mode: str) -> str:
    m = (mode or "").strip().lower()
    if m not in VALID_SCHEDULE_MODES:
        raise ValueError("schedule_mode harus 'manual' atau 'auto_slot'")
    return m


def _to_folder_item(folder: WatchFolder, video_count: int, queued_count: int) -> WatchFolderItem:
    f_path = Path(folder.folder_path)
    t_path = Path(folder.thumb_path) if folder.thumb_path else None
    return WatchFolderItem(
        id=folder.id,
        name=folder.name,
        folder_path=folder.folder_path,
        folder_exists=f_path.is_dir(),
        thumb_path=folder.thumb_path,
        thumb_exists=bool(t_path and t_path.is_dir()),
        recursive=folder.recursive,
        is_active=folder.is_active,
        schedule_mode=folder.schedule_mode,
        auto_slots=_parse_slots(folder.auto_slots_json),
        video_count=video_count,
        queued_count=queued_count,
        last_scan_at=folder.last_scan_at.isoformat(timespec="seconds") if folder.last_scan_at else None,
        created_at=folder.created_at.isoformat(timespec="seconds"),
    )


@router.get("", response_model=WatchFolderListResponse)
def list_watch_folders():
    with session_scope() as session:
        folders = session.scalars(select(WatchFolder).order_by(WatchFolder.id.asc())).all()
        vid_counts = dict(
            session.execute(
                select(Video.watch_folder_id, func.count())
                .where(Video.watch_folder_id.is_not(None), Video.status != "ignored")
                .group_by(Video.watch_folder_id)
            ).all()
        )
        queued_counts = dict(
            session.execute(
                select(Video.watch_folder_id, func.count())
                .join(PublishJob, PublishJob.video_id == Video.id)
                .where(
                    Video.watch_folder_id.is_not(None),
                    Video.status != "ignored",
                    PublishJob.status == "queued",
                )
                .group_by(Video.watch_folder_id)
            ).all()
        )
        items = [
            _to_folder_item(f, int(vid_counts.get(f.id, 0)), int(queued_counts.get(f.id, 0)))
            for f in folders
        ]

    watcher_status = folder_watcher.get_status()
    return WatchFolderListResponse(
        watcher_running=watcher_status["running"],
        watched_count=watcher_status["watched_count"],
        pending_stability_count=watcher_status["pending_stability_count"],
        items=items,
    )


@router.post("/validate-path", response_model=WatchFolderValidateResponse)
def validate_watch_folder_path(payload: WatchFolderValidateRequest):
    raw = payload.path.strip()
    try:
        resolved = Path(raw).expanduser().resolve()
    except OSError as exc:
        return WatchFolderValidateResponse(
            path=raw,
            resolved_path=raw,
            exists=False,
            is_dir=False,
            readable=False,
            video_count=0,
            message=f"Path tidak valid: {exc}",
        )

    exists = resolved.exists()
    is_dir = resolved.is_dir()
    readable = is_dir and os.access(resolved, os.R_OK)
    video_count = 0

    if not exists:
        msg = "Folder tidak ditemukan di komputer ini."
    elif not is_dir:
        msg = "Path tersebut bukan direktori/folder."
    elif not readable:
        msg = "Folder tidak dapat dibaca (cek izin akses)."
    else:
        iterator = resolved.rglob("*") if payload.recursive else resolved.glob("*")
        try:
            for p in iterator:
                if p.is_file() and is_candidate_video_file(p):
                    video_count += 1
                    if video_count >= 5000:
                        break
            msg = f"Folder valid dan dapat dibaca ({video_count} file video ditemukan)."
        except OSError as exc:
            readable = False
            msg = f"Gagal membaca isi folder: {exc}"

    return WatchFolderValidateResponse(
        path=raw,
        resolved_path=str(resolved),
        exists=exists,
        is_dir=is_dir,
        readable=readable,
        video_count=video_count,
        message=msg,
    )


@router.post("", response_model=WatchFolderItem, status_code=status.HTTP_201_CREATED)
def create_watch_folder(payload: WatchFolderCreate):
    try:
        mode = _validate_mode(payload.schedule_mode)
        slots = _validate_slots(payload.auto_slots)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    resolved_folder = str(Path(payload.folder_path.strip()).expanduser().resolve())
    resolved_thumb: Optional[str] = None
    if payload.thumb_path and payload.thumb_path.strip():
        resolved_thumb = str(Path(payload.thumb_path.strip()).expanduser().resolve())

    try:
        with session_scope() as session:
            folder = WatchFolder(
                name=payload.name.strip(),
                folder_path=resolved_folder,
                thumb_path=resolved_thumb,
                recursive=payload.recursive,
                is_active=payload.is_active,
                schedule_mode=mode,
                auto_slots_json=json.dumps(slots),
            )
            session.add(folder)
            session.flush()
            folder_id = folder.id
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Folder '{resolved_folder}' sudah terdaftar",
        ) from exc

    folder_watcher.reload()
    if payload.scan_now and payload.is_active and Path(resolved_folder).is_dir():
        scan_watch_folder(folder_id)

    with session_scope() as session:
        folder = session.get(WatchFolder, folder_id)
        assert folder is not None
        vid_cnt = (
            session.scalar(
                select(func.count()).where(
                    Video.watch_folder_id == folder_id, Video.status != "ignored"
                )
            )
            or 0
        )
        q_cnt = (
            session.scalar(
                select(func.count())
                .select_from(PublishJob)
                .join(Video, PublishJob.video_id == Video.id)
                .where(
                    Video.watch_folder_id == folder_id,
                    Video.status != "ignored",
                    PublishJob.status == "queued",
                )
            )
            or 0
        )
        return _to_folder_item(folder, int(vid_cnt), int(q_cnt))


@router.put("/{folder_id}", response_model=WatchFolderItem)
def update_watch_folder(folder_id: int, payload: WatchFolderUpdate):
    try:
        mode = _validate_mode(payload.schedule_mode) if payload.schedule_mode is not None else None
        slots = _validate_slots(payload.auto_slots) if payload.auto_slots is not None else None
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    try:
        with session_scope() as session:
            folder = session.get(WatchFolder, folder_id)
            if folder is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Folder pantauan tidak ditemukan",
                )

            if payload.name is not None:
                folder.name = payload.name.strip()
            if payload.folder_path is not None:
                folder.folder_path = str(Path(payload.folder_path.strip()).expanduser().resolve())
            if payload.thumb_path is not None:
                folder.thumb_path = (
                    str(Path(payload.thumb_path.strip()).expanduser().resolve())
                    if payload.thumb_path.strip()
                    else None
                )
            if payload.recursive is not None:
                folder.recursive = payload.recursive
            if payload.is_active is not None:
                folder.is_active = payload.is_active
            if mode is not None:
                folder.schedule_mode = mode
            if slots is not None:
                folder.auto_slots_json = json.dumps(slots)
            session.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Path folder tersebut sudah terdaftar di entri lain",
        ) from exc

    folder_watcher.reload()

    with session_scope() as session:
        folder = session.get(WatchFolder, folder_id)
        assert folder is not None
        vid_cnt = (
            session.scalar(
                select(func.count()).where(
                    Video.watch_folder_id == folder_id, Video.status != "ignored"
                )
            )
            or 0
        )
        q_cnt = (
            session.scalar(
                select(func.count())
                .select_from(PublishJob)
                .join(Video, PublishJob.video_id == Video.id)
                .where(
                    Video.watch_folder_id == folder_id,
                    Video.status != "ignored",
                    PublishJob.status == "queued",
                )
            )
            or 0
        )
        return _to_folder_item(folder, int(vid_cnt), int(q_cnt))


@router.delete("/{folder_id}", response_model=ActionResponse)
def delete_watch_folder(folder_id: int):
    with session_scope() as session:
        folder = session.get(WatchFolder, folder_id)
        if folder is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Folder pantauan tidak ditemukan",
            )
        session.delete(folder)

    folder_watcher.reload()
    return ActionResponse(ok=True, message="Folder pantauan berhasil dihapus")


@router.post("/{folder_id}/scan", response_model=WatchFolderScanResponse)
def scan_folder_now(folder_id: int):
    try:
        summary = scan_watch_folder(folder_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return WatchFolderScanResponse(
        folder_id=summary.folder_id,
        folder_path=summary.folder_path,
        directory_exists=summary.directory_exists,
        scanned=summary.scanned,
        ingested=summary.ingested,
        duplicates=summary.duplicates,
        skipped=summary.skipped,
        ignored=summary.ignored,
        missing_marked=summary.missing_marked,
        errors=summary.errors,
    )
