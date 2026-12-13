"""SQLite (WAL Mode) engine and SQLAlchemy 2.0 session management."""
from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, Optional

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BACKEND_DIR

DEFAULT_DB_PATH = BACKEND_DIR / "data" / "autopost.db"

_db_lock = threading.RLock()
_engine: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker[Session]] = None
_active_db_path: Optional[Path] = None


class Base(DeclarativeBase):
    """Declarative base for all AutoPost SQLAlchemy ORM models."""


def resolve_db_path(db_path: Optional[Path | str] = None) -> Path:
    """Resolve the active SQLite database path."""
    if db_path is not None:
        return Path(db_path).resolve()
    env_override = os.getenv("AUTOPOST_DB_PATH", "").strip()
    if env_override:
        p = Path(env_override)
        return (p if p.is_absolute() else BACKEND_DIR / p).resolve()
    return DEFAULT_DB_PATH.resolve()


def _attach_sqlite_pragmas(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
        finally:
            cursor.close()


def configure_database(db_path: Optional[Path | str] = None) -> Engine:
    """Configure (or reconfigure) the SQLite engine and session factory."""
    global _engine, _SessionLocal, _active_db_path
    with _db_lock:
        if _engine is not None:
            _engine.dispose()

        resolved = resolve_db_path(db_path)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{resolved.as_posix()}"

        engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30},
            future=True,
        )
        _attach_sqlite_pragmas(engine)

        _engine = engine
        _SessionLocal = sessionmaker(
            bind=engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
        _active_db_path = resolved
        return engine


def get_engine() -> Engine:
    """Return the active SQLAlchemy engine, creating it on first use."""
    with _db_lock:
        if _engine is None:
            return configure_database()
        return _engine


def get_active_db_path() -> Path:
    """Return the filesystem path of the active SQLite database."""
    get_engine()
    assert _active_db_path is not None
    return _active_db_path


def get_session_factory() -> sessionmaker[Session]:
    """Return the configured sessionmaker."""
    with _db_lock:
        if _SessionLocal is None:
            configure_database()
        assert _SessionLocal is not None
        return _SessionLocal


def init_db(db_path: Optional[Path | str] = None) -> Engine:
    """Create all ORM tables if they do not yet exist."""
    if db_path is not None:
        engine = configure_database(db_path)
    else:
        engine = get_engine()

    # Ensure models are imported before create_all
    from app.db import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    return engine


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """Context manager for transactional DB access in services and background workers."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
