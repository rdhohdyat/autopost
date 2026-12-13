"""Local media browsing, preview streaming, and upload endpoints."""
from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.config import get_settings
from app.schemas import MediaFileItem, MediaListResponse
from app.services import media as media_service

router = APIRouter(prefix="/media", tags=["Media"])


@router.get("/videos", response_model=MediaListResponse)
def list_videos():
    return media_service.list_videos()


@router.get("/thumbs", response_model=MediaListResponse)
def list_thumbs():
    return media_service.list_thumbnails()


@router.post("/videos/upload", response_model=MediaFileItem, status_code=status.HTTP_201_CREATED)
async def upload_video(file: UploadFile = File(...)):
    try:
        return media_service.save_uploaded_media(file, "video")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/thumbs/upload", response_model=MediaFileItem, status_code=status.HTTP_201_CREATED)
async def upload_thumb(file: UploadFile = File(...)):
    try:
        return media_service.save_uploaded_media(file, "thumb")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/videos/{file_path:path}")
def stream_video(file_path: str):
    cfg = get_settings()
    try:
        target = media_service.resolve_safe_media_path(cfg.video_dir, file_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return FileResponse(target)


@router.get("/thumbs/{file_path:path}")
def serve_thumb(file_path: str):
    cfg = get_settings()
    try:
        target = media_service.resolve_safe_media_path(cfg.thumb_dir, file_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return FileResponse(target)
