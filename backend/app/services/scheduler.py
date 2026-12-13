"""Backward-compatible re-export of the DB-backed serial publisher worker."""
from __future__ import annotations

from app.services.publisher import AutopostPublisher as AutopostScheduler
from app.services.publisher import (
    RETRY_BACKOFF_MINUTES,
    classify_error,
    compute_backoff_minutes,
    recover_stale_jobs,
    scheduler,
)

__all__ = [
    "AutopostScheduler",
    "RETRY_BACKOFF_MINUTES",
    "classify_error",
    "compute_backoff_minutes",
    "recover_stale_jobs",
    "scheduler",
]
