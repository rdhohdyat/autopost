"""Automated tests verifying Sprint 2 (AP-05, AP-06, AP-07, AP-08)."""
from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import AppSettings
from app.db.bootstrap import bootstrap_database
from app.db.database import configure_database, get_engine, session_scope
from app.db.models import PublishJob, Video, WatchFolder
from app.main import app
from app.services.ingest import ingest_video_file, scan_watch_folder
from app.services.watcher import FolderWatcherService, StabilityGuard


def _make_settings(tmp_path: Path) -> AppSettings:
    video_dir = tmp_path / "videos"
    thumb_dir = tmp_path / "thumbs"
    video_dir.mkdir(parents=True, exist_ok=True)
    thumb_dir.mkdir(parents=True, exist_ok=True)
    return AppSettings(
        ig_access_token="dummy_token",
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


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "data" / "test_sprint2.db"
    cfg = _make_settings(tmp_path)
    monkeypatch.setenv("AUTOPOST_DB_PATH", str(db_file))
    monkeypatch.setenv("DISABLE_FOLDER_WATCHER", "true")
    monkeypatch.setattr("app.config.get_settings", lambda: cfg)
    monkeypatch.setattr("app.services.schedule.get_settings", lambda: cfg)
    monkeypatch.setattr("app.services.publisher.get_settings", lambda: cfg)
    monkeypatch.setattr("app.services.ingest.get_settings", lambda: cfg)
    monkeypatch.setattr("app.routers.videos.get_settings", lambda: cfg)
    monkeypatch.setattr("app.db.bootstrap.get_settings", lambda: cfg)
    configure_database(db_file)
    bootstrap_database(cfg)
    yield tmp_path, cfg
    get_engine().dispose()


def _wait_until(predicate, timeout_sec: float = 5.0, interval_sec: float = 0.1) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval_sec)
    return False


def test_ap05_watchdog_live_detection_and_startup_reconciliation(isolated_env):
    _, cfg = isolated_env

    # Create a nested thumb dir inside video_dir to confirm exclusion
    nested_thumb = cfg.video_dir / "thumb"
    nested_thumb.mkdir(exist_ok=True)
    with session_scope() as session:
        wf = session.scalar(select(WatchFolder).order_by(WatchFolder.id.asc()))
        assert wf is not None
        wf.thumb_path = str(nested_thumb.resolve())

    # File placed BEFORE watcher starts (simulates render while app was offline)
    (cfg.video_dir / "offline_clip.mp4").write_bytes(b"offline-video-payload-001")
    # Files that must be ignored
    (cfg.video_dir / "in_progress.mp4.tmp").write_bytes(b"temp-bytes")
    (cfg.video_dir / ".hidden.mp4").write_bytes(b"hidden-bytes")
    (nested_thumb / "cover_video.mp4").write_bytes(b"inside-thumb-dir")

    watcher = FolderWatcherService(
        check_interval_sec=0.1,
        required_stable_checks=2,
        reconcile_interval_sec=60.0,
    )
    watcher.start(run_startup_scan=True)
    try:
        # 1. Startup reconciliation picks up offline_clip.mp4
        assert _wait_until(
            lambda: _count_videos() == 1,
            timeout_sec=5.0,
        ), "Startup reconciliation did not detect offline_clip.mp4"

        # 2. Live creation detected by watchdog
        (cfg.video_dir / "live_render.mp4").write_bytes(b"live-video-payload-002")

        # 3. Temp write followed by atomic rename (on_moved) like Premiere/CapCut/FFmpeg
        tmp_render = cfg.video_dir / "export_03.mp4.part"
        tmp_render.write_bytes(b"renamed-video-payload-003")
        tmp_render.rename(cfg.video_dir / "export_03.mp4")

        assert _wait_until(
            lambda: _count_videos() == 3,
            timeout_sec=6.0,
        ), f"Expected 3 videos, found {_count_videos()}"

        with session_scope() as session:
            names = sorted(v.filename for v in session.scalars(select(Video)).all())
            assert names == ["export_03.mp4", "live_render.mp4", "offline_clip.mp4"]
            jobs = session.scalars(select(PublishJob)).all()
            assert len(jobs) == 3
            assert all(j.status == "queued" for j in jobs)
    finally:
        watcher.stop()


def _count_videos() -> int:
    with session_scope() as session:
        return len(session.scalars(select(Video)).all())


