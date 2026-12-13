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


def test_ignored_video_can_be_listed_and_restored_to_inbox(isolated_env):
    tmp_path, _ = isolated_env
    render_dir = tmp_path / "render_restore"
    render_dir.mkdir()
    (render_dir / "klip_a.mp4").write_bytes(b"\x01" * 4096)
    (render_dir / "klip_a.txt").write_text("Caption klip A", encoding="utf-8")
    (render_dir / "klip_b.mp4").write_bytes(b"\x02" * 4096)

    with TestClient(app) as client:
        folder = client.post(
            "/api/watch-folders",
            json={"name": "Restore", "folder_path": str(render_dir), "scan_now": True},
        ).json()
        inbox = {i["filename"]: i for i in client.get("/api/videos/inbox").json()["items"]}
        vid_a = inbox["klip_a.mp4"]["video_id"]
        vid_b = inbox["klip_b.mp4"]["video_id"]

        # Ignore A: gone from inbox, listed as ignored, and a rescan does not bring it back.
        assert client.post(f"/api/videos/{vid_a}/ignore").status_code == 200
        client.post(f"/api/watch-folders/{folder['id']}/scan")
        names = [i["filename"] for i in client.get("/api/videos/inbox").json()["items"]]
        assert "klip_a.mp4" not in names

        ignored = client.get("/api/videos/ignored").json()
        assert ignored["total"] == 1
        assert ignored["items"][0]["video_id"] == vid_a
        assert ignored["items"][0]["watch_folder_name"] == "Restore"
        assert ignored["items"][0]["video_exists"] is True

        # Restore A: back in the inbox exactly once, sidecar caption re-detected.
        restored = client.post(f"/api/videos/{vid_a}/restore")
        assert restored.status_code == 200
        assert restored.json()["created_job"] is True
        inbox_items = client.get("/api/videos/inbox").json()["items"]
        a_items = [i for i in inbox_items if i["video_id"] == vid_a]
        assert len(a_items) == 1
        assert a_items[0]["caption"] == "Caption klip A"
        assert client.get("/api/videos/ignored").json()["total"] == 0

        # Restoring twice or an unknown id is rejected.
        assert client.post(f"/api/videos/{vid_a}/restore").status_code == 409
        assert client.post("/api/videos/999999/restore").status_code == 404

        # A video whose job is already scheduled keeps that job instead of getting a duplicate.
        job_b = inbox["klip_b.mp4"]["job_id"]
        client.patch(f"/api/jobs/{job_b}/reschedule", json={"scheduled_at": "2030-01-01 18:00"})
        client.post(f"/api/videos/{vid_b}/ignore")
        res_b = client.post(f"/api/videos/{vid_b}/restore").json()
        assert res_b["created_job"] is False
        assert res_b["job_id"] == job_b

    with session_scope() as session:
        jobs_b = session.scalars(select(PublishJob).where(PublishJob.video_id == vid_b)).all()
        assert len(jobs_b) == 1


def test_moved_video_with_same_name_reuses_record_without_new_job(isolated_env):
    tmp_path, _ = isolated_env
    old_dir = tmp_path / "render_lama_pindah"
    new_dir = tmp_path / "render_baru_pindah"
    old_dir.mkdir()
    new_dir.mkdir()
    (old_dir / "reel_pindah.mp4").write_bytes(b"\x07" * 2048)

    with TestClient(app) as client:
        f_old = client.post(
            "/api/watch-folders", json={"name": "Lama", "folder_path": str(old_dir)}
        ).json()
        f_new = client.post(
            "/api/watch-folders", json={"name": "Baru", "folder_path": str(new_dir), "scan_now": False}
        ).json()
        assert f_old["video_count"] == 1

        # Move the file to the other folder, then scan the new folder.
        (old_dir / "reel_pindah.mp4").rename(new_dir / "reel_pindah.mp4")
        scan = client.post(f"/api/watch-folders/{f_new['id']}/scan").json()
        assert scan["ingested"] == 0

        inbox = [i for i in client.get("/api/videos/inbox").json()["items"] if i["filename"] == "reel_pindah.mp4"]
        assert len(inbox) == 1
        assert Path(inbox[0]["source_path"]) == (new_dir / "reel_pindah.mp4").resolve()
        assert inbox[0]["video_exists"] is True


