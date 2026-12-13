"""Video Inbox, HTTP Range video streaming, cover preview, and ignore/restore endpoints."""
from __future__ import annotations

import mimetypes
import re
from pathlib import Path
from typing import Iterator, List, Optional

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.config import get_settings
from app.db.database import session_scope
from app.db.models import PublishJob, Video, WatchFolder
from app.schemas import (
    ActionResponse,
    IgnoredVideoItem,
    IgnoredVideoListResponse,
    VideoInboxItem,
    VideoInboxResponse,
    VideoRestoreResponse,
)
from app.services.ingest import restore_ignored_video

router = APIRouter(prefix="/videos", tags=["Videos"])

RANGE_HEADER_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
STREAM_CHUNK_SIZE = 256 * 1024  # 256 KB


def _allowed_roots(session) -> List[Path]:
    cfg = get_settings()
    roots: List[Path] = [cfg.video_dir.resolve(), cfg.thumb_dir.resolve()]
    folders = session.scalars(select(WatchFolder)).all()
    for f in folders:
        if f.folder_path:
            roots.append(Path(f.folder_path).resolve())
        if f.thumb_path:
            roots.append(Path(f.thumb_path).resolve())
    return roots


def _is_within_roots(target: Path, roots: List[Path]) -> bool:
    try:
        resolved = target.resolve()
    except OSError:
        return False
    return any(root in resolved.parents for root in roots)


