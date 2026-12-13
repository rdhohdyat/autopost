"""
autopost.py - Auto-posting Reels Instagram terjadwal
(Instagram API with Unified Login + Cloudflare Quick Tunnel)

Cara pakai:
  python autopost.py --cek     cek token, akun, dan cloudflared
  python autopost.py           sekali jalan: posting semua jadwal yang sudah jatuh tempo
  python autopost.py --loop    jalan terus, cek jadwal tiap INTERVAL_MENIT
"""
import argparse
import csv
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import requests
from dotenv import load_dotenv

# ---------------------------------------------------------------- konfigurasi
BASE = Path(__file__).resolve().parent
load_dotenv(BASE / "config.env")

def _folder(nilai, bawaan):
    p = Path(nilai) if nilai else BASE / bawaan
    return (p if p.is_absolute() else BASE / p).resolve()


VIDEO_DIR = _folder(os.getenv("VIDEO_DIR"), "video")
THUMB_DIR = _folder(os.getenv("THUMB_DIR"), "thumb")
JADWAL = BASE / (os.getenv("JADWAL_FILE") or "jadwal.csv")
API_VERSION = os.getenv("API_VERSION") or "v26.0"
GRAPH = f"https://graph.facebook.com/{API_VERSION}"
IG_USERNAME = (os.getenv("IG_USERNAME") or "").strip().lstrip("@").lower()
PORT = int(os.getenv("PORT") or 8765)
INTERVAL = int(os.getenv("INTERVAL_MENIT") or 10)
LABEL_AI = (os.getenv("LABEL_AI") or "false").strip().lower() == "true"
CLOUDFLARED = os.getenv("CLOUDFLARED_PATH") or "cloudflared"

RIWAYAT_FILE = BASE / "riwayat_posting.txt"
LOCK_FILE = BASE / ".autopost.lock"
KOLOM = ["file", "caption", "waktu", "cover", "status", "keterangan", "id"]
EKST_COVER = (".jpg", ".jpeg", ".png")
FORMAT_WAKTU = ["%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M",
                "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y %H.%M"]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.FileHandler(BASE / "autopost.log", encoding="utf-8"),
              logging.StreamHandler(sys.stdout)],
)
log = logging.info


# ---------------------------------------------------------------- token
def ambil_token():
    """Token pengguna sistem (Unified Login) tidak kedaluwarsa, cukup dibaca dari config.env."""
    tok = (os.getenv("IG_ACCESS_TOKEN") or "").strip()
    if not tok or tok == "tempel_token_di_sini":
        sys.exit("IG_ACCESS_TOKEN belum diisi di config.env")
    return tok


# ---------------------------------------------------------------- API
def api(method, path, token, **params):
    params["access_token"] = token
    url = f"{GRAPH}/{path}"
    if method == "GET":
        r = requests.get(url, params=params, timeout=60)
    else:
        r = requests.post(url, data=params, timeout=120)
    try:
        js = r.json()
    except ValueError:
        js = {}
    if r.status_code >= 400 or "error" in js:
        err = js.get("error", {})
        pesan = err.get("error_user_msg") or err.get("message") or r.text[:200]
        raise RuntimeError(f"{pesan} (code {err.get('code')}, subcode {err.get('error_subcode')})")
    return js


def info_akun(token):
    """Cari ID akun Instagram yang dibagikan ke token ini (bisa lebih dari satu)."""
    data = api("GET", "me/assigned_instagram_accounts", token, fields="id,username").get("data", [])
    if not data:
        raise RuntimeError("Token tidak punya akun Instagram. Ulangi Generate token dan pilih akunnya.")
    if IG_USERNAME:
        for akun in data:
            if (akun.get("username") or "").lower() == IG_USERNAME:
                return akun
        raise RuntimeError(f"Akun @{IG_USERNAME} tidak ada di token. Yang tersedia: "
                           + ", ".join("@" + (x.get("username") or x["id"]) for x in data))
    return data[0]


def posting_reel(token, ig_id, video_url, caption, cover_url=None, thumb_offset_ms=None):
    params = {"media_type": "REELS", "video_url": video_url,
              "caption": caption, "share_to_feed": "true"}
    if cover_url:
        params["cover_url"] = cover_url
    elif thumb_offset_ms is not None:
        params["thumb_offset"] = str(thumb_offset_ms)
    if LABEL_AI:
        params["is_ai_generated"] = "true"
    cid = api("POST", f"{ig_id}/media", token, **params)["id"]
    log(f"  Container {cid} dibuat, menunggu Instagram memproses video...")

    batas = time.time() + 15 * 60
    while time.time() < batas:
        time.sleep(20)
        st = api("GET", cid, token, fields="status_code,status")
        kode = st.get("status_code")
        log(f"  status: {kode}")
        if kode == "FINISHED":
            break
        if kode in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram gagal memproses video: {st.get('status')}")
    else:
        raise RuntimeError("Timeout 15 menit: video belum selesai diproses")

    return api("POST", f"{ig_id}/media_publish", token, creation_id=cid)["id"]


