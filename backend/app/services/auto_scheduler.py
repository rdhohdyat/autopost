"""Auto-Slot scheduler calculating the next conflict-free daily posting time slot."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.db.database import session_scope
from app.db.models import AppSetting, PublishJob, Video, WatchFolder
from app.schemas import ScheduleItem
from app.services.event_bus import event_bus
from app.services.schedule import LOCKED_STATUSES, _to_schedule_item

TIME_SLOT_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
DEFAULT_SLOTS: Tuple[Tuple[int, int], ...] = ((12, 0), (18, 0))


def parse_time_slots(raw_slots: Optional[str | Sequence[str]]) -> List[Tuple[int, int]]:
    """Parse JSON string or list of 'HH:MM' strings into sorted unique (hour, minute) tuples."""
    items: Iterable[str] = []
    if isinstance(raw_slots, str):
        try:
            parsed = json.loads(raw_slots)
            if isinstance(parsed, list):
                items = [str(x) for x in parsed]
        except ValueError:
            items = []
    elif raw_slots is not None:
        items = [str(x) for x in raw_slots]

    parsed_pairs: List[Tuple[int, int]] = []
    for raw in items:
        s = raw.strip()
        if not TIME_SLOT_RE.match(s):
            continue
        hour, minute = map(int, s.split(":"))
        pair = (hour, minute)
        if pair not in parsed_pairs:
            parsed_pairs.append(pair)

    if not parsed_pairs:
        return list(DEFAULT_SLOTS)
    return sorted(parsed_pairs)


def resolve_slots_for_folder(
    session: Session,
    folder: Optional[WatchFolder] = None,
    override_slots: Optional[Sequence[str]] = None,
) -> List[Tuple[int, int]]:
    """Resolve effective daily time slots (override -> watch folder -> app_settings -> default)."""
    if override_slots:
        return parse_time_slots(override_slots)
    if folder is not None and folder.auto_slots_json:
        return parse_time_slots(folder.auto_slots_json)
    setting = session.get(AppSetting, "default_auto_slots")
    if setting is not None and setting.value:
        return parse_time_slots(setting.value)
    return list(DEFAULT_SLOTS)


def find_next_available_slot(
    session: Session,
    slots: Sequence[Tuple[int, int]],
    now: Optional[datetime] = None,
    min_lead_minutes: int = 5,
    max_days_ahead: int = 365,
) -> datetime:
    """Return the earliest future slot timestamp not already occupied by an active job."""
    effective_slots = sorted(set(slots)) if slots else list(DEFAULT_SLOTS)
    base_now = (now or datetime.now()).replace(second=0, microsecond=0)
    earliest = base_now + timedelta(minutes=max(0, min_lead_minutes))

    occupied_datetimes = session.scalars(
        select(PublishJob.scheduled_at).where(
            PublishJob.scheduled_at.is_not(None),
            PublishJob.scheduled_at >= base_now - timedelta(minutes=1),
            PublishJob.status != "cancelled",
        )
    ).all()
    occupied_keys = {
        (dt.year, dt.month, dt.day, dt.hour, dt.minute)
        for dt in occupied_datetimes
        if dt is not None
    }

    start_date = earliest.date()
    for day_offset in range(max_days_ahead + 1):
        day = start_date + timedelta(days=day_offset)
        for hour, minute in effective_slots:
            candidate = datetime(day.year, day.month, day.day, hour, minute, 0)
            if candidate < earliest:
                continue
            key = (candidate.year, candidate.month, candidate.day, candidate.hour, candidate.minute)
            if key not in occupied_keys:
                return candidate

    raise RuntimeError("Tidak ditemukan slot waktu kosong dalam 365 hari ke depan")


def auto_schedule_job(
    item_id: str,
    override_slots: Optional[Sequence[str]] = None,
    now: Optional[datetime] = None,
) -> Optional[ScheduleItem]:
    """Assign a queued/failed job to the next available daily slot and mark it scheduled."""
    cfg = get_settings()
    with session_scope() as session:
        stmt = (
            select(PublishJob)
            .options(joinedload(PublishJob.video).joinedload(Video.watch_folder))
            .where(PublishJob.id == item_id)
        )
        job = session.scalar(stmt)
        if job is None:
            return None
        if job.status in LOCKED_STATUSES:
            raise ValueError(
                f"Jadwal dengan status '{job.status}' tidak dapat dijadwalkan otomatis"
            )

        folder = job.video.watch_folder if (job.video and job.video.watch_folder) else None
        slots = resolve_slots_for_folder(session, folder=folder, override_slots=override_slots)
        next_dt = find_next_available_slot(session, slots=slots, now=now)

        job.scheduled_at = next_dt
        job.status = "scheduled"
        job.next_retry_at = None
        job.current_stage = None
        job.last_error_code = None
        job.last_error_message = None
        session.flush()
        result = _to_schedule_item(job, cfg)

    event_bus.publish(
        "job_updated",
        {
            "job_id": result.id,
            "status": result.status,
            "scheduled_at": result.scheduled_at,
            "action": "auto_scheduled",
        },
    )
    return result
