"""Sprint 5 tests: watch folder management (AP-19), settings/diagnostics/logs (AP-20)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import AppSettings
from app.db.bootstrap import bootstrap_database
from app.db.database import configure_database, get_engine, session_scope
from app.db.models import PublishJob
from app.main import app
from app.services.event_bus import event_bus
from app.services.watcher import folder_watcher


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


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "data" / "test_sprint5.db"
    cfg = _make_settings(tmp_path)
    # Never touch the real backend/config.env from tests.
    fake_env = tmp_path / "config.env"
    fake_env.write_text("IG_USERNAME=demo_account\nINTERVAL_MENIT=10\n", encoding="utf-8")
    monkeypatch.setattr("app.config.CONFIG_ENV_PATH", fake_env)

    monkeypatch.setenv("AUTOPOST_DB_PATH", str(db_file))
    monkeypatch.setenv("DISABLE_FOLDER_WATCHER", "true")
    for target in (
        "app.config.get_settings",
        "app.services.schedule.get_settings",
        "app.services.publisher.get_settings",
        "app.services.ingest.get_settings",
        "app.routers.videos.get_settings",
        "app.routers.logs.get_settings",
        "app.routers.settings.get_settings",
        "app.db.bootstrap.get_settings",
    ):
        monkeypatch.setattr(target, lambda: cfg)
    configure_database(db_file)
    bootstrap_database(cfg)
    event_bus.reset()
    yield tmp_path, cfg
    folder_watcher.stop()
    event_bus.reset()
    get_engine().dispose()


def test_ap19_watcher_follows_folder_changes_without_restart(isolated_env):
    tmp_path, _ = isolated_env
    first_dir = tmp_path / "render_lama"
    new_dir = tmp_path / "render_baru"
    first_dir.mkdir()
    new_dir.mkdir()
    (new_dir / "klip_baru.mp4").write_bytes(b"\x00" * 4096)

    with TestClient(app) as client:
        folder_watcher.start(run_startup_scan=False)

        created = client.post(
            "/api/watch-folders",
            json={
                "name": "Render",
                "folder_path": str(first_dir),
                "recursive": False,
                "schedule_mode": "auto_slot",
                "auto_slots": ["18:00", "12:00", "18:00"],
                "scan_now": False,
            },
        )
        assert created.status_code == 201
        folder = created.json()
        assert folder["auto_slots"] == ["12:00", "18:00"]  # sorted + de-duplicated
        assert folder["id"] in folder_watcher.get_status()["watched_folder_ids"]

        # Switch the source folder from the UI: watcher must re-point without restart.
        updated = client.put(
            f"/api/watch-folders/{folder['id']}",
            json={"folder_path": str(new_dir), "schedule_mode": "manual"},
        )
        assert updated.status_code == 200
        assert Path(updated.json()["folder_path"]) == new_dir.resolve()
        assert updated.json()["folder_exists"] is True
        assert folder["id"] in folder_watcher.get_status()["watched_folder_ids"]

        scan = client.post(f"/api/watch-folders/{folder['id']}/scan")
        assert scan.status_code == 200
        assert scan.json()["ingested"] == 1

        # Rescanning the same file must not duplicate it in the inbox.
        rescan = client.post(f"/api/watch-folders/{folder['id']}/scan")
        assert rescan.json()["ingested"] == 0
        inbox = client.get("/api/videos/inbox").json()
        assert [i["filename"] for i in inbox["items"]].count("klip_baru.mp4") == 1

        # Deactivating stops watching it; invalid slot formats are rejected.
        off = client.put(f"/api/watch-folders/{folder['id']}", json={"is_active": False})
        assert off.json()["is_active"] is False
        assert folder["id"] not in folder_watcher.get_status()["watched_folder_ids"]

        bad = client.put(f"/api/watch-folders/{folder['id']}", json={"auto_slots": ["25:00"]})
        assert bad.status_code == 400


def test_ap20_max_retries_setting_applies_to_new_jobs(isolated_env):
    with TestClient(app) as client:
        initial = client.get("/api/settings")
        assert initial.status_code == 200
        assert initial.json()["max_retries"] == 3

        saved = client.put("/api/settings", json={"max_retries": 5})
        assert saved.status_code == 200
        assert saved.json()["max_retries"] == 5

        out_of_range = client.put("/api/settings", json={"max_retries": 99})
        assert out_of_range.status_code == 422

        created = client.post(
            "/api/jobs",
            json={"file": "manual_test.mp4", "caption": "tes", "waktu": "2030-01-01 18:00"},
        )
        assert created.status_code in (200, 201)
        job_id = created.json()["id"]

    with session_scope() as session:
        job = session.scalars(select(PublishJob).where(PublishJob.id == job_id)).one()
        assert job.max_retries == 5


def test_ap20_settings_update_writes_config_env_and_masks_token(isolated_env):
    tmp_path, _ = isolated_env
    with TestClient(app) as client:
        res = client.put(
            "/api/settings",
            json={"ig_username": "@akun_baru", "label_ai": True, "ig_access_token": "abcdef1234567890XYZ"},
        )
        assert res.status_code == 200

    env_text = (tmp_path / "config.env").read_text(encoding="utf-8")
    assert "IG_USERNAME=akun_baru" in env_text
    assert "LABEL_AI=true" in env_text
    assert "IG_ACCESS_TOKEN=abcdef1234567890XYZ" in env_text
    # The API must never echo the raw token back.
    assert "abcdef1234567890XYZ" not in res.text


def test_ap20_log_viewer_search_and_clear(isolated_env):
    _, cfg = isolated_env
    cfg.log_file.write_text(
        "\n".join(
            [
                "2026-12-14 10:00:00  Scheduler dimulai",
                "2026-12-14 10:05:00  Berhasil posting reel_a.mp4",
                "2026-12-14 10:10:00  GAGAL posting reel_b.mp4: token expired",
                "2026-12-14 10:15:00  Berhasil posting reel_c.mp4",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    with TestClient(app) as client:
        all_logs = client.get("/api/logs", params={"limit": 2}).json()
        assert all_logs["total_lines"] == 4
        assert all_logs["matched_lines"] == 4
        assert len(all_logs["lines"]) == 2
        assert all_logs["lines"][-1].endswith("reel_c.mp4")

        found = client.get("/api/logs", params={"search": "gagal"}).json()
        assert found["matched_lines"] == 1
        assert "token expired" in found["lines"][0]

        cleared = client.delete("/api/logs")
        assert cleared.json()["ok"] is True
        assert client.get("/api/logs").json()["total_lines"] == 0