def test_ap06_stability_guard_blocks_partial_render_until_complete(tmp_path: Path):
    guard = StabilityGuard(check_interval_sec=0.05, required_stable_checks=3)
    target = tmp_path / "rendering_reel.mp4"

    # Initial empty file created by encoder
    target.write_bytes(b"")
    guard.track(target, watch_folder_id=1)
    assert guard.poll_once() == []

    # Encoder writes chunk 1
    with open(target, "ab") as f:
        f.write(b"A" * 1024)
    assert guard.poll_once() == []

    # Encoder writes chunk 2 (size changed -> stability counter must stay 0)
    with open(target, "ab") as f:
        f.write(b"B" * 2048)
    assert guard.poll_once() == []

    # Now render finishes; file stays stable across 3 consecutive polls
    assert guard.poll_once() == []  # stable_count = 1
    assert guard.poll_once() == []  # stable_count = 2
    ready = guard.poll_once()       # stable_count = 3 -> released!
    assert len(ready) == 1
    assert ready[0] == (target.resolve(), 1)
    assert guard.pending_count() == 0

    # Deleted mid-render file is cleanly pruned
    cancelled = tmp_path / "cancelled.mp4"
    cancelled.write_bytes(b"partial")
    guard.track(cancelled, watch_folder_id=1)
    assert guard.pending_count() == 1
    cancelled.unlink()
    assert guard.poll_once() == []
    assert guard.pending_count() == 0


def test_ap07_filename_deduplication_auto_match_and_missing_reconcile(isolated_env):
    _, cfg = isolated_env
    with session_scope() as session:
        wf = session.scalar(select(WatchFolder).order_by(WatchFolder.id.asc()))
        assert wf is not None
        folder_id = wf.id

    payload = b"unique-mp4-binary-stream-content-xyz-999"
    ori = cfg.video_dir / "fakta_kucing.mp4"
    ori.write_bytes(payload)
    (cfg.video_dir / "fakta_kucing.txt").write_text("Tahukah kamu? #kucing", encoding="utf-8")
    (cfg.thumb_dir / "fakta_kucing.jpg").write_bytes(b"\xff\xd8\xff\xe0dummy-jpeg")

    res1 = ingest_video_file(ori, watch_folder_id=folder_id)
    assert res1.outcome == "ingested"
    assert res1.video_id is not None
    assert res1.job_id is not None

    # Fast-skip on unchanged path/size/mtime
    res_skip = ingest_video_file(ori, watch_folder_id=folder_id)
    assert res_skip.outcome == "skipped"

    # Same FILE NAME in another subfolder -> duplicate (identity is the file name).
    sub = cfg.video_dir / "batch2"
    sub.mkdir()
    same_name = sub / "fakta_kucing.mp4"
    same_name.write_bytes(b"different-bytes-but-same-name")
    res_dup = ingest_video_file(same_name, watch_folder_id=folder_id)
    assert res_dup.outcome == "duplicate"

    # Copy under a DIFFERENT name (identical content) -> new video with its own thumbnail.
    dup_copy = sub / "fakta_kucing_FINAL_v2.mp4"
    dup_copy.write_bytes(payload)
    (cfg.thumb_dir / "fakta_kucing_FINAL_v2.png").write_bytes(b"\x89PNG\r\n\x1a\nv2-cover")
    res_copy = ingest_video_file(dup_copy, watch_folder_id=folder_id)
    assert res_copy.outcome == "ingested"

    with session_scope() as session:
        jobs = {j.file_ref: j for j in session.scalars(select(PublishJob)).all()}
        assert len(jobs) == 2
        ori_job = jobs["fakta_kucing.mp4"]
        assert ori_job.caption == "Tahukah kamu? #kucing"
        assert ori_job.cover_value == "fakta_kucing.jpg"
        assert ori_job.status == "queued"
        assert jobs["batch2/fakta_kucing_FINAL_v2.mp4"].cover_value == "fakta_kucing_FINAL_v2.png"
        copy_vid = session.get(Video, res_copy.video_id)
        assert copy_vid is not None and copy_vid.content_hash is None  # hash already taken

    same_name.unlink()
    # Remove original file and remove duplicate copy -> reconciliation marks video missing
    ori.unlink()
    dup_copy.unlink()
    summary = scan_watch_folder(folder_id)
    assert summary.missing_marked == 2

    with session_scope() as session:
        vid = session.get(Video, res1.video_id)
        assert vid is not None
        assert vid.status == "missing"


