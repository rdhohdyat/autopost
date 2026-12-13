"""Thread-safe CRUD and utilities for jadwal.csv and riwayat_posting.txt."""
from __future__ import annotations

import csv
import io
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote

from app.config import AppSettings, get_settings, setup_logging
from app.schemas import ScheduleCreate, ScheduleItem, ScheduleStats, ScheduleUpdate

logger = setup_logging()

KOLOM = ["file", "caption", "waktu", "cover", "status", "keterangan", "id"]
EKST_COVER = (".jpg", ".jpeg", ".png", ".webp")
FORMAT_WAKTU = [
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%d/%m/%Y %H.%M",
]

_csv_lock = threading.RLock()


def parse_waktu(s: str) -> Optional[datetime]:
    s = (s or "").strip()
    for fmt in FORMAT_WAKTU:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def normalize_waktu(s: str) -> str:
    dt = parse_waktu(s)
    if dt is None:
        raise ValueError("Format waktu tidak valid. Gunakan YYYY-MM-DD HH:MM (contoh: 2026-12-15 18:00)")
    return dt.strftime("%Y-%m-%d %H:%M")


def kunci_riwayat(row: Dict[str, str]) -> str:
    return f"{row['file']}|{row['waktu']}"


def sudah_diposting(settings: Optional[AppSettings] = None) -> set[str]:
    cfg = settings or get_settings()
    if not cfg.riwayat_file.exists():
        return set()
    return {
        ln.split("\t")[0]
        for ln in cfg.riwayat_file.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }


def append_riwayat(row: Dict[str, str], keterangan: str, settings: Optional[AppSettings] = None) -> None:
    cfg = settings or get_settings()
    with _csv_lock:
        with open(cfg.riwayat_file, "a", encoding="utf-8") as f:
            f.write(f"{kunci_riwayat(row)}\t{keterangan}\n")


def remove_riwayat_entry(row: Dict[str, str], settings: Optional[AppSettings] = None) -> None:
    """Remove a matching history key when user explicitly retries or resets a schedule."""
    cfg = settings or get_settings()
    if not cfg.riwayat_file.exists():
        return
    target_key = kunci_riwayat(row)
    with _csv_lock:
        lines = cfg.riwayat_file.read_text(encoding="utf-8").splitlines()
        kept = [ln for ln in lines if ln.strip() and ln.split("\t")[0] != target_key]
        cfg.riwayat_file.write_text(("\n".join(kept) + "\n") if kept else "", encoding="utf-8")


