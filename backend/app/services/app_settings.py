"""Helpers for operational key-value settings stored in the SQLite ``app_settings`` table."""
from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from app.db.models import AppSetting

DEFAULT_MAX_RETRIES = 3
MAX_RETRIES_LIMIT = 10


def get_app_setting(session: Session, key: str, default: str = "") -> str:
    row = session.get(AppSetting, key)
    if row is None or row.value is None or row.value == "":
        return default
    return row.value


def set_app_setting(session: Session, key: str, value: str) -> None:
    row = session.get(AppSetting, key)
    if row is None:
        session.add(AppSetting(key=key, value=value))
    else:
        row.value = value


def get_default_max_retries(session: Session) -> int:
    """Max retry policy applied to newly created publish jobs (0..MAX_RETRIES_LIMIT)."""
    raw: Optional[str] = get_app_setting(session, "default_max_retries", str(DEFAULT_MAX_RETRIES))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_MAX_RETRIES
    return max(0, min(MAX_RETRIES_LIMIT, value))
