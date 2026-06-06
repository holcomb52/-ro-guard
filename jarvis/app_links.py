"""Cloud app URLs for JARVIS sidebar links (override in jarvis/.env if needed)."""

from __future__ import annotations

import os
from urllib.parse import urlparse

RO_GUARD_CLOUD_URL = "https://ro-guard.streamlit.app"
RECALLPULSE_CLOUD_URL = "https://recall-pulse.vercel.app"

RO_GUARD_URL = os.getenv("RO_GUARD_URL", RO_GUARD_CLOUD_URL).strip()
RECALLPULSE_URL = os.getenv("RECALLPULSE_URL", RECALLPULSE_CLOUD_URL).strip()


def _is_local_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def _cloud_label(url: str, *, platform: str) -> str:
    if _is_local_url(url):
        return f"local dev ({platform}) — not what users see"
    return f"production cloud ({platform}) — same app your users use"


def resolve_ro_guard_url() -> tuple[str, str]:
    return RO_GUARD_URL, _cloud_label(RO_GUARD_URL, platform="Streamlit Cloud")


def resolve_recallpulse_url() -> tuple[str, str]:
    return RECALLPULSE_URL, _cloud_label(RECALLPULSE_URL, platform="Vercel")


def using_production_cloud() -> bool:
    return not _is_local_url(RO_GUARD_URL) and not _is_local_url(RECALLPULSE_URL)