def test_ap08_watch_folders_inbox_range_stream_cover_and_ignore_api(isolated_env):
    tmp_path, _ = isolated_env

    extra_dir = tmp_path / "render_project_b"
    extra_dir.mkdir()
    video_bytes = bytes(range(256)) * 8  # 2048 bytes deterministic payload
    (extra_dir / "reel_stream.mp4").write_bytes(video_bytes)
    (extra_dir / "reel_stream.txt").write_text("Caption dari folder B", encoding="utf-8")
    (extra_dir / "reel_stream.png").write_bytes(b"\x89PNG\r\n\x1a\ncover-data")

    outside_file = tmp_path / "secret_outside.mp4"
    outside_file.write_bytes(b"do-not-serve-me")

    with TestClient(app) as client:
        # 1. Validate path endpoint
        val_ok = client.post("/api/watch-folders/validate-path", json={"path": str(extra_dir)})
        assert val_ok.status_code == 200
        assert val_ok.json()["exists"] is True
        assert val_ok.json()["video_count"] == 1

        val_bad = client.post(
            "/api/watch-folders/validate-path",
            json={"path": str(tmp_path / "tidak_ada_xyz")},
        )
        assert val_bad.status_code == 200
        assert val_bad.json()["exists"] is False

        # 2. Create watch folder (triggers initial scan automatically)
        created = client.post(
            "/api/watch-folders",
            json={
                "name": "Project B Render",
                "folder_path": str(extra_dir),
                "recursive": True,
                "is_active": True,
                "schedule_mode": "manual",
                "auto_slots": ["09:00", "19:30"],
                "scan_now": True,
            },
        )
        assert created.status_code == 201
        wf_data = created.json()
        assert wf_data["video_count"] == 1
        assert wf_data["queued_count"] == 1
        wf_id = wf_data["id"]

        # 3. List watch folders
        wf_list = client.get("/api/watch-folders")
        assert wf_list.status_code == 200
        assert len(wf_list.json()["items"]) == 2

        # 4. Check Video Inbox
        inbox = client.get("/api/videos/inbox")
        assert inbox.status_code == 200
        inbox_data = inbox.json()
        assert inbox_data["total"] == 1
        item = inbox_data["items"][0]
        assert item["filename"] == "reel_stream.mp4"
        assert item["caption"] == "Caption dari folder B"
        assert item["watch_folder_name"] == "Project B Render"
        assert item["cover_url"] == f"/api/videos/{item['video_id']}/cover"
        vid_id = item["video_id"]

        # 5. HTTP Range streaming (206 Partial Content)
        r_partial = client.get(
            f"/api/videos/{vid_id}/stream",
            headers={"Range": "bytes=0-99"},
        )
        assert r_partial.status_code == 206
        assert r_partial.headers["accept-ranges"] == "bytes"
        assert r_partial.headers["content-range"] == "bytes 0-99/2048"
        assert len(r_partial.content) == 100
        assert r_partial.content == video_bytes[:100]

        # Full stream (200 OK)
        r_full = client.get(f"/api/videos/{vid_id}/stream")
        assert r_full.status_code == 200
        assert r_full.content == video_bytes

        # Invalid Range -> 416
        r_invalid = client.get(
            f"/api/videos/{vid_id}/stream",
            headers={"Range": "bytes=99999-100000"},
        )
        assert r_invalid.status_code == 416

        # 6. Cover endpoint
        r_cover = client.get(f"/api/videos/{vid_id}/cover")
        assert r_cover.status_code == 200
        assert r_cover.content.startswith(b"\x89PNG")

        # 7. Path traversal / outside-watch-folder guard -> 403 Forbidden
        with session_scope() as session:
            tampered = Video(
                source_path=str(outside_file.resolve()),
                filename="secret_outside.mp4",
                status="ready",
            )
            session.add(tampered)
            session.flush()
            tampered_id = tampered.id

        r_forbidden = client.get(f"/api/videos/{tampered_id}/stream")
        assert r_forbidden.status_code == 403

        # 8. Ignore video -> leaves inbox and stays ignored on subsequent manual scan
        r_ignore = client.post(f"/api/videos/{vid_id}/ignore")
        assert r_ignore.status_code == 200
        assert client.get("/api/videos/inbox").json()["total"] == 0

        r_rescan = client.post(f"/api/watch-folders/{wf_id}/scan")
        assert r_rescan.status_code == 200
        assert r_rescan.json()["ingested"] == 0
        assert r_rescan.json()["ignored"] == 1
        assert client.get("/api/videos/inbox").json()["total"] == 0

        # 9. Update & Delete watch folder
        r_upd = client.put(f"/api/watch-folders/{wf_id}", json={"is_active": False})
        assert r_upd.status_code == 200
        assert r_upd.json()["is_active"] is False

        r_del = client.delete(f"/api/watch-folders/{wf_id}")
        assert r_del.status_code == 200