# ---------------------------------------------------------------- tunnel
class _Handler(SimpleHTTPRequestHandler):
    """Menyajikan /v/<file> dari VIDEO_DIR dan /t/<file> dari THUMB_DIR saja.
    Tanpa daftar isi folder, tanpa log berisik."""
    roots = {"v": VIDEO_DIR, "t": THUMB_DIR}

    def translate_path(self, path):
        bagian = unquote(urlsplit(path).path).lstrip("/").split("/", 1)
        if len(bagian) == 2 and bagian[0] in self.roots:
            dasar = self.roots[bagian[0]]
            target = (dasar / bagian[1]).resolve()
            if dasar in target.parents:
                return str(target)
        return str(BASE / ".tidak-ada")
    def list_directory(self, path):
        self.send_error(404)
        return None

    def log_message(self, *args):
        pass


class Terowongan:
    """Server lokal + Cloudflare Quick Tunnel, supaya Meta bisa mengambil video lewat URL publik.
    Hanya hidup selama proses posting berjalan."""

    def __enter__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", PORT), _Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        try:
            self.proc = subprocess.Popen(
                [CLOUDFLARED, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{PORT}"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="ignore")
        except FileNotFoundError:
            self.httpd.shutdown()
            raise RuntimeError("cloudflared tidak ditemukan. Install dulu atau isi CLOUDFLARED_PATH di config.env")

        self.url = None
        hasil = {}

        def baca():
            for line in self.proc.stdout:
                if "url" not in hasil:
                    m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                    if m:
                        hasil["url"] = m.group(0)
        threading.Thread(target=baca, daemon=True).start()

        batas = time.time() + 60
        while time.time() < batas and "url" not in hasil:
            time.sleep(0.5)
        if "url" not in hasil:
            self.__exit__(None, None, None)
            raise RuntimeError("Gagal membuat tunnel cloudflared (cek koneksi internet)")
        self.url = hasil["url"]
        log(f"Tunnel aktif: {self.url}")
        return self

    def tunggu_siap(self, url, detik=90):
        """Tunggu sampai URL video benar-benar bisa diakses dari internet."""
        batas = time.time() + detik
        while time.time() < batas:
            try:
                r = requests.head(url, timeout=15)
                if r.status_code == 200:
                    return
            except requests.RequestException:
                pass
            time.sleep(3)
        raise RuntimeError("URL video lewat tunnel tidak bisa diakses")

    def __exit__(self, *exc):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=10)
        except Exception:
            pass
        self.httpd.shutdown()
        log("Tunnel ditutup.")


# ---------------------------------------------------------------- jadwal
def baca_jadwal():
    if not JADWAL.exists():
        with open(JADWAL, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerow(KOLOM)
        log(f"{JADWAL.name} dibuat. Isi jadwalnya dulu.")
        return [], ","
    teks = JADWAL.read_text(encoding="utf-8-sig")
    baris1 = teks.splitlines()[0] if teks else ""
    delim = ";" if baris1.count(";") > baris1.count(",") else ","  # Excel Indonesia pakai ;
    rows = list(csv.DictReader(io.StringIO(teks), delimiter=delim))
    for r in rows:
        for k in KOLOM:
            r[k] = (r.get(k) or "").strip()
    return rows, delim


def simpan_jadwal(rows, delim):
    for _ in range(5):
        try:
            with open(JADWAL, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=KOLOM, delimiter=delim, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
            return
        except PermissionError:
            log(f"{JADWAL.name} sedang dibuka (Excel?), coba lagi 10 detik...")
            time.sleep(10)
    log(f"PERINGATAN: gagal menyimpan {JADWAL.name}. Status dicatat di {RIWAYAT_FILE.name}.")


def parse_waktu(s):
    for fmt in FORMAT_WAKTU:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def kunci_riwayat(r):
    return f"{r['file']}|{r['waktu']}"


def sudah_diposting():
    if not RIWAYAT_FILE.exists():
        return set()
    return {ln.split("\t")[0] for ln in RIWAYAT_FILE.read_text(encoding="utf-8").splitlines() if ln}


def ambil_cover(r, path):
    """Kolom cover: angka = detik frame video (mis. 3.5), nama file = gambar di THUMB_DIR.
    Kosong = pakai gambar di THUMB_DIR yang namanya sama dengan video (trex-spino.jpg) kalau ada."""
    isi = r.get("cover", "").strip()
    if isi:
        try:
            return None, int(float(isi.replace(",", ".")) * 1000)
        except ValueError:
            gambar = (THUMB_DIR / isi).resolve()
            if not gambar.is_file() or THUMB_DIR not in gambar.parents:
                raise RuntimeError(f"gambar cover {isi} tidak ditemukan di {THUMB_DIR}")
            return gambar, None
    for ext in EKST_COVER:
        gambar = THUMB_DIR / (path.stem + ext)
        if gambar.is_file():
            return gambar.resolve(), None
    return None, None


def ambil_caption(r, path):
    if r["caption"]:
        return r["caption"]
    txt = path.with_suffix(".txt")  # caption panjang boleh ditaruh di file .txt bernama sama
    return txt.read_text(encoding="utf-8").strip() if txt.exists() else ""


# ---------------------------------------------------------------- utama
def jalankan_sekali():
    rows, delim = baca_jadwal()
    now = datetime.now()
    riwayat = sudah_diposting()
    due = []
    for r in rows:
        if r["status"].lower() not in ("", "pending") or not r["file"]:
            continue
        if kunci_riwayat(r) in riwayat:
            r["status"], r["keterangan"] = "posted", "tercatat di riwayat"
            continue
        w = parse_waktu(r["waktu"])
        if w is None:
            r["status"], r["keterangan"] = "gagal", "format waktu salah (pakai YYYY-MM-DD HH:MM)"
        elif w <= now:
            due.append(r)
    if not due:
        simpan_jadwal(rows, delim)
        log("Tidak ada jadwal yang jatuh tempo.")
        return

    log(f"{len(due)} video siap diposting.")
    token = ambil_token()
    akun = info_akun(token)
    ig_id = akun["id"]
    log(f"Akun tujuan: @{akun.get('username')}")

    with Terowongan() as t:
        for r in due:
            path = (VIDEO_DIR / r["file"]).resolve()
            log(f"Memposting {r['file']} (jadwal {r['waktu']})")
            try:
                if not path.is_file() or VIDEO_DIR not in path.parents:
                    raise RuntimeError(f"file tidak ditemukan di {VIDEO_DIR}")
                rel = path.relative_to(VIDEO_DIR).as_posix()
                url = f"{t.url}/v/{quote(rel)}"
                t.tunggu_siap(url)
                gambar, offset = ambil_cover(r, path)
                cover_url = None
                if gambar:
                    cover_url = f"{t.url}/t/{quote(gambar.relative_to(THUMB_DIR).as_posix())}"
                    t.tunggu_siap(cover_url)
                    log(f"  cover: {gambar.name}")
                elif offset is not None:
                    log(f"  cover: frame detik {offset / 1000:g}")
                media_id = posting_reel(token, ig_id, url, ambil_caption(r, path), cover_url, offset)
                r["status"] = "posted"
                r["keterangan"] = f"{datetime.now():%Y-%m-%d %H:%M} media_id {media_id}"
                with open(RIWAYAT_FILE, "a", encoding="utf-8") as f:
                    f.write(f"{kunci_riwayat(r)}\t{r['keterangan']}\n")
                log(f"  BERHASIL: media_id {media_id}")
            except Exception as e:
                r["status"], r["keterangan"] = "gagal", str(e)[:300]
                log(f"  GAGAL: {e}")
            simpan_jadwal(rows, delim)


def cek():
    token = ambil_token()
    semua = api("GET", "me/assigned_instagram_accounts", token, fields="id,username").get("data", [])
    print("Akun di token: " + (", ".join(f"@{x.get('username')} (id {x['id']})" for x in semua) or "-"))
    akun = info_akun(token)
    print(f"Akun tujuan : @{akun.get('username')} (id {akun['id']})")
    print(f"Folder     : {VIDEO_DIR} {'(ada)' if VIDEO_DIR.is_dir() else '(TIDAK ADA!)'}")
    print(f"Thumbnail  : {THUMB_DIR} {'(ada)' if THUMB_DIR.is_dir() else '(TIDAK ADA!)'}")
    print(f"Jadwal     : {JADWAL}")
    cf = shutil.which(CLOUDFLARED) or (CLOUDFLARED if Path(CLOUDFLARED).is_file() else None)
    print(f"cloudflared: {cf or 'TIDAK DITEMUKAN!'}")
    print(f"Label AI   : {'ya' if LABEL_AI else 'tidak'}")


def pegang_kunci():
    if LOCK_FILE.exists() and time.time() - LOCK_FILE.stat().st_mtime < 3600:
        log("Proses lain masih berjalan, dilewati.")
        return False
    LOCK_FILE.write_text(str(os.getpid()))
    return True


def main():
    ap = argparse.ArgumentParser(description="Auto-posting Reels Instagram terjadwal")
    ap.add_argument("--cek", action="store_true", help="cek token, akun, dan cloudflared")
    ap.add_argument("--loop", action="store_true", help="jalan terus, cek tiap INTERVAL_MENIT")
    a = ap.parse_args()

    if a.cek:
        cek()
        return
    while True:
        if pegang_kunci():
            try:
                jalankan_sekali()
            except Exception as e:
                log(f"ERROR: {e}")
            finally:
                LOCK_FILE.unlink(missing_ok=True)
        if not a.loop:
            break
        time.sleep(INTERVAL * 60)


if __name__ == "__main__":
    main()