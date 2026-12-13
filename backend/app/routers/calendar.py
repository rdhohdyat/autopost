"""Calendar range query endpoint for the interactive AutoPost calendar."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas import CalendarResponse
from app.services import schedule as schedule_service

router = APIRouter(prefix="/calendar", tags=["Calendar"])


@router.get("", response_model=CalendarResponse)
def get_calendar_events(
    start: str = Query(..., description="Tanggal/waktu awal (YYYY-MM-DD atau ISO 8601)"),
    end: str = Query(..., description="Tanggal/waktu akhir (YYYY-MM-DD atau ISO 8601)"),
    status_filter: Optional[str] = Query(None, alias="status", description="Filter status jadwal"),
    search: Optional[str] = Query(None, description="Cari nama file, caption, atau catatan"),
):
    try:
        start_dt, end_dt, items, stats = schedule_service.list_calendar_jobs(
            start=start,
            end=end,
            status=status_filter,
            search=search,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return CalendarResponse(
        start=start_dt.isoformat(timespec="seconds"),
        end=end_dt.isoformat(timespec="seconds"),
        items=items,
        stats=stats,
    )
