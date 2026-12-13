"""Log viewer endpoints backed by autopost.log."""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.config import get_settings
from app.schemas import ActionResponse, LogsResponse

router = APIRouter(prefix="/logs", tags=["Logs"])


@router.get("", response_model=LogsResponse)
def get_logs(limit: int = Query(200, ge=1, le=2000)):
    cfg = get_settings()
    if not cfg.log_file.exists():
        return LogsResponse(lines=[], total_lines=0)

    all_lines = cfg.log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    return LogsResponse(lines=all_lines[-limit:], total_lines=len(all_lines))


@router.delete("", response_model=ActionResponse)
def clear_logs():
    cfg = get_settings()
    cfg.log_file.write_text("", encoding="utf-8")
    return ActionResponse(ok=True, message="Log berhasil dibersihkan")
