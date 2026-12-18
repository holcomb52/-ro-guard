#!/usr/bin/env python3
"""Upload local Specialty Tool Room inventory + technicians to Supabase."""
from __future__ import annotations
import json, os, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jarvis.config import TOOL_ROOM_SUPABASE_KEY, TOOL_ROOM_SUPABASE_URL
from jarvis.supabase_rest import SupabaseRestClient

DATA = Path.home() / "Projects" / "specialty-tool-room" / "data"
TABLE = "specialty_tools_store"


def main() -> int:
    url = os.getenv("TOOL_ROOM_SUPABASE_URL") or TOOL_ROOM_SUPABASE_URL
    key = (
        os.getenv("TOOL_ROOM_SUPABASE_KEY")
        or os.getenv("TOOL_ROOM_SUPABASE_SERVICE_KEY")
        or TOOL_ROOM_SUPABASE_KEY
    )
    if not url or not key:
        print("Missing TOOL_ROOM_SUPABASE_URL / KEY")
        return 1
    client = SupabaseRestClient(base_url=url, api_key=key)
    inv = json.loads((DATA / "specialty_tools.json").read_text())
    techs = json.loads((DATA / "technicians.json").read_text())
    now = datetime.now(timezone.utc).isoformat()
    rows = [
        {"store_key": "specialty_tools", "data": inv, "updated_at": now},
        {"store_key": "technicians", "data": techs, "updated_at": now},
    ]
    for row in rows:
        existing = (
            client.table(TABLE)
            .select("store_key")
            .eq("store_key", row["store_key"])
            .limit(1)
            .execute()
        )
        if existing.data:
            client.table(TABLE).update(
                {"data": row["data"], "updated_at": now}
            ).eq("store_key", row["store_key"]).execute()
            print(f"updated {row['store_key']}")
        else:
            client.table(TABLE).insert(row).execute()
            print(f"inserted {row['store_key']}")
    # verify
    check = client.table(TABLE).select("store_key").execute()
    print("keys", [r.get("store_key") for r in (check.data or [])])
    print("tools", len(inv.get("tools") or []), "techs", len(techs.get("technicians") or []))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
