"""Automated tests verifying Sprint 3 (AP-09, AP-10, AP-11, AP-12, AP-13)."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import List

import pytest
import requests
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import AppSettings
from app.db.bootstrap import bootstrap_database
from app.db.database import configure_database, get_engine, session_scope
from app.db.models import PublishAttempt, PublishJob, WatchFolder
from app.main import app
from app.services.auto_scheduler import find_next_available_slot
from app.services.event_bus import EventBus, event_bus
from app.services.ingest import ingest_video_file
from app.services.instagram import InstagramApiError
from app.services.publisher import (
    AutopostPublisher,
    classify_error,
    compute_backoff_minutes,
    recover_stale_jobs,
)


def _make_settings(tmp_path: Path) -> AppSettings:
    video_dir = tmp_path / "videos"
    thumb_dir = tmp_path / "thumbs"
    video_dir.mkdir(parents=True, exist_ok=True)
    thumb_dir.mkdir(parents=True, exist_ok=True)
    return AppSettings(
        ig_access_token="valid_test_token",
        ig_username="demo_account",
        video_dir=video_dir,
        thumb_dir=thumb_dir,
        jadwal_file=tmp_path / "jadwal.csv",
        interval_menit=10,
        label_ai=False,
        api_version="v26.0",
        tunnel_port=8765,
        cloudflared_path="cloudflared",
        riwayat_file=tmp_path / "riwayat_posting.txt",
        log_file=tmp_path / "autopost.log",
        lock_file=tmp_path / ".autopost.lock",
    )


class _DummyTunnel:
    def __init__(self, video_dir, thumb_dir, port, cloudflared_path, extra_roots=None):
        self.url = "https://dummy.trycloudflare.com"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def resolve_public_url(self, file_path: Path) -> str:
        return f"{self.url}/v/{file_path.name}"

    def tunggu_siap(self, url: str, detik: int = 90) -> None:
        return None


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "data" / "test_sprint3.db"
    cfg = _make_settings(tmp_path)
    monkeypatch.setenv("AUTOPOST_DB_PATH", str(db_file))
    monkeypatch.setenv("DISABLE_FOLDER_WATCHER", "true")
    monkeypatch.setattr("app.config.get_settings", lambda: cfg)
    monkeypatch.setattr("app.services.schedule.get_settings", lambda: cfg)
    monkeypatch.setattr("app.services.publisher.get_settings", lambda: cfg)
    monkeypatch.setattr("app.services.auto_scheduler.get_settings", lambda: cfg)
    monkeypatch.setattr("app.services.ingest.get_settings", lambda: cfg)
    monkeypatch.setattr("app.db.bootstrap.get_settings", lambda: cfg)
    configure_database(db_file)
    bootstrap_database(cfg)
    event_bus.reset()
    yield tmp_path, cfg
    event_bus.reset()
    get_engine().dispose()


def test_ap09_serial_publisher_state_machine_and_container_persistence(
    isolated_env, monkeypatch: pytest.MonkeyPatch
):
    _, cfg = isolated_env
    (cfg.video_dir / "first.mp4").write_bytes(b"video-first")
    (cfg.video_dir / "second.mp4").write_bytes(b"video-second")

    now = datetime.now()
    with session_scope() as session:
        session.add(
            PublishJob(
                id="job_late",
                file_ref="second.mp4",
                caption="Second FIFO",
                scheduled_at=now - timedelta(minutes=2),
                status="scheduled",
            )
        )
        session.add(
            PublishJob(
                id="job_early",
                file_ref="first.mp4",
                caption="First FIFO",
                scheduled_at=now - timedelta(minutes=10),
                status="scheduled",
            )
        )

    observed_order: List[str] = []
    observed_processing_status: List[str] = []

    def fake_posting_reel(
        token,
        ig_id,
        video_url,
        caption,
        api_version="v26.0",
        cover_url=None,
        thumb_offset_ms=None,
        label_ai=False,
        on_status=None,
        on_container_created=None,
    ):
        observed_order.append(caption)
        cid = f"cid_{len(observed_order)}"
        if on_container_created:
            on_container_created(cid)
        # Verify DB immediately persisted status='processing' and external_container_id
        with session_scope() as s:
            job_id = "job_early" if len(observed_order) == 1 else "job_late"
            j = s.get(PublishJob, job_id)
            assert j is not None
            observed_processing_status.append(f"{j.status}:{j.external_container_id}")
        if on_status:
            on_status("Mempublikasikan Reels ke Instagram...")
        return f"media_{len(observed_order)}"

    monkeypatch.setattr("app.services.publisher.Terowongan", _DummyTunnel)
    monkeypatch.setattr(
        "app.services.publisher.get_target_account",
        lambda token, user, api_version: {"id": "ig_123", "username": "demo_account"},
    )
    monkeypatch.setattr("app.services.publisher.posting_reel", fake_posting_reel)

    worker = AutopostPublisher(poll_seconds=1.0)
    worker.execute_due_sync()

    assert observed_order == ["First FIFO", "Second FIFO"]
    assert observed_processing_status == ["processing:cid_1", "processing:cid_2"]

    with session_scope() as session:
        j1 = session.get(PublishJob, "job_early")
        j2 = session.get(PublishJob, "job_late")
        assert j1 is not None and j1.status == "posted" and j1.external_media_id == "media_1"
        assert j1.external_container_id == "cid_1" and j1.published_at is not None
        assert len(j1.attempts) == 1 and j1.attempts[0].status == "posted"
        assert j2 is not None and j2.status == "posted" and j2.external_media_id == "media_2"


def test_ap10_error_classifier_exponential_backoff_and_permanent_stop(
    isolated_env, monkeypatch: pytest.MonkeyPatch
):
    _, cfg = isolated_env

    # Unit checks for classifier & backoff curve
    assert classify_error(requests.ConnectionError("net down"))[0] == "transient"
    assert classify_error(TimeoutError("timeout"))[0] == "transient"
    assert classify_error(InstagramApiError("rate limit", code=4, http_status=429))[0] == "transient"
    assert classify_error(InstagramApiError("server error", http_status=503))[0] == "transient"
    assert classify_error(InstagramApiError("token expired", code=190, http_status=401)) == (
        "permanent",
        "IG_190",
    )
    assert classify_error(FileNotFoundError("missing.mp4")) == ("permanent", "FILE_NOT_FOUND")
    assert [compute_backoff_minutes(1), compute_backoff_minutes(2), compute_backoff_minutes(3)] == [
        2,
        10,
        30,
    ]

    # Integration test: transient backoff across 3 attempts -> retry_wait -> retry_wait -> failed
    (cfg.video_dir / "transient.mp4").write_bytes(b"video-transient")
    now = datetime.now()
    with session_scope() as session:
        session.add(
            PublishJob(
                id="job_trans",
                file_ref="transient.mp4",
                scheduled_at=now - timedelta(minutes=1),
                status="scheduled",
                max_retries=3,
            )
        )
        session.add(
            PublishJob(
                id="job_perm",
                file_ref="does_not_exist.mp4",
                scheduled_at=now - timedelta(minutes=1),
                status="scheduled",
                max_retries=3,
            )
        )

    monkeypatch.setattr("app.services.publisher.Terowongan", _DummyTunnel)
    monkeypatch.setattr(
        "app.services.publisher.get_target_account",
        lambda token, user, api_version: {"id": "ig_123", "username": "demo_account"},
    )

    def fail_transient(**kwargs):
        raise requests.ConnectionError("Koneksi internet terputus")

    monkeypatch.setattr("app.services.publisher.posting_reel", fail_transient)

    worker = AutopostPublisher()

    # Attempt 1
    worker.execute_single_sync("job_trans")
    with session_scope() as session:
        j = session.get(PublishJob, "job_trans")
        assert j is not None
        assert j.status == "retry_wait"
        assert j.attempt_count == 1
        assert j.next_retry_at is not None
        delta1 = (j.next_retry_at - datetime.now()).total_seconds()
        assert 60 <= delta1 <= 130  # ~2 minutes
        # Force due for attempt 2
        j.next_retry_at = datetime.now() - timedelta(seconds=5)

    # Attempt 2 via execute_due_sync
    worker.execute_single_sync("job_trans")
    with session_scope() as session:
        j = session.get(PublishJob, "job_trans")
        assert j is not None
        assert j.status == "retry_wait"
        assert j.attempt_count == 2
        assert j.next_retry_at is not None
        delta2 = (j.next_retry_at - datetime.now()).total_seconds()
        assert 540 <= delta2 <= 610  # ~10 minutes

    # Attempt 3 (reaches max_retries=3 -> permanent stop in 'failed')
    worker.execute_single_sync("job_trans")
    with session_scope() as session:
        j = session.get(PublishJob, "job_trans")
        assert j is not None
        assert j.status == "failed"
        assert j.attempt_count == 3
        assert j.next_retry_at is None
        attempts = session.scalars(
            select(PublishAttempt).where(PublishAttempt.job_id == "job_trans")
        ).all()
        assert len(attempts) == 3
        assert all(a.error_category == "transient" for a in attempts)

    # Permanent error (missing file) stops immediately on attempt 1 without retry_wait
    worker.execute_single_sync("job_perm")
    with session_scope() as session:
        jp = session.get(PublishJob, "job_perm")
        assert jp is not None
        assert jp.status == "failed"
        assert jp.attempt_count == 1
        assert jp.next_retry_at is None
        assert jp.last_error_code == "FILE_NOT_FOUND"
        assert len(jp.attempts) == 1
        assert jp.attempts[0].error_category == "permanent"


def test_ap11_crash_recovery_handles_stale_uploading_and_processing_jobs(
    isolated_env, monkeypatch: pytest.MonkeyPatch
):
    _, cfg = isolated_env

    with session_scope() as session:
        # 1. Crashed mid-upload before container created
        session.add(
            PublishJob(
                id="stale_up",
                file_ref="a.mp4",
                status="uploading",
                current_stage="Membuka tunnel...",
                attempt_count=1,
            )
        )
        session.flush()
        session.add(PublishAttempt(job_id="stale_up", attempt_no=1, status="running"))

        # 2. Crashed after container created; Meta reports PUBLISHED (prevent double post!)
        session.add(
            PublishJob(
                id="stale_pub",
                file_ref="b.mp4",
                status="processing",
                external_container_id="cid_already_published",
                attempt_count=1,
            )
        )
        session.flush()
        session.add(PublishAttempt(job_id="stale_pub", attempt_no=1, status="running"))

        # 3. Crashed after container created; Meta reports EXPIRED
        session.add(
            PublishJob(
                id="stale_exp",
                file_ref="c.mp4",
                status="processing",
                external_container_id="cid_expired",
                attempt_count=1,
            )
        )

    def fake_container_status(token, container_id, api_version="v26.0"):
        if container_id == "cid_already_published":
            return {"status_code": "PUBLISHED"}
        return {"status_code": "EXPIRED"}

    monkeypatch.setattr("app.services.publisher.get_container_status", fake_container_status)

    recovered = recover_stale_jobs(cfg)
    assert len(recovered) == 3

    with session_scope() as session:
        j_up = session.get(PublishJob, "stale_up")
        assert j_up is not None and j_up.status == "failed"
        assert j_up.last_error_code == "CRASH_RECOVERY"
        assert j_up.attempts[0].status == "failed" and j_up.attempts[0].finished_at is not None

        j_pub = session.get(PublishJob, "stale_pub")
        assert j_pub is not None and j_pub.status == "posted"
        assert j_pub.published_at is not None
        assert j_pub.attempts[0].status == "posted"

        j_exp = session.get(PublishJob, "stale_exp")
        assert j_exp is not None and j_exp.status == "failed"
        assert j_exp.last_error_code == "CONTAINER_EXPIRED"


def test_ap12_auto_slot_scheduler_ingest_and_api_no_overlap(isolated_env):
    _, cfg = isolated_env

    # Configure default watch folder with auto_slot mode ["12:00", "18:00"]
    with session_scope() as session:
        wf = session.scalar(select(WatchFolder).order_by(WatchFolder.id.asc()))
        assert wf is not None
        wf.schedule_mode = "auto_slot"
        wf.auto_slots_json = json.dumps(["12:00", "18:00"])
        wf_id = wf.id

    # Ingest 3 distinct videos -> must receive 3 distinct sequential slots without overlap
    job_ids: List[str] = []
    for idx in range(1, 4):
        p = cfg.video_dir / f"auto_vid_{idx}.mp4"
        p.write_bytes(f"unique-payload-{idx}".encode("utf-8"))
        res = ingest_video_file(p, watch_folder_id=wf_id)
        assert res.outcome == "ingested"
        assert res.job_id is not None
        job_ids.append(res.job_id)

    with session_scope() as session:
        slots_assigned = []
        for jid in job_ids:
            j = session.get(PublishJob, jid)
            assert j is not None
            assert j.status == "scheduled"
            assert j.scheduled_at is not None
            assert (j.scheduled_at.hour, j.scheduled_at.minute) in ((12, 0), (18, 0))
            slots_assigned.append(j.scheduled_at)

        # Strictly increasing, zero collisions
        assert len(set(slots_assigned)) == 3
        assert slots_assigned == sorted(slots_assigned)

    # Also test manual 1-click POST /api/jobs/{id}/auto-schedule from Inbox
    with TestClient(app) as client:
        created = client.post("/api/jobs", json={"file": "manual_inbox.mp4", "caption": "Auto me"})
        assert created.status_code == 201
        jid4 = created.json()["id"]
        assert created.json()["status"] == "queued"

        auto_resp = client.post(f"/api/jobs/{jid4}/auto-schedule")
        assert auto_resp.status_code == 200
        data = auto_resp.json()
        assert data["status"] == "scheduled"
        dt4 = datetime.fromisoformat(data["scheduled_at"])
        assert dt4 not in slots_assigned
        assert dt4 > slots_assigned[-1]


def test_ap13_sse_event_bus_live_delivery_and_clean_shutdown(isolated_env):
    # 1. Direct EventBus cross-thread delivery test (< 1s)
    async def _run_bus_check():
        bus = EventBus()
        q = bus.subscribe()

        def _sync_worker():
            time.sleep(0.05)
            bus.publish("video_detected", {"filename": "fresh.mp4", "job_id": "abc12345"})

        t = threading.Thread(target=_sync_worker)
        t.start()
        evt = await asyncio.wait_for(q.get(), timeout=1.0)
        t.join(timeout=1.0)
        assert evt is not None
        assert evt.event == "video_detected"
        assert "fresh.mp4" in evt.to_sse()

        # Shutdown unblocks subscribers immediately
        bus.shutdown()
        sentinel = await asyncio.wait_for(q.get(), timeout=1.0)
        assert sentinel is None
        bus.unsubscribe(q)

    asyncio.run(_run_bus_check())

    # 2. HTTP /api/events streaming + graceful close on shutdown
    with TestClient(app) as client:
        received_lines: List[str] = []

        def _publish_and_close():
            deadline = time.monotonic() + 2.0
            while event_bus.subscriber_count() == 0 and time.monotonic() < deadline:
                time.sleep(0.02)
            event_bus.publish("job_updated", {"job_id": "sse0001", "status": "uploading"})
            time.sleep(0.05)
            event_bus.shutdown()

        trigger = threading.Thread(target=_publish_and_close, daemon=True)
        trigger.start()

        with client.stream("GET", "/api/events?heartbeat_sec=5") as resp:
            assert resp.status_code == 200
            assert "text/event-stream" in resp.headers["content-type"]
            for line in resp.iter_lines():
                if line:
                    received_lines.append(line)

        trigger.join(timeout=2.0)
        joined = "\n".join(received_lines)
        assert "event: connected" in joined
        assert "event: job_updated" in joined
        assert "sse0001" in joined
