"""Media management service for local VIDEO_DIR and THUMB_DIR."""
from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from urllib.parse import quote

from fastapi import UploadFile

from app.config import get_settings
from app.schemas import MediaFileItem, MediaListResponse
from app.services.schedule import EKST_COVER

VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v", ".webm")
IMAGE_EXTENSIONS = EKST_COVER


def _sanitize_filename(filename: str) -> str:
    name = Path(filename).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip()
    if not name or name in (".", ".."):
        raise ValueError("Nama file tidak valid")
    return name


def resolve_safe_media_path(base_dir: Path, relative_path: str) -> Path:
    base = base_dir.resolve()
    target = (base / relative_path).resolve()
    if base not in target.parents or not target.is_file():
        raise FileNotFoundError(f"File tidak ditemukan: {relative_path}")
    return target


def list_videos() -> MediaListResponse:
    cfg = get_settings()
    video_dir = cfg.video_dir.resolve()
    thumb_dir = cfg.thumb_dir.resolve()

    if not video_dir.is_dir():
        return MediaListResponse(directory=str(video_dir), directory_exists=False, items=[])

    items: List[MediaFileItem] = []
    for path in sorted(video_dir.rglob("*"), key=lambda p: p.stat().st_mtime, reverse=True):
        if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
            continue
        # Skip files inside thumb_dir if thumb_dir is nested inside video_dir
        if thumb_dir in path.parents:
            continue

        rel = path.relative_to(video_dir).as_posix()
        stat = path.stat()

        caption_txt: Optional[str] = None
        txt_file = path.with_suffix(".txt")
        if txt_file.is_file():
            try:
                caption_txt = txt_file.read_text(encoding="utf-8").strip()
            except Exception:
                caption_txt = None

        matched_cover: Optional[str] = None
        matched_cover_url: Optional[str] = None
        if thumb_dir.is_dir():
            for ext in IMAGE_EXTENSIONS:
                candidate = (thumb_dir / (path.stem + ext)).resolve()
                if candidate.is_file() and thumb_dir in candidate.parents:
                    matched_cover = candidate.relative_to(thumb_dir).as_posix()
                    matched_cover_url = f"/api/media/thumbs/{quote(matched_cover)}"
                    break

        items.append(
            MediaFileItem(
                name=path.name,
                relative_path=rel,
                size_bytes=stat.st_size,
                modified_at=datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                url=f"/api/media/videos/{quote(rel)}",
                caption_txt=caption_txt,
                matched_cover=matched_cover,
                matched_cover_url=matched_cover_url,
            )
        )

    return MediaListResponse(directory=str(video_dir), directory_exists=True, items=items)


def list_thumbnails() -> MediaListResponse:
    cfg = get_settings()
    thumb_dir = cfg.thumb_dir.resolve()

    if not thumb_dir.is_dir():
        return MediaListResponse(directory=str(thumb_dir), directory_exists=False, items=[])

    items: List[MediaFileItem] = []
    for path in sorted(thumb_dir.rglob("*"), key=lambda p: p.stat().st_mtime, reverse=True):
        if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        rel = path.relative_to(thumb_dir).as_posix()
        stat = path.stat()
        items.append(
            MediaFileItem(
                name=path.name,
                relative_path=rel,
                size_bytes=stat.st_size,
                modified_at=datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                url=f"/api/media/thumbs/{quote(rel)}",
            )
        )

    return MediaListResponse(directory=str(thumb_dir), directory_exists=True, items=items)


def save_uploaded_media(upload: UploadFile, target_kind: str) -> MediaFileItem:
    cfg = get_settings()
    if target_kind == "video":
        base_dir = cfg.video_dir.resolve()
        allowed_exts = VIDEO_EXTENSIONS
        url_prefix = "/api/media/videos"
    elif target_kind == "thumb":
        base_dir = cfg.thumb_dir.resolve()
        allowed_exts = IMAGE_EXTENSIONS
        url_prefix = "/api/media/thumbs"
    else:
        raise ValueError("Jenis media harus 'video' atau 'thumb'")

    safe_name = _sanitize_filename(upload.filename or "")
    ext = Path(safe_name).suffix.lower()
    if ext not in allowed_exts:
        raise ValueError(f"Ekstensi file tidak didukung: {ext}. Didukung: {', '.join(allowed_exts)}")

    base_dir.mkdir(parents=True, exist_ok=True)
    dest = (base_dir / safe_name).resolve()
    if base_dir not in dest.parents:
        raise ValueError("Path tujuan tidak valid")

    with open(dest, "wb") as out:
        shutil.copyfileobj(upload.file, out)

    stat = dest.stat()
    rel = dest.relative_to(base_dir).as_posix()
    return MediaFileItem(
        name=dest.name,
        relative_path=rel,
        size_bytes=stat.st_size,
        modified_at=datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        url=f"{url_prefix}/{quote(rel)}",
    )
