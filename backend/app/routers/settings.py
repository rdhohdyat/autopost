"""Settings read/update endpoints backed by config.env."""
from __future__ import annotations

from fastapi import APIRouter

from app.config import get_settings, load_raw_env, mask_token, update_config_env
from app.db.database import session_scope
from app.schemas import SettingsResponse, SettingsUpdateRequest
from app.services.app_settings import get_default_max_retries, set_app_setting

router = APIRouter(prefix="/settings", tags=["Settings"])


def _build_settings_response() -> SettingsResponse:
    cfg = get_settings()
    raw = load_raw_env()
    with session_scope() as session:
        max_retries = get_default_max_retries(session)
    token_configured = bool(
        cfg.ig_access_token and cfg.ig_access_token != "tempel_token_di_sini"
    )
    return SettingsResponse(
        token_configured=token_configured,
        ig_access_token_masked=mask_token(cfg.ig_access_token),
        ig_username=cfg.ig_username,
        video_dir=raw.get("VIDEO_DIR", str(cfg.video_dir)),
        thumb_dir=raw.get("THUMB_DIR", str(cfg.thumb_dir)),
        jadwal_file=raw.get("JADWAL_FILE", cfg.jadwal_file.name),
        interval_menit=cfg.interval_menit,
        label_ai=cfg.label_ai,
        api_version=cfg.api_version,
        tunnel_port=cfg.tunnel_port,
        cloudflared_path=cfg.cloudflared_path,
        max_retries=max_retries,
    )


@router.get("", response_model=SettingsResponse)
def get_app_settings():
    return _build_settings_response()


@router.put("", response_model=SettingsResponse)
def update_app_settings(payload: SettingsUpdateRequest):
    updates: dict[str, str] = {}

    if payload.ig_access_token is not None:
        tok = payload.ig_access_token.strip()
        if tok and "..." not in tok:
            updates["IG_ACCESS_TOKEN"] = tok
    if payload.ig_username is not None:
        updates["IG_USERNAME"] = payload.ig_username.strip().lstrip("@")
    if payload.video_dir is not None:
        updates["VIDEO_DIR"] = payload.video_dir.strip()
    if payload.thumb_dir is not None:
        updates["THUMB_DIR"] = payload.thumb_dir.strip()
    if payload.jadwal_file is not None:
        updates["JADWAL_FILE"] = payload.jadwal_file.strip()
    if payload.interval_menit is not None:
        updates["INTERVAL_MENIT"] = str(payload.interval_menit)
    if payload.label_ai is not None:
        updates["LABEL_AI"] = "true" if payload.label_ai else "false"
    if payload.api_version is not None:
        updates["API_VERSION"] = payload.api_version.strip()
    if payload.tunnel_port is not None:
        updates["PORT"] = str(payload.tunnel_port)
    if payload.cloudflared_path is not None:
        updates["CLOUDFLARED_PATH"] = payload.cloudflared_path.strip()

    if updates:
        update_config_env(updates)

    if payload.max_retries is not None:
        with session_scope() as session:
            set_app_setting(session, "default_max_retries", str(payload.max_retries))

    return _build_settings_response()