def baca_jadwal_raw(settings: Optional[AppSettings] = None) -> Tuple[List[Dict[str, str]], str]:
    cfg = settings or get_settings()
    with _csv_lock:
        if not cfg.jadwal_file.exists():
            with open(cfg.jadwal_file, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow(KOLOM)
            logger.info(f"{cfg.jadwal_file.name} dibuat.")
            return [], ","

        teks = cfg.jadwal_file.read_text(encoding="utf-8-sig")
        baris1 = teks.splitlines()[0] if teks else ""
        delim = ";" if baris1.count(";") > baris1.count(",") else ","
        rows = list(csv.DictReader(io.StringIO(teks), delimiter=delim))

        changed = False
        cleaned: List[Dict[str, str]] = []
        for r in rows:
            item = {k: (r.get(k) or "").strip() for k in KOLOM}
            if not item["id"]:
                item["id"] = uuid.uuid4().hex[:8]
                changed = True
            cleaned.append(item)

        if changed:
            simpan_jadwal_raw(cleaned, delim, cfg)

        return cleaned, delim


def simpan_jadwal_raw(
    rows: List[Dict[str, str]],
    delim: str = ",",
    settings: Optional[AppSettings] = None,
) -> bool:
    cfg = settings or get_settings()
    with _csv_lock:
        for _ in range(5):
            try:
                with open(cfg.jadwal_file, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.DictWriter(f, fieldnames=KOLOM, delimiter=delim, extrasaction="ignore")
                    w.writeheader()
                    w.writerows(rows)
                return True
            except PermissionError:
                logger.info(f"{cfg.jadwal_file.name} sedang dibuka (Excel?), coba lagi 2 detik...")
                time.sleep(2)
        logger.warning(
            f"PERINGATAN: gagal menyimpan {cfg.jadwal_file.name}. Pastikan file tidak terkunci."
        )
        return False


def ambil_cover(row: Dict[str, str], video_path: Path, settings: Optional[AppSettings] = None) -> Tuple[Optional[Path], Optional[int]]:
    """Kolom cover: angka = detik frame video (mis. 3.5), nama file = gambar di THUMB_DIR.
    Kosong = pakai gambar di THUMB_DIR yang namanya sama dengan video kalau ada."""
    cfg = settings or get_settings()
    thumb_dir = cfg.thumb_dir.resolve()
    isi = (row.get("cover") or "").strip()
    if isi:
        try:
            return None, int(float(isi.replace(",", ".")) * 1000)
        except ValueError:
            gambar = (thumb_dir / isi).resolve()
            if not gambar.is_file() or thumb_dir not in gambar.parents:
                raise RuntimeError(f"gambar cover {isi} tidak ditemukan di {thumb_dir}")
            return gambar, None

    for ext in EKST_COVER:
        gambar = (thumb_dir / (video_path.stem + ext)).resolve()
        if gambar.is_file() and thumb_dir in gambar.parents:
            return gambar, None
    return None, None


def ambil_caption(row: Dict[str, str], video_path: Path) -> str:
    if row.get("caption"):
        return row["caption"]
    txt = video_path.with_suffix(".txt")
    return txt.read_text(encoding="utf-8").strip() if txt.exists() else ""


def _to_schedule_item(row: Dict[str, str], cfg: AppSettings) -> ScheduleItem:
    video_dir = cfg.video_dir.resolve()
    thumb_dir = cfg.thumb_dir.resolve()

    video_exists = False
    video_url: Optional[str] = None
    cover_preview_url: Optional[str] = None

    file_val = row.get("file", "")
    video_path: Optional[Path] = None
    if file_val:
        candidate = (video_dir / file_val).resolve()
        if candidate.is_file() and video_dir in candidate.parents:
            video_exists = True
            video_path = candidate
            rel = candidate.relative_to(video_dir).as_posix()
            video_url = f"/api/media/videos/{quote(rel)}"

    cover_val = row.get("cover", "").strip()
    if cover_val:
        try:
            float(cover_val.replace(",", "."))
        except ValueError:
            c_path = (thumb_dir / cover_val).resolve()
            if c_path.is_file() and thumb_dir in c_path.parents:
                rel_c = c_path.relative_to(thumb_dir).as_posix()
                cover_preview_url = f"/api/media/thumbs/{quote(rel_c)}"
    elif video_path is not None:
        for ext in EKST_COVER:
            c_path = (thumb_dir / (video_path.stem + ext)).resolve()
            if c_path.is_file() and thumb_dir in c_path.parents:
                rel_c = c_path.relative_to(thumb_dir).as_posix()
                cover_preview_url = f"/api/media/thumbs/{quote(rel_c)}"
                break

    status_norm = (row.get("status") or "pending").lower()
    dt = parse_waktu(row.get("waktu", ""))
    is_due = status_norm in ("", "pending") and dt is not None and dt <= datetime.now()

    return ScheduleItem(
        id=row["id"],
        file=file_val,
        caption=row.get("caption", ""),
        waktu=row.get("waktu", ""),
        cover=cover_val,
        status=row.get("status") or "pending",
        keterangan=row.get("keterangan", ""),
        video_exists=video_exists,
        video_url=video_url,
        cover_preview_url=cover_preview_url,
        is_due=is_due,
    )


def compute_stats(rows: List[Dict[str, str]]) -> ScheduleStats:
    pending = 0
    posted = 0
    gagal = 0
    for r in rows:
        st = (r.get("status") or "").lower()
        if st == "posted":
            posted += 1
        elif st == "gagal":
            gagal += 1
        else:
            pending += 1
    return ScheduleStats(total=len(rows), pending=pending, posted=posted, gagal=gagal)


def list_schedules(
    status: Optional[str] = None,
    search: Optional[str] = None,
) -> Tuple[List[ScheduleItem], ScheduleStats]:
    cfg = get_settings()
    rows, _ = baca_jadwal_raw(cfg)
    stats = compute_stats(rows)

    filtered = rows
    if status and status.lower() != "all":
        target_status = status.lower()
        if target_status == "pending":
            filtered = [r for r in filtered if (r.get("status") or "").lower() in ("", "pending")]
        else:
            filtered = [r for r in filtered if (r.get("status") or "").lower() == target_status]

    if search:
        q = search.lower().strip()
        filtered = [
            r
            for r in filtered
            if q in r.get("file", "").lower()
            or q in r.get("caption", "").lower()
            or q in r.get("keterangan", "").lower()
        ]

    items = [_to_schedule_item(r, cfg) for r in filtered]
    return items, stats


def get_schedule(item_id: str) -> Optional[ScheduleItem]:
    cfg = get_settings()
    rows, _ = baca_jadwal_raw(cfg)
    for r in rows:
        if r["id"] == item_id:
            return _to_schedule_item(r, cfg)
    return None


def create_schedule(payload: ScheduleCreate) -> ScheduleItem:
    cfg = get_settings()
    waktu_norm = normalize_waktu(payload.waktu)
    with _csv_lock:
        rows, delim = baca_jadwal_raw(cfg)
        new_row = {
            "id": uuid.uuid4().hex[:8],
            "file": payload.file.strip(),
            "caption": payload.caption.strip(),
            "waktu": waktu_norm,
            "cover": payload.cover.strip(),
            "status": (payload.status or "pending").strip() or "pending",
            "keterangan": "",
        }
        rows.append(new_row)
        if not simpan_jadwal_raw(rows, delim, cfg):
            raise RuntimeError("Gagal menyimpan jadwal ke CSV (file sedang terkunci)")
        return _to_schedule_item(new_row, cfg)


def update_schedule(item_id: str, payload: ScheduleUpdate) -> Optional[ScheduleItem]:
    cfg = get_settings()
    with _csv_lock:
        rows, delim = baca_jadwal_raw(cfg)
        target = next((r for r in rows if r["id"] == item_id), None)
        if target is None:
            return None

        if payload.file is not None:
            target["file"] = payload.file.strip()
        if payload.caption is not None:
            target["caption"] = payload.caption.strip()
        if payload.waktu is not None:
            target["waktu"] = normalize_waktu(payload.waktu)
        if payload.cover is not None:
            target["cover"] = payload.cover.strip()
        if payload.status is not None:
            target["status"] = payload.status.strip()
        if payload.keterangan is not None:
            target["keterangan"] = payload.keterangan.strip()

        if not simpan_jadwal_raw(rows, delim, cfg):
            raise RuntimeError("Gagal menyimpan perubahan jadwal ke CSV")
        return _to_schedule_item(target, cfg)


def delete_schedule(item_id: str) -> bool:
    cfg = get_settings()
    with _csv_lock:
        rows, delim = baca_jadwal_raw(cfg)
        new_rows = [r for r in rows if r["id"] != item_id]
        if len(new_rows) == len(rows):
            return False
        if not simpan_jadwal_raw(new_rows, delim, cfg):
            raise RuntimeError("Gagal menghapus jadwal dari CSV")
        return True


def reset_schedule_to_pending(item_id: str) -> Optional[ScheduleItem]:
    cfg = get_settings()
    with _csv_lock:
        rows, delim = baca_jadwal_raw(cfg)
        target = next((r for r in rows if r["id"] == item_id), None)
        if target is None:
            return None
        remove_riwayat_entry(target, cfg)
        target["status"] = "pending"
        target["keterangan"] = ""
        if not simpan_jadwal_raw(rows, delim, cfg):
            raise RuntimeError("Gagal menyimpan jadwal ke CSV")
        return _to_schedule_item(target, cfg)