def test_caption_txt_added_after_ingest_is_synced_unless_edited_manually(isolated_env):
    tmp_path, _ = isolated_env
    render_dir = tmp_path / "render_caption"
    render_dir.mkdir()
    (render_dir / "reel_a.mp4").write_bytes(b"\x0a" * 2048)
    (render_dir / "reel_b.mp4").write_bytes(b"\x0b" * 2048)

    with TestClient(app) as client:
        folder = client.post(
            "/api/watch-folders", json={"name": "Caption", "folder_path": str(render_dir)}
        ).json()
        inbox = {i["filename"]: i for i in client.get("/api/videos/inbox").json()["items"]}
        assert inbox["reel_a.mp4"]["caption"] == ""

        # User edits B's caption by hand in the dashboard before any .txt exists.
        job_b = inbox["reel_b.mp4"]["job_id"]
        client.put(f"/api/jobs/{job_b}", json={"caption": "Caption manual B"})

        # An empty .txt (not yet saved by the editor) must not change anything.
        (render_dir / "reel_a.txt").write_text("", encoding="utf-8")
        client.post(f"/api/watch-folders/{folder['id']}/scan")
        assert client.get(f"/api/jobs/{inbox['reel_a.mp4']['job_id']}").json()["caption"] == ""

        # The .txt is filled in later -> the next scan (or watcher event) fills the caption.
        (render_dir / "reel_a.txt").write_text("Lebah menyerang! #lebah", encoding="utf-8")
        (render_dir / "reel_b.txt").write_text("Caption dari file B", encoding="utf-8")
        client.post(f"/api/watch-folders/{folder['id']}/scan")

        job_a = client.get(f"/api/jobs/{inbox['reel_a.mp4']['job_id']}").json()
        assert job_a["caption"] == "Lebah menyerang! #lebah"
        assert client.get(f"/api/jobs/{job_b}").json()["caption"] == "Caption manual B"

        # Editing the .txt again keeps following it (caption was not edited by hand).
        (render_dir / "reel_a.txt").write_text("Versi revisi #lebah", encoding="utf-8")
        client.post(f"/api/watch-folders/{folder['id']}/scan")
        job_a = client.get(f"/api/jobs/{inbox['reel_a.mp4']['job_id']}").json()
        assert job_a["caption"] == "Versi revisi #lebah"


def test_thumbnail_added_after_ingest_is_attached_unless_chosen_manually(isolated_env):
    tmp_path, _ = isolated_env
    render_dir = tmp_path / "render_cover"
    (render_dir / "bimo").mkdir(parents=True)
    (render_dir / "lain").mkdir()
    (render_dir / "bimo" / "bimo-cabai.mp4").write_bytes(b"\x0c" * 2048)
    (render_dir / "lain" / "lain.mp4").write_bytes(b"\x0d" * 2048)

    with TestClient(app) as client:
        folder = client.post(
            "/api/watch-folders",
            json={"name": "Cover", "folder_path": str(render_dir), "recursive": True},
        ).json()
        inbox = {i["filename"]: i for i in client.get("/api/videos/inbox").json()["items"]}
        assert inbox["bimo-cabai.mp4"]["cover_url"] is None

        # User picks a cover by hand for "lain" before its thumbnail exists.
        job_lain = inbox["lain.mp4"]["job_id"]
        client.put(f"/api/jobs/{job_lain}", json={"cover": "pilihan_manual.jpg"})

        # Thumbnails saved later, beside each video (per-video subfolder layout).
        cover = render_dir / "bimo" / "bimo-cabai.png"
        cover.write_bytes(b"\x89PNG\r\n\x1a\nbimo")
        (render_dir / "lain" / "lain.png").write_bytes(b"\x89PNG\r\n\x1a\nlain")
        client.post(f"/api/watch-folders/{folder['id']}/scan")

        job_bimo = client.get(f"/api/jobs/{inbox['bimo-cabai.mp4']['job_id']}").json()
        assert Path(job_bimo["cover"]) == cover.resolve()
        inbox_after = {i["filename"]: i for i in client.get("/api/videos/inbox").json()["items"]}
        assert inbox_after["bimo-cabai.mp4"]["cover_url"] is not None
        assert client.get(f"/api/jobs/{job_lain}").json()["cover"] == "pilihan_manual.jpg"
