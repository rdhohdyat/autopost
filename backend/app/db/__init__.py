"""Database package exposing SQLite WAL engine, sessions, and ORM models."""
from app.db.database import (
    Base,
    configure_database,
    get_active_db_path,
    get_db,
    get_engine,
    get_session_factory,
    init_db,
    session_scope,
)
from app.db.models import AppSetting, PublishAttempt, PublishJob, Video, WatchFolder

__all__ = [
    "AppSetting",
    "Base",
    "PublishAttempt",
    "PublishJob",
    "Video",
    "WatchFolder",
    "configure_database",
    "get_active_db_path",
    "get_db",
    "get_engine",
    "get_session_factory",
    "init_db",
    "session_scope",
]
