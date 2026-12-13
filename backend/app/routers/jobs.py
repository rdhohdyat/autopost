"""Job CRUD, calendar drag-and-drop reschedule, unschedule, retry, and attempts endpoints."""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas import (
    ActionResponse,
    JobRescheduleRequest,
    PublishAttemptItem,
    ScheduleCreate,
    ScheduleItem,
    ScheduleListResponse,
    ScheduleUpdate,
)
from app.services import schedule as schedule_service
from app.services.auto_scheduler import auto_schedule_job
from app.services.scheduler import scheduler

router = APIRouter(prefix="/jobs", tags=["Jobs"])


@router.get("", response_model=ScheduleListResponse)
def list_jobs(
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
):
    items, stats = schedule_service.list_schedules(status=status_filter, search=search)
    return ScheduleListResponse(items=items, stats=stats)


@router.get("/{item_id}", response_model=ScheduleItem)
def get_job(item_id: str):
    item = schedule_service.get_schedule(item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jadwal tidak ditemukan")
    return item


@router.post("", response_model=ScheduleItem, status_code=status.HTTP_201_CREATED)
def create_job(payload: ScheduleCreate):
    try:
        return schedule_service.create_schedule(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.put("/{item_id}", response_model=ScheduleItem)
def update_job(item_id: str, payload: ScheduleUpdate):
    try:
        updated = schedule_service.update_schedule(item_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jadwal tidak ditemukan")
    return updated


@router.patch("/{item_id}/reschedule", response_model=ScheduleItem)
def reschedule_job(item_id: str, payload: JobRescheduleRequest):
    try:
        updated = schedule_service.reschedule_job(item_id, payload.scheduled_at)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jadwal tidak ditemukan")
    return updated


@router.post("/{item_id}/unschedule", response_model=ScheduleItem)
def unschedule_job(item_id: str):
    try:
        updated = schedule_service.unschedule_job(item_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jadwal tidak ditemukan")
    return updated


@router.post("/{item_id}/auto-schedule", response_model=ScheduleItem)
def auto_schedule_single_job(item_id: str):
    try:
        updated = auto_schedule_job(item_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jadwal tidak ditemukan")
    return updated


@router.post("/{item_id}/retry", response_model=ScheduleItem)
def retry_job(item_id: str):
    try:
        item = schedule_service.reset_schedule_to_pending(item_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jadwal tidak ditemukan")
    return item


@router.post("/{item_id}/post-now", response_model=ActionResponse)
def post_job_now(item_id: str):
    item = schedule_service.get_schedule(item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jadwal tidak ditemukan")

    started = scheduler.trigger_post_single_async(item_id)
    if not started:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Proses posting lain sedang berjalan. Tunggu hingga selesai.",
        )
    return ActionResponse(ok=True, message=f"Posting {item.file} dimulai di latar belakang")


@router.get("/{item_id}/attempts", response_model=List[PublishAttemptItem])
def get_job_attempts(item_id: str):
    attempts = schedule_service.list_job_attempts(item_id)
    if attempts is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jadwal tidak ditemukan")
    return attempts


@router.delete("/{item_id}", response_model=ActionResponse)
def delete_job(item_id: str):
    try:
        deleted = schedule_service.delete_schedule(item_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jadwal tidak ditemukan")
    return ActionResponse(ok=True, message="Jadwal berhasil dihapus")
