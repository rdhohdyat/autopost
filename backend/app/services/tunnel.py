"""Local HTTP media server + Cloudflare Quick Tunnel context manager."""
from __future__ import annotations

import re
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict
from urllib.parse import unquote, urlsplit

import requests

from app.config import BACKEND_DIR, setup_logging

logger = setup_logging()


def _make_handler(video_dir: Path, thumb_dir: Path):
    roots: Dict[str, Path] = {"v": video_dir.resolve(), "t": thumb_dir.resolve()}

    class _MediaHandler(SimpleHTTPRequestHandler):
        def translate_path(self, path: str) -> str:
            bagian = unquote(urlsplit(path).path).lstrip("/").split("/", 1)
            if len(bagian) == 2 and bagian[0] in roots:
                dasar = roots[bagian[0]]
                target = (dasar / bagian[1]).resolve()
                if dasar in target.parents:
                    return str(target)
            return str(BACKEND_DIR / ".tidak-ada")

        def list_directory(self, path):
            self.send_error(404)
            return None

        def log_message(self, *args):
            pass

    return _MediaHandler


class Terowongan:
    """Server lokal + Cloudflare Quick Tunnel agar Meta bisa mengakses video lewat URL publik."""

    def __init__(self, video_dir: Path, thumb_dir: Path, port: int, cloudflared_path: str):
        self.video_dir = video_dir
        self.thumb_dir = thumb_dir
        self.port = port
        self.cloudflared_path = cloudflared_path
        self.httpd: ThreadingHTTPServer | None = None
        self.proc: subprocess.Popen | None = None
        self.url: str | None = None

    def __enter__(self) -> "Terowongan":
        handler_cls = _make_handler(self.video_dir, self.thumb_dir)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port), handler_cls)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

        try:
            self.proc = subprocess.Popen(
                [
                    self.cloudflared_path,
                    "tunnel",
                    "--no-autoupdate",
                    "--url",
                    f"http://127.0.0.1:{self.port}",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="ignore",
            )
        except FileNotFoundError as exc:
            self.httpd.shutdown()
            self.httpd.server_close()
            raise RuntimeError(
                "cloudflared tidak ditemukan. Install dulu atau isi CLOUDFLARED_PATH di config.env"
            ) from exc

        hasil: Dict[str, str] = {}

        def _baca():
            if not self.proc or not self.proc.stdout:
                return
            for line in self.proc.stdout:
                if "url" not in hasil:
                    m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                    if m:
                        hasil["url"] = m.group(0)

        threading.Thread(target=_baca, daemon=True).start()

        batas = time.time() + 60
        while time.time() < batas and "url" not in hasil:
            time.sleep(0.5)

        if "url" not in hasil:
            self.__exit__(None, None, None)
            raise RuntimeError("Gagal membuat tunnel cloudflared (cek koneksi internet)")

        self.url = hasil["url"]
        logger.info(f"Tunnel aktif: {self.url}")
        return self

    def tunggu_siap(self, url: str, detik: int = 90) -> None:
        """Tunggu sampai URL video/cover benar-benar bisa diakses dari internet."""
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

    def __exit__(self, *exc) -> None:
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=10)
            except Exception:
                pass
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
        logger.info("Tunnel ditutup.")
