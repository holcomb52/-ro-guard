"""Shared hands-free / voice UI state for JARVIS browser HUD."""

from __future__ import annotations

import json
import os
import time
from typing import Any

from jarvis.config import PROJECT_ROOT

STATE_PATH = PROJECT_ROOT / "data" / "voice_state.json"
LISTEN_PID_PATH = PROJECT_ROOT / "logs" / "listen.pid"

VOICE_IDLE = "idle"
VOICE_WAKE = "wake"
VOICE_LISTENING = "listening"
VOICE_THINKING = "thinking"
VOICE_SPEAKING = "speaking"
VOICE_OFFLINE = "offline"


def is_listener_running() -> bool:
    if not LISTEN_PID_PATH.is_file():
        return False
    try:
        pid = int(LISTEN_PID_PATH.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def write_voice_state(state: str, *, detail: str = "") -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "state": state,
        "detail": detail.strip(),
        "updated_at": time.time(),
        "pid": os.getpid(),
    }
    STATE_PATH.write_text(json.dumps(payload), encoding="utf-8")


def read_voice_state() -> dict[str, Any]:
    if not is_listener_running():
        return {"state": VOICE_OFFLINE, "detail": "", "updated_at": 0.0}
    if not STATE_PATH.is_file():
        return {"state": VOICE_IDLE, "detail": "hands-free", "updated_at": time.time()}
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"state": VOICE_IDLE, "detail": "", "updated_at": time.time()}
    state = str(raw.get("state") or VOICE_IDLE).strip().lower()
    if state not in {
        VOICE_IDLE,
        VOICE_WAKE,
        VOICE_LISTENING,
        VOICE_THINKING,
        VOICE_SPEAKING,
        VOICE_OFFLINE,
    }:
        state = VOICE_IDLE
    return {
        "state": state,
        "detail": str(raw.get("detail") or ""),
        "updated_at": float(raw.get("updated_at") or 0.0),
    }


def clear_voice_state() -> None:
    try:
        STATE_PATH.unlink(missing_ok=True)
    except OSError:
        pass
