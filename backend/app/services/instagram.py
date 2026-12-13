"""Instagram Graph API (Unified Login) service."""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

import requests

from app.config import AppSettings, setup_logging

logger = setup_logging()


class InstagramApiError(RuntimeError):
    """Structured error raised by Instagram Graph API calls."""

    def __init__(
        self,
        message: str,
        *,
        code: Optional[int] = None,
        subcode: Optional[int] = None,
        http_status: int = 0,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.subcode = subcode
        self.http_status = http_status


def get_valid_token(settings: AppSettings) -> str:
    tok = (settings.ig_access_token or "").strip()
    if not tok or tok == "tempel_token_di_sini":
        raise RuntimeError("IG_ACCESS_TOKEN belum diisi di config.env")
    return tok


def graph_api(
    method: str,
    path: str,
    token: str,
    api_version: str = "v26.0",
    **params: Any,
) -> Dict[str, Any]:
    params["access_token"] = token
    url = f"https://graph.facebook.com/{api_version}/{path}"
    if method.upper() == "GET":
        resp = requests.get(url, params=params, timeout=60)
    else:
        resp = requests.post(url, data=params, timeout=120)

    try:
        js = resp.json()
    except ValueError:
        js = {}

    if resp.status_code >= 400 or "error" in js:
        err = js.get("error", {}) if isinstance(js, dict) else {}
        pesan = err.get("error_user_msg") or err.get("message") or resp.text[:200] or f"HTTP {resp.status_code}"
        code = err.get("code")
        subcode = err.get("error_subcode")
        raise InstagramApiError(
            f"{pesan} (code {code}, subcode {subcode})",
            code=int(code) if isinstance(code, int) else None,
            subcode=int(subcode) if isinstance(subcode, int) else None,
            http_status=resp.status_code,
        )
    return js


def get_container_status(
    token: str,
    container_id: str,
    api_version: str = "v26.0",
) -> Dict[str, Any]:
    """Check processing status of an existing Instagram media container."""
    return graph_api(
        "GET",
        container_id,
        token,
        api_version=api_version,
        fields="status_code,status",
    )


def list_assigned_accounts(token: str, api_version: str = "v26.0") -> List[Dict[str, Any]]:
    return graph_api(
        "GET",
        "me/assigned_instagram_accounts",
        token,
        api_version=api_version,
        fields="id,username",
    ).get("data", [])


def get_target_account(
    token: str,
    ig_username: str = "",
    api_version: str = "v26.0",
) -> Dict[str, Any]:
    data = list_assigned_accounts(token, api_version=api_version)
    if not data:
        raise RuntimeError(
            "Token tidak punya akun Instagram. Ulangi Generate token dan pilih akunnya."
        )
    target = (ig_username or "").strip().lstrip("@").lower()
    if target:
        for akun in data:
            if (akun.get("username") or "").lower() == target:
                return akun
        available = ", ".join("@" + (x.get("username") or x["id"]) for x in data)
        raise RuntimeError(
            f"Akun @{target} tidak ada di token. Yang tersedia: {available}"
        )
    return data[0]


def posting_reel(
    token: str,
    ig_id: str,
    video_url: str,
    caption: str,
    api_version: str = "v26.0",
    cover_url: Optional[str] = None,
    thumb_offset_ms: Optional[int] = None,
    label_ai: bool = False,
    on_status: Optional[Callable[[str], None]] = None,
    on_container_created: Optional[Callable[[str], None]] = None,
) -> str:
    params: Dict[str, Any] = {
        "media_type": "REELS",
        "video_url": video_url,
        "caption": caption,
        "share_to_feed": "true",
    }
    if cover_url:
        params["cover_url"] = cover_url
    elif thumb_offset_ms is not None:
        params["thumb_offset"] = str(thumb_offset_ms)
    if label_ai:
        params["is_ai_generated"] = "true"

    if on_status:
        on_status("Membuat media container di Instagram...")

    cid = graph_api("POST", f"{ig_id}/media", token, api_version=api_version, **params)["id"]
    logger.info(f"  Container {cid} dibuat, menunggu Instagram memproses video...")
    if on_container_created:
        on_container_created(str(cid))

    deadline = time.time() + 15 * 60
    while time.time() < deadline:
        time.sleep(20)
        st = get_container_status(token, str(cid), api_version=api_version)
        kode = st.get("status_code")
        logger.info(f"  status: {kode}")
        if on_status:
            on_status(f"Instagram memproses video ({kode})...")
        if kode == "FINISHED":
            break
        if kode in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram gagal memproses video: {st.get('status')}")
    else:
        raise TimeoutError("Timeout 15 menit: video belum selesai diproses")

    if on_status:
        on_status("Mempublikasikan Reels ke Instagram...")
    return graph_api(
        "POST",
        f"{ig_id}/media_publish",
        token,
        api_version=api_version,
        creation_id=cid,
    )["id"]
