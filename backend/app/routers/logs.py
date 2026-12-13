"""Log viewer endpoints backed by autopost.log."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query

from app.config import get_settings
from app.schemas import ActionResponse, LogsResponse

router = APIRouter(prefix="/logs", tags=["Logs"])


@router.get("", response_model=LogsResponse)
def get_logs(
    limit: int = Query(200, ge=1, le=2000),
    search: Optional[str] = Query(None, max_length=200),
):
    cfg = get_settings()
    if not cfg.log_file.exists():
        return LogsResponse(lines=[], total_lines=0, matched_lines=0)

    all_lines = cfg.log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    needle = (search or "").strip().lower()
    matched = [ln for ln in all_lines if needle in ln.lower()] if needle else all_lines
    return LogsResponse(
        lines=matched[-limit:],
        total_lines=len(all_lines),
        matched_lines=len(matched),
    )


@router.delete("", response_model=ActionResponse)
def clear_logs():
    cfg = get_settings()
    cfg.log_file.write_text("", encoding="utf-8")
    return ActionResponse(ok=True, message="Log berhasil dibersihkan")
