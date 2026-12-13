"""Automated tests verifying Sprint 1 (AP-01, AP-02, AP-03, AP-04)."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.config import AppSettings
from app.db.bootstrap import bootstrap_database
from app.db.database import configure_database, get_engine, init_db, session_scope
from app.db.models import AppSetting, PublishAttempt, PublishJob, Video, WatchFolder
from app.main import app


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
    db_file = tmp_path / "data" / "test_autopost.db"
    cfg = _make_settings(tmp_path)
    monkeypatch.setenv("AUTOPOST_DB_PATH", str(db_file))
    monkeypatch.setenv("DISABLE_FOLDER_WATCHER", "true")
    monkeypatch.setattr("app.config.get_settings", lambda: cfg)
    monkeypatch.setattr("app.services.schedule.get_settings", lambda: cfg)
    monkeypatch.setattr("app.services.scheduler.get_settings", lambda: cfg)
    monkeypatch.setattr("app.db.bootstrap.get_settings", lambda: cfg)
    configure_database(db_file)
    yield db_file, cfg
    get_engine().dispose()


def test_ap01_sqlite_wal_pragmas_and_concurrent_access(isolated_env):
    db_file, _ = isolated_env
    init_db(db_file)

    assert db_file.is_file()
    with get_engine().connect() as conn:
        journal = conn.execute(text("PRAGMA journal_mode;")).scalar()
        fk = conn.execute(text("PRAGMA foreign_keys;")).scalar()
        timeout = conn.execute(text("PRAGMA busy_timeout;")).scalar()

    assert str(journal).lower() == "wal"
    assert fk == 1
    assert timeout == 5000

    # Concurrent read/write stress test across threads
    errors: list[Exception] = []
    barrier = threading.Barrier(8)

    def worker(idx: int) -> None:
        try:
            barrier.wait()
            with session_scope() as session:
                session.add(
                    PublishJob(
                        id=f"job{idx:04d}",
                        file_ref=f"clip_{idx}.mp4",
                        caption=f"Caption {idx}",
                        scheduled_at=datetime(2026, 12, 20, 12, idx % 60),
                        status="scheduled",
                    )
                )
            with session_scope() as session:
                _ = session.scalars(select(PublishJob)).all()
        except Exception as exc:
            errors.append(exc)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(worker, range(8)))

    assert errors == []
    with session_scope() as session:
        assert len(session.scalars(select(PublishJob)).all()) == 8


def test_ap02_five_tables_constraints_and_cascade(isolated_env):
    db_file, _ = isolated_env
    init_db(db_file)

    inspector = inspect(get_engine())
    tables = set(inspector.get_table_names())
    assert tables == {
        "watch_folders",
        "videos",
        "publish_jobs",
        "publish_attempts",
        "app_settings",
    }

    indexes = {idx["name"] for idx in inspector.get_indexes("publish_jobs")}
    assert "ix_publish_jobs_status_scheduled_at" in indexes

    # Unique content_hash constraint
    with session_scope() as session:
        session.add(Video(source_path="/a/v1.mp4", filename="v1.mp4", content_hash="abc123"))

    with pytest.raises(IntegrityError):
        with session_scope() as session:
            session.add(Video(source_path="/a/v2.mp4", filename="v2.mp4", content_hash="abc123"))

    # Cascade delete from PublishJob -> PublishAttempt
    with session_scope() as session:
        job = PublishJob(id="casc0001", file_ref="v1.mp4", status="failed")
        session.add(job)
        session.flush()
        session.add(PublishAttempt(job_id="casc0001", attempt_no=1, status="failed", error_message="err"))

    with session_scope() as session:
        job = session.get(PublishJob, "casc0001")
        assert job is not None
        session.delete(job)

    with session_scope() as session:
        remaining = session.scalars(
            select(PublishAttempt).where(PublishAttempt.job_id == "casc0001")
        ).all()
        assert remaining == []


def test_ap03_idempotent_one_time_csv_migration(isolated_env):
    _, cfg = isolated_env

    # Create one existing video + sidecar txt + thumbnail
    sample_vid = cfg.video_dir / "dendam-gagak.mp4"
    sample_vid.write_bytes(b"fake-mp4-content-123456")
    (cfg.video_dir / "dendam-gagak.txt").write_text("Sidecar caption", encoding="utf-8")
    (cfg.thumb_dir / "gagak-thumbnail.png").write_bytes(b"png")

    cfg.jadwal_file.write_text(
        'file,caption,waktu,cover,status,keterangan,id\n'
        'dendam-gagak.mp4,"Baris 1\n\nBaris 2 #tag",2026-12-09 15:00,gagak-thumbnail.png,posted,2026-12-09 15:04 media_id 18223160053359973,884f9f61\n'
        'upcoming.mp4,"Siap tayang",2026-12-20 18:00,,pending,,pend0001\n'
        'broken.mp4,"Gagal dulu",2026-12-10 10:00,,gagal,Token expired,fail0001\n',
        encoding="utf-8-sig",
    )
    cfg.riwayat_file.write_text(
        "dendam-gagak.mp4|2026-12-09 15:00\t2026-12-09 15:04 media_id 18223160053359973\n"
        "old-history.mp4|2026-11-01 12:00\t2026-11-01 12:05 media_id 999888777\n",
        encoding="utf-8",
    )

    first = bootstrap_database(cfg)
    assert first.watch_folder_created is True
    assert first.migration_executed is True
    assert first.jobs_migrated == 3
    assert first.history_only_migrated == 1
    assert (cfg.jadwal_file.with_suffix(".csv.bak")).is_file()

    # Running again must be a strict no-op (no duplicates)
    second = bootstrap_database(cfg)
    assert second.watch_folder_created is False
    assert second.migration_executed is False
    assert second.jobs_migrated == 0

    with session_scope() as session:
        folders = session.scalars(select(WatchFolder)).all()
        assert len(folders) == 1
        assert folders[0].folder_path == str(cfg.video_dir.resolve())

        migrated = session.get(PublishJob, "884f9f61")
        assert migrated is not None
        assert migrated.status == "posted"
        assert migrated.external_media_id == "18223160053359973"
        assert "Baris 1" in migrated.caption and "Baris 2" in migrated.caption
        assert migrated.video is not None
        assert migrated.video.content_hash is not None
        assert migrated.video.status == "ready"
        assert len(migrated.attempts) == 1

        pending_job = session.get(PublishJob, "pend0001")
        assert pending_job is not None
        assert pending_job.status == "scheduled"

        failed_job = session.get(PublishJob, "fail0001")
        assert failed_job is not None
        assert failed_job.status == "failed"
        assert failed_job.last_error_message == "Token expired"

        all_jobs = session.scalars(select(PublishJob)).all()
        assert len(all_jobs) == 4
        assert session.get(AppSetting, "csv_migrated_at") is not None


def test_ap04_jobs_crud_calendar_range_and_reschedule_api(isolated_env):
    _, cfg = isolated_env
    (cfg.video_dir / "reel_a.mp4").write_bytes(b"video-a")
    (cfg.video_dir / "reel_b.mp4").write_bytes(b"video-b")

    with TestClient(app) as client:
        # Health reports WAL
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["journal_mode"].lower() == "wal"

        # Create scheduled job in Dec 2026
        r1 = client.post(
            "/api/jobs",
            json={
                "file": "reel_a.mp4",
                "caption": "Konten Desember",
                "waktu": "2026-12-15 18:00",
                "cover": "2.5",
            },
        )
        assert r1.status_code == 201
        job_a = r1.json()
        assert job_a["status"] == "scheduled"
        assert job_a["video_exists"] is True
        assert job_a["scheduled_at"] == "2026-12-15T18:00:00"

        # Create queued (unscheduled) job for Inbox
        r2 = client.post(
            "/api/jobs",
            json={"file": "reel_b.mp4", "caption": "Masuk inbox dulu"},
        )
        assert r2.status_code == 201
        job_b = r2.json()
        assert job_b["status"] == "queued"
        assert job_b["scheduled_at"] is None

        # Calendar range query (ISO with offset, like FullCalendar)
        cal = client.get(
            "/api/calendar",
            params={"start": "2026-12-01T00:00:00+07:00", "end": "2026-12-31T23:59:59+07:00"},
        )
        assert cal.status_code == 200
        cal_data = cal.json()
        assert len(cal_data["items"]) == 1
        assert cal_data["items"][0]["id"] == job_a["id"]
        assert cal_data["stats"]["scheduled"] == 1

        # Drag-and-drop reschedule queued job_b onto calendar
        resched = client.patch(
            f"/api/jobs/{job_b['id']}/reschedule",
            json={"scheduled_at": "2026-12-18T12:00:00"},
        )
        assert resched.status_code == 200
        assert resched.json()["status"] == "scheduled"
        assert resched.json()["waktu"] == "2026-12-18 12:00"

        # Now December calendar has 2 jobs
        cal2 = client.get("/api/calendar", params={"start": "2026-12-01", "end": "2026-12-31"})
        assert cal2.status_code == 200
        assert len(cal2.json()["items"]) == 2

        # Unschedule job_b back to Inbox
        unsched = client.post(f"/api/jobs/{job_b['id']}/unschedule")
        assert unsched.status_code == 200
        assert unsched.json()["status"] == "queued"
        assert unsched.json()["scheduled_at"] is None

        # Mark job_a as posted -> reschedule must be blocked (400)
        upd = client.put(f"/api/jobs/{job_a['id']}", json={"status": "posted"})
        assert upd.status_code == 200
        locked = client.patch(
            f"/api/jobs/{job_a['id']}/reschedule",
            json={"scheduled_at": "2026-12-25 10:00"},
        )
        assert locked.status_code == 400

        # Retry resets job_a back to scheduled
        retried = client.post(f"/api/jobs/{job_a['id']}/retry")
        assert retried.status_code == 200
        assert retried.json()["status"] == "scheduled"

        # Attempts endpoint works
        attempts = client.get(f"/api/jobs/{job_a['id']}/attempts")
        assert attempts.status_code == 200
        assert attempts.json() == []

        # Backward compatibility on /api/schedules
        legacy_list = client.get("/api/schedules")
        assert legacy_list.status_code == 200
        assert legacy_list.json()["stats"]["total"] == 2

        # Delete job_b
        deleted = client.delete(f"/api/jobs/{job_b['id']}")
        assert deleted.status_code == 200
        assert client.get(f"/api/jobs/{job_b['id']}").status_code == 404
