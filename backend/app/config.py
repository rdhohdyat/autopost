"""Dynamic configuration loader and saver for config.env."""
from __future__ import annotations

import logging
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Dict

from dotenv import dotenv_values

BACKEND_DIR = Path(__file__).resolve().parent.parent
CONFIG_ENV_PATH = BACKEND_DIR / "config.env"
LOG_FILE_PATH = BACKEND_DIR / "autopost.log"
RIWAYAT_FILE_PATH = BACKEND_DIR / "riwayat_posting.txt"
LOCK_FILE_PATH = BACKEND_DIR / ".autopost.lock"

_config_lock = threading.RLock()


@dataclass
class AppSettings:
    ig_access_token: str
    ig_username: str
    video_dir: Path
    thumb_dir: Path
    jadwal_file: Path
    interval_menit: int
    label_ai: bool
    api_version: str
    tunnel_port: int
    cloudflared_path: str
    riwayat_file: Path
    log_file: Path
    lock_file: Path


def _resolve_folder(value: str | None, default_name: str) -> Path:
    p = Path(value) if value else BACKEND_DIR / default_name
    return (p if p.is_absolute() else BACKEND_DIR / p).resolve()


def _resolve_file(value: str | None, default_name: str) -> Path:
    p = Path(value) if value else BACKEND_DIR / default_name
    return (p if p.is_absolute() else BACKEND_DIR / p).resolve()


def load_raw_env() -> Dict[str, str]:
    """Read key-value pairs from config.env merged with process env fallback."""
    with _config_lock:
        file_vals = dotenv_values(CONFIG_ENV_PATH) if CONFIG_ENV_PATH.exists() else {}
        result: Dict[str, str] = {}
        for k, v in file_vals.items():
            if v is not None:
                result[k] = v
        return result


def get_settings() -> AppSettings:
    """Return fresh settings from config.env (supports live edits without restart)."""
    env = load_raw_env()

    def _get(key: str, default: str = "") -> str:
        val = env.get(key)
        if val is None or val == "":
            val = os.getenv(key, default)
        return (val or default).strip()

    try:
        interval = max(1, int(_get("INTERVAL_MENIT", "10")))
    except ValueError:
        interval = 10

    try:
        tunnel_port = int(_get("PORT", "8765"))
    except ValueError:
        tunnel_port = 8765

    return AppSettings(
        ig_access_token=_get("IG_ACCESS_TOKEN", ""),
        ig_username=_get("IG_USERNAME", "").lstrip("@").lower(),
        video_dir=_resolve_folder(_get("VIDEO_DIR"), "video"),
        thumb_dir=_resolve_folder(_get("THUMB_DIR"), "thumb"),
        jadwal_file=_resolve_file(_get("JADWAL_FILE", "jadwal.csv"), "jadwal.csv"),
        interval_menit=interval,
        label_ai=_get("LABEL_AI", "false").lower() == "true",
        api_version=_get("API_VERSION", "v26.0") or "v26.0",
        tunnel_port=tunnel_port,
        cloudflared_path=_get("CLOUDFLARED_PATH", "cloudflared") or "cloudflared",
        riwayat_file=RIWAYAT_FILE_PATH,
        log_file=LOG_FILE_PATH,
        lock_file=LOCK_FILE_PATH,
    )


def mask_token(token: str) -> str:
    """Mask access token for safe API responses."""
    tok = (token or "").strip()
    if not tok or tok == "tempel_token_di_sini":
        return ""
    if len(tok) <= 12:
        return "*" * len(tok)
    return f"{tok[:6]}...{tok[-4:]}"


def update_config_env(updates: Dict[str, str]) -> AppSettings:
    """Update keys in config.env while preserving existing comments and layout."""
    with _config_lock:
        lines: list[str] = []
        if CONFIG_ENV_PATH.exists():
            lines = CONFIG_ENV_PATH.read_text(encoding="utf-8").splitlines()

        remaining = dict(updates)
        new_lines: list[str] = []

        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in line:
                key = line.split("=", 1)[0].strip()
                if key in remaining:
                    new_lines.append(f"{key}={remaining.pop(key)}")
                    continue
            new_lines.append(line)

        for key, val in remaining.items():
            new_lines.append(f"{key}={val}")

        CONFIG_ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    return get_settings()


def setup_logging() -> logging.Logger:
    """Configure shared logger writing to autopost.log and stdout."""
    logger = logging.getLogger("ig_autopost")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s  %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

        file_handler = logging.FileHandler(LOG_FILE_PATH, encoding="utf-8")
        file_handler.setFormatter(fmt)

        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(fmt)

        logger.addHandler(file_handler)
        logger.addHandler(stream_handler)
    logger.propagate = False
    return logger
