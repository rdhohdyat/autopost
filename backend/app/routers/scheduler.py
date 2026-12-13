"""Scheduler control and live status endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.schemas import ActionResponse, SchedulerStatusResponse
from app.services.scheduler import scheduler

router = APIRouter(prefix="/scheduler", tags=["Scheduler"])


@router.get("/status", response_model=SchedulerStatusResponse)
def get_scheduler_status():
    return scheduler.get_status()


@router.post("/start", response_model=ActionResponse)
def start_scheduler():
    started = scheduler.start_loop()
    if not started:
        return ActionResponse(ok=True, message="Scheduler sudah berjalan")
    return ActionResponse(ok=True, message="Scheduler otomatis dijalankan")


@router.post("/stop", response_model=ActionResponse)
def stop_scheduler():
    stopped = scheduler.stop_loop()
    if not stopped:
        return ActionResponse(ok=True, message="Scheduler sudah berhenti")
    return ActionResponse(ok=True, message="Scheduler otomatis dihentikan")


@router.post("/run-now", response_model=ActionResponse)
def run_due_now():
    started = scheduler.trigger_run_due_async()
    if not started:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Proses posting sedang berjalan. Tunggu hingga selesai.",
        )
    return ActionResponse(ok=True, message="Pengecekan jadwal jatuh tempo dimulai")