def _iter_file_range(path: Path, start: int, end: int) -> Iterator[bytes]:
    with open(path, "rb") as handle:
        handle.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            chunk = handle.read(min(STREAM_CHUNK_SIZE, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


@router.get("/inbox", response_model=VideoInboxResponse)
def get_video_inbox():
    """Return unscheduled (queued) jobs detected by the watcher or created without a time."""
    with session_scope() as session:
        stmt = (
            select(PublishJob)
            .options(joinedload(PublishJob.video).joinedload(Video.watch_folder))
            .where(PublishJob.status == "queued", PublishJob.video_id.is_not(None))
            .order_by(PublishJob.created_at.desc())
        )
        jobs = session.scalars(stmt).unique().all()

        items: List[VideoInboxItem] = []
        for job in jobs:
            vid = job.video
            if vid is None or vid.status == "ignored":
                continue

            src_path = Path(vid.source_path)
            cover_url: Optional[str] = None
            if vid.detected_cover_path and Path(vid.detected_cover_path).is_file():
                cover_url = f"/api/videos/{vid.id}/cover"

            items.append(
                VideoInboxItem(
                    video_id=vid.id,
                    job_id=job.id,
                    watch_folder_id=vid.watch_folder_id,
                    watch_folder_name=vid.watch_folder.name if vid.watch_folder else None,
                    filename=vid.filename,
                    relative_path=vid.relative_path or vid.filename,
                    source_path=vid.source_path,
                    file_size_bytes=vid.file_size_bytes,
                    duration_sec=vid.duration_sec,
                    width=vid.width,
                    height=vid.height,
                    sidecar_caption=vid.sidecar_caption,
                    caption=job.caption or "",
                    cover_value=job.cover_value or "",
                    cover_url=cover_url,
                    stream_url=f"/api/videos/{vid.id}/stream",
                    video_exists=src_path.is_file(),
                    detected_at=vid.detected_at.isoformat(timespec="seconds"),
                )
            )

    return VideoInboxResponse(total=len(items), items=items)


@router.get("/ignored", response_model=IgnoredVideoListResponse)
def list_ignored_videos():
    """Return videos the user chose to ignore, newest first, so they can be restored."""
    with session_scope() as session:
        videos = session.scalars(
            select(Video)
            .options(joinedload(Video.watch_folder))
            .where(Video.status == "ignored")
            .order_by(Video.detected_at.desc())
        ).all()
        items = [
            IgnoredVideoItem(
                video_id=v.id,
                watch_folder_id=v.watch_folder_id,
                watch_folder_name=v.watch_folder.name if v.watch_folder else None,
                filename=v.filename,
                relative_path=v.relative_path or v.filename,
                source_path=v.source_path,
                file_size_bytes=v.file_size_bytes,
                duration_sec=v.duration_sec,
                cover_url=(
                    f"/api/videos/{v.id}/cover"
                    if v.detected_cover_path and Path(v.detected_cover_path).is_file()
                    else None
                ),
                video_exists=Path(v.source_path).is_file(),
                detected_at=v.detected_at.isoformat(timespec="seconds"),
            )
            for v in videos
        ]
    return IgnoredVideoListResponse(total=len(items), items=items)


@router.post("/{video_id}/restore", response_model=VideoRestoreResponse)
def restore_video(video_id: int):
    """Undo ignore: the video returns to the Inbox (without duplicating an active job)."""
    try:
        res = restore_ignored_video(video_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if not res.video_exists:
        message = f"'{res.filename}' dikembalikan, tapi file videonya tidak ditemukan di folder"
    elif res.created_job:
        message = f"'{res.filename}' dikembalikan ke Antrean Video"
    else:
        message = f"'{res.filename}' dikembalikan (jadwal aktifnya tetap dipakai)"
    return VideoRestoreResponse(
        ok=True,
        message=message,
        video_id=res.video_id,
        job_id=res.job_id,
        created_job=res.created_job,
        video_exists=res.video_exists,
    )


@router.get("/{video_id}/stream")
def stream_video_by_id(video_id: int, request: Request):
    """Stream a video with HTTP Range support for smooth HTML5 <video> seeking."""
    with session_scope() as session:
        vid = session.get(Video, video_id)
        if vid is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video tidak ditemukan")
        target = Path(vid.source_path).resolve()
        roots = _allowed_roots(session)
        if not _is_within_roots(target, roots):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Akses file di luar folder pantauan ditolak",
            )

    if not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File video tidak ditemukan di disk",
        )

    file_size = target.stat().st_size
    content_type, _ = mimetypes.guess_type(target.name)
    media_type = content_type or "video/mp4"

    range_header = request.headers.get("range")
    if not range_header:
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
        }
        return StreamingResponse(
            _iter_file_range(target, 0, max(0, file_size - 1)),
            status_code=status.HTTP_200_OK,
            media_type=media_type,
            headers=headers,
        )

    match = RANGE_HEADER_RE.match(range_header.strip())
    if not match or file_size == 0:
        raise HTTPException(
            status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
            detail="Header Range tidak valid",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    start_str, end_str = match.group(1), match.group(2)
    if start_str == "" and end_str == "":
        raise HTTPException(
            status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    if start_str == "":
        suffix_len = int(end_str)
        start = max(0, file_size - suffix_len)
        end = file_size - 1
    else:
        start = int(start_str)
        end = int(end_str) if end_str != "" else file_size - 1

    if start >= file_size or end < start:
        raise HTTPException(
            status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    end = min(end, file_size - 1)
    content_length = end - start + 1
    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
    }
    return StreamingResponse(
        _iter_file_range(target, start, end),
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type=media_type,
        headers=headers,
    )


@router.get("/{video_id}/cover")
def serve_video_cover(video_id: int):
    """Serve the auto-matched cover image for a video."""
    with session_scope() as session:
        vid = session.get(Video, video_id)
        if vid is None or not vid.detected_cover_path:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cover tidak ditemukan")
        target = Path(vid.detected_cover_path).resolve()
        roots = _allowed_roots(session)
        if not _is_within_roots(target, roots):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Akses cover di luar folder pantauan ditolak",
            )

    if not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File cover tidak ditemukan")
    return FileResponse(target)


@router.post("/{video_id}/ignore", response_model=ActionResponse)
def ignore_video(video_id: int):
    """Mark a video as ignored and remove its unscheduled queued job(s) so it won't reappear."""
    with session_scope() as session:
        vid = session.get(Video, video_id)
        if vid is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video tidak ditemukan")

        vid.status = "ignored"
        queued_jobs = session.scalars(
            select(PublishJob).where(
                PublishJob.video_id == video_id,
                PublishJob.status == "queued",
            )
        ).all()
        for job in queued_jobs:
            session.delete(job)

    return ActionResponse(ok=True, message=f"Video '{vid.filename}' ditandai diabaikan")
