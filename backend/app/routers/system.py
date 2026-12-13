"""Health and system diagnostics endpoints (replaces --cek CLI flag)."""
from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter
from sqlalchemy import text

from app.config import get_settings
from app.db.database import get_active_db_path, get_engine
from app.schemas import InstagramAccount, SystemCheckResponse
from app.services.instagram import get_target_account, get_valid_token, list_assigned_accounts

router = APIRouter(tags=["System"])


@router.get("/health")
def health_check():
    journal_mode = "unknown"
    try:
        with get_engine().connect() as conn:
            journal_mode = str(conn.execute(text("PRAGMA journal_mode;")).scalar() or "unknown")
    except Exception:
        journal_mode = "error"
    return {
        "status": "ok",
        "service": "ig-autopost-backend",
        "database": str(get_active_db_path()),
        "journal_mode": journal_mode,
    }


@router.get("/system/check", response_model=SystemCheckResponse)
def system_check():
    cfg = get_settings()
    cf_resolved = shutil.which(cfg.cloudflared_path) or (
        cfg.cloudflared_path if Path(cfg.cloudflared_path).is_file() else None
    )

    token_configured = bool(
        cfg.ig_access_token and cfg.ig_access_token != "tempel_token_di_sini"
    )
    accounts: list[InstagramAccount] = []
    target_account: InstagramAccount | None = None
    error_msg: str | None = None

    try:
        token = get_valid_token(cfg)
        raw_accounts = list_assigned_accounts(token, api_version=cfg.api_version)
        accounts = [
            InstagramAccount(id=str(x["id"]), username=x.get("username"))
            for x in raw_accounts
        ]
        target = get_target_account(token, cfg.ig_username, api_version=cfg.api_version)
        target_account = InstagramAccount(id=str(target["id"]), username=target.get("username"))
    except Exception as exc:
        error_msg = str(exc)

    all_ok = (
        error_msg is None
        and target_account is not None
        and cfg.video_dir.is_dir()
        and cf_resolved is not None
    )

    return SystemCheckResponse(
        ok=all_ok,
        token_configured=token_configured,
        accounts=accounts,
        target_account=target_account,
        video_dir=str(cfg.video_dir),
        video_dir_exists=cfg.video_dir.is_dir(),
        thumb_dir=str(cfg.thumb_dir),
        thumb_dir_exists=cfg.thumb_dir.is_dir(),
        jadwal_file=str(cfg.jadwal_file),
        jadwal_exists=cfg.jadwal_file.is_file(),
        cloudflared_found=cf_resolved is not None,
        cloudflared_path=cf_resolved,
        label_ai=cfg.label_ai,
        error=error_msg,
    )
