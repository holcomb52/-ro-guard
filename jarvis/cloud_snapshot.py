"""Local cloud snapshot — fallback when live Supabase fetch fails."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from jarvis.config import PROJECT_ROOT

SNAPSHOT_PATH = PROJECT_ROOT / "data" / "cloud_snapshot.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_snapshot() -> dict[str, Any]:
    if not SNAPSHOT_PATH.is_file():
        return {}
    try:
        return json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_snapshot(payload: dict[str, Any]) -> None:
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(payload)
    payload["saved_at"] = _utc_now()
    SNAPSHOT_PATH.write_text(json.dumps(payload, default=str), encoding="utf-8")


def snapshot_age_label(snapshot: dict[str, Any]) -> str:
    saved = str(snapshot.get("saved_at") or "").strip()
    if not saved:
        return "unknown time"
    try:
        when = datetime.fromisoformat(saved.replace("Z", "+00:00"))
        return when.astimezone().strftime("%b %-d %Y %-I:%M %p")
    except ValueError:
        return saved


def rows_to_df(rows: Any) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    if isinstance(rows, list):
        return pd.DataFrame(rows)
    return pd.DataFrame()


def cache_note(snapshot: dict[str, Any]) -> str:
    return f"Showing cached cloud snapshot from {snapshot_age_label(snapshot)}."
