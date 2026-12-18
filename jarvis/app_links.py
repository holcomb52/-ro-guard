"""Cloud app URLs for JARVIS sidebar links (override in jarvis/.env if needed)."""

from __future__ import annotations

import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from jarvis.open_url import open_external_url

RO_GUARD_CLOUD_URL = "https://ro-guard.streamlit.app"
RECALLPULSE_CLOUD_URL = "https://recall-pulse.vercel.app"
FIXED_OPS_HUB_CLOUD_URL = "https://fixed-ops-hub.streamlit.app"
FIXED_OPS_HUB_LOCAL_URL = "http://localhost:8510"
DEFAULT_FIXED_OPS_LAUNCH_SCRIPT = (
    "/Users/bigstud/Projects/fixed-ops-hub/scripts/open-fixed-ops-hub.sh"
)

RO_GUARD_URL = os.getenv("RO_GUARD_URL", RO_GUARD_CLOUD_URL).strip()
RECALLPULSE_URL = os.getenv("RECALLPULSE_URL", RECALLPULSE_CLOUD_URL).strip()
FIXED_OPS_HUB_URL = os.getenv("FIXED_OPS_HUB_URL", FIXED_OPS_HUB_LOCAL_URL).strip()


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


def resolve_fixed_ops_hub_url() -> tuple[str, str]:
    return FIXED_OPS_HUB_URL, _cloud_label(FIXED_OPS_HUB_URL, platform="Streamlit")


def _streamlit_health(url: str, *, timeout: float = 0.8) -> bool:
    health = f"{url.rstrip('/')}/_stcore/health"
    try:
        with urllib.request.urlopen(health, timeout=timeout) as resp:
            return int(getattr(resp, "status", 0) or 0) == 200
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def _ensure_fixed_ops_running(target: str) -> None:
    if _streamlit_health(target):
        return
    start_script = Path(
        os.getenv(
            "FIXED_OPS_HUB_START_SCRIPT",
            "/Users/bigstud/Projects/fixed-ops-hub/scripts/start-fixed-ops-hub.sh",
        )
    ).expanduser()
    if not start_script.is_file():
        return
    port = urlparse(target).port or 8510
    env = {**os.environ, "FIXED_OPS_HUB_PORT": str(port)}
    subprocess.Popen(
        ["/bin/bash", str(start_script)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=env,
    )
    for _ in range(40):
        if _streamlit_health(target):
            return
        time.sleep(0.25)


def launch_fixed_ops_hub(url: str | None = None) -> bool:
    """Open Fixed Ops Hub — starts the local app first when URL is localhost."""
    target = (url or FIXED_OPS_HUB_URL).strip()
    if not target:
        return False
    if _is_local_url(target):
        _ensure_fixed_ops_running(target)
    return open_external_url(target)


def using_production_cloud() -> bool:
    return (
        not _is_local_url(RO_GUARD_URL)
        and not _is_local_url(RECALLPULSE_URL)
        and not _is_local_url(FIXED_OPS_HUB_URL)
    )
