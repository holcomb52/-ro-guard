"""Load/save Specialty Tool Room inventory from its dedicated Supabase project."""

from __future__ import annotations

import json
import os
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from jarvis.supabase_client import get_tool_room_client

STORE_KEY = "specialty_tools"
TECH_STORE_KEY = "technicians"
TABLE = "specialty_tools_store"
HISTORY_LIMIT = 500
OVERDUE_AFTER_DAYS = 5

_LOCAL_DATA = Path(
    os.getenv(
        "TOOL_ROOM_LOCAL_DATA",
        str(Path.home() / "Projects" / "specialty-tool-room" / "data"),
    )
).expanduser()
_LOCAL_INVENTORY = _LOCAL_DATA / "specialty_tools.json"
_LOCAL_TECHS = _LOCAL_DATA / "technicians.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(iso: str) -> datetime | None:
    raw = str(iso or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def empty_inventory(source: str = "") -> dict[str, Any]:
    return {
        "version": 1,
        "source": source,
        "tools": [],
        "active_checkouts": [],
        "history": [],
    }


def _normalize(data: dict[str, Any] | None) -> dict[str, Any]:
    base = empty_inventory()
    if not isinstance(data, dict):
        return base
    tools = data.get("tools")
    checkouts = data.get("active_checkouts")
    history = data.get("history")
    base["source"] = str(data.get("source") or "")
    base["version"] = int(data.get("version") or 1)
    base["tools"] = list(tools) if isinstance(tools, list) else []
    base["active_checkouts"] = list(checkouts) if isinstance(checkouts, list) else []
    base["history"] = list(history) if isinstance(history, list) else []
    return base


def _normalize_techs(names: list[str] | None) -> list[str]:
    cleaned = sorted(
        {str(n).strip() for n in (names or []) if str(n).strip()},
        key=lambda n: (n.split()[0].lower() if n.split() else "", n.lower()),
    )
    return cleaned


def _load_local_inventory() -> dict[str, Any] | None:
    if not _LOCAL_INVENTORY.is_file():
        return None
    try:
        return _normalize(json.loads(_LOCAL_INVENTORY.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        return None


def _save_local_inventory(data: dict[str, Any]) -> None:
    try:
        _LOCAL_DATA.mkdir(parents=True, exist_ok=True)
        _LOCAL_INVENTORY.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass


def _load_local_technicians() -> list[str]:
    if not _LOCAL_TECHS.is_file():
        return []
    try:
        payload = json.loads(_LOCAL_TECHS.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            return _normalize_techs(payload.get("technicians"))
        if isinstance(payload, list):
            return _normalize_techs(payload)
    except (OSError, json.JSONDecodeError, TypeError):
        return []
    return []


def load_inventory() -> tuple[dict[str, Any], str]:
    client = get_tool_room_client()
    if client is not None:
        try:
            result = (
                client.table(TABLE)
                .select("data")
                .eq("store_key", STORE_KEY)
                .limit(1)
                .execute()
            )
            rows = result.data or []
            if rows:
                payload = rows[0].get("data")
                data = _normalize(payload if isinstance(payload, dict) else None)
                if data.get("tools"):
                    return data, ""
                return data, "Tool catalog is empty in Supabase."
        except Exception as exc:
            local = _load_local_inventory()
            if local and local.get("tools"):
                return local, f"Using local Tool Room file (cloud error: {exc})"
            return empty_inventory(), f"Could not load Tool Room data: {exc}"

    local = _load_local_inventory()
    if local and local.get("tools"):
        return local, ""
    return empty_inventory(), (
        "Tool Room Supabase is not configured. "
        "Set TOOL_ROOM_SUPABASE_URL and TOOL_ROOM_SUPABASE_KEY on the API "
        "(same project as Specialty Tool Room)."
    )


def save_inventory(data: dict[str, Any]) -> tuple[bool, str]:
    normalized = _normalize(data)
    _save_local_inventory(normalized)
    client = get_tool_room_client()
    if client is None:
        return True, ""
    row = {
        "store_key": STORE_KEY,
        "data": normalized,
        "updated_at": _now_iso(),
    }
    try:
        existing = (
            client.table(TABLE)
            .select("store_key")
            .eq("store_key", STORE_KEY)
            .limit(1)
            .execute()
        )
        if existing.data:
            client.table(TABLE).update(
                {"data": normalized, "updated_at": row["updated_at"]}
            ).eq("store_key", STORE_KEY).execute()
        else:
            client.table(TABLE).insert(row).execute()
        return True, ""
    except Exception as exc:
        return False, str(exc)


def load_technicians() -> list[str]:
    client = get_tool_room_client()
    if client is not None:
        try:
            result = (
                client.table(TABLE)
                .select("data")
                .eq("store_key", TECH_STORE_KEY)
                .limit(1)
                .execute()
            )
            rows = result.data or []
            if rows:
                payload = rows[0].get("data")
                if isinstance(payload, dict):
                    return _normalize_techs(payload.get("technicians"))
                if isinstance(payload, list):
                    return _normalize_techs(payload)
        except Exception:
            pass
    return _load_local_technicians()


def days_checked_out(checkout: dict[str, Any]) -> int:
    at = _parse_iso(str(checkout.get("checked_out_at") or ""))
    if not at:
        return 0
    now = datetime.now(timezone.utc)
    return max(0, (now - at).days)


def is_overdue_alert_dismissed(checkout: dict[str, Any], *, today: date | None = None) -> bool:
    raw = str(checkout.get("alert_dismissed_until") or "").strip()
    if not raw:
        return False
    try:
        until = date.fromisoformat(raw[:10])
    except ValueError:
        return False
    current = today or datetime.now(timezone.utc).astimezone().date()
    return until > current


def list_overdue_checkouts(data: dict[str, Any], *, days: int = OVERDUE_AFTER_DAYS) -> list[dict[str, Any]]:
    overdue: list[dict[str, Any]] = []
    for checkout in data.get("active_checkouts") or []:
        out_days = days_checked_out(checkout)
        if out_days < days:
            continue
        if is_overdue_alert_dismissed(checkout):
            continue
        item = dict(checkout)
        item["days_out"] = out_days
        overdue.append(item)
    overdue.sort(key=lambda c: int(c.get("days_out") or 0), reverse=True)
    return overdue


def inventory_stats(data: dict[str, Any]) -> dict[str, int]:
    tools = data.get("tools") or []
    checkouts = data.get("active_checkouts") or []
    unaccounted = 0
    without_location = 0
    for t in tools:
        acct = str(t.get("accountability") or "").strip().lower().replace("-", "_").replace(" ", "_")
        if acct in {"missing", "lost", "unaccounted_for", "unaccounted"}:
            unaccounted += 1
            continue
        if not str(t.get("location") or "").strip():
            without_location += 1
    return {
        "total": len(tools),
        "active": sum(1 for t in tools if t.get("status") == "active"),
        "non_current": sum(1 for t in tools if t.get("status") == "non_current"),
        "out_now": len(checkouts),
        "units_out": sum(int(c.get("qty") or 1) for c in checkouts),
        "without_location": without_location,
        "unaccounted": unaccounted,
        "overdue": len(list_overdue_checkouts(data)),
    }


def find_tool(data: dict[str, Any], tool_id: str) -> dict[str, Any] | None:
    for tool in data.get("tools") or []:
        if tool.get("id") == tool_id:
            return tool
    return None


def qty_out(data: dict[str, Any], tool_id: str) -> int:
    return sum(
        int(c.get("qty") or 1)
        for c in data.get("active_checkouts") or []
        if c.get("tool_id") == tool_id
    )


def qty_available(data: dict[str, Any], tool: dict[str, Any]) -> int:
    total = max(1, int(tool.get("quantity") or 1))
    return max(0, total - qty_out(data, tool["id"]))


def _append_history(data: dict[str, Any], entry: dict[str, Any]) -> None:
    history = list(data.get("history") or [])
    history.insert(0, entry)
    data["history"] = history[:HISTORY_LIMIT]


def search_tools(
    data: dict[str, Any],
    query: str = "",
    *,
    limit: int = 40,
    available_only: bool = False,
) -> list[dict[str, Any]]:
    q = str(query or "").strip().lower()
    out_by_tool: dict[str, list[dict[str, Any]]] = {}
    for checkout in data.get("active_checkouts") or []:
        tid = str(checkout.get("tool_id") or "")
        if not tid:
            continue
        out_by_tool.setdefault(tid, []).append(checkout)

    results: list[dict[str, Any]] = []
    for tool in data.get("tools") or []:
        if tool.get("status") != "active":
            continue
        if q:
            hay = " ".join(
                [
                    str(tool.get("tool_no") or ""),
                    str(tool.get("description") or ""),
                    str(tool.get("location") or ""),
                    str(tool.get("notes") or ""),
                ]
            ).lower()
            if q not in hay:
                continue
        available = qty_available(data, tool)
        if available_only and available <= 0:
            continue
        opens = out_by_tool.get(str(tool.get("id") or ""), [])
        held_by = ", ".join(
            sorted(
                {
                    str(c.get("tech_name") or "").strip()
                    for c in opens
                    if str(c.get("tech_name") or "").strip()
                }
            )
        )
        enriched = {
            "id": tool.get("id"),
            "tool_no": tool.get("tool_no") or "",
            "description": tool.get("description") or "",
            "location": tool.get("location") or "",
            "quantity": int(tool.get("quantity") or 1),
            "qty_out": qty_out(data, tool["id"]),
            "qty_available": available,
            "held_by": held_by,
        }
        results.append(enriched)
        if len(results) >= limit:
            break
    results.sort(
        key=lambda t: (
            0 if int(t.get("qty_available") or 0) > 0 else 1,
            str(t.get("tool_no") or ""),
        )
    )
    return results


def checkout_tool(
    data: dict[str, Any],
    tool_id: str,
    tech_name: str,
    *,
    qty: int = 1,
    note: str = "",
    ro_number: str = "",
) -> tuple[bool, str]:
    tool = find_tool(data, tool_id)
    if not tool:
        return False, "Tool not found."
    tech = str(tech_name or "").strip()
    if not tech:
        return False, "Select a technician."
    clean_ro = str(ro_number or "").strip()
    if not clean_ro:
        return False, "Enter an RO number."
    take = max(1, int(qty or 1))
    available = qty_available(data, tool)
    if take > available:
        return False, f"Only {available} available (qty on hand {tool.get('quantity', 1)})."

    checkout = {
        "id": str(uuid.uuid4()),
        "tool_id": tool_id,
        "tool_no": tool.get("tool_no", ""),
        "description": tool.get("description", ""),
        "tech_name": tech,
        "qty": take,
        "checked_out_at": _now_iso(),
        "note": str(note or "").strip(),
        "ro_number": clean_ro,
    }
    data.setdefault("active_checkouts", []).append(checkout)
    _append_history(
        data,
        {
            "id": str(uuid.uuid4()),
            "action": "checkout",
            "tool_id": tool_id,
            "tool_no": tool.get("tool_no", ""),
            "description": tool.get("description", ""),
            "tech_name": tech,
            "qty": take,
            "note": checkout["note"],
            "ro_number": checkout["ro_number"],
            "at": checkout["checked_out_at"],
        },
    )
    return True, f"Checked out {tool.get('tool_no')} to {tech}."


def checkin_checkout(data: dict[str, Any], checkout_id: str, note: str = "") -> tuple[bool, str]:
    checkouts = list(data.get("active_checkouts") or [])
    match = None
    remaining = []
    for item in checkouts:
        if item.get("id") == checkout_id and match is None:
            match = item
        else:
            remaining.append(item)
    if not match:
        return False, "Checkout not found."
    data["active_checkouts"] = remaining
    checked_in_at = _now_iso()
    _append_history(
        data,
        {
            "id": str(uuid.uuid4()),
            "action": "checkin",
            "tool_id": match.get("tool_id", ""),
            "tool_no": match.get("tool_no", ""),
            "description": match.get("description", ""),
            "tech_name": match.get("tech_name", ""),
            "qty": match.get("qty", 1),
            "note": str(note or "").strip() or match.get("note", ""),
            "ro_number": match.get("ro_number", ""),
            "at": checked_in_at,
            "checked_out_at": match.get("checked_out_at", ""),
            "checkout_id": checkout_id,
        },
    )
    return True, f"Checked in {match.get('tool_no')} from {match.get('tech_name')}."


def format_when(iso: str) -> str:
    dt = _parse_iso(str(iso or ""))
    if not dt:
        return "—"
    return dt.astimezone().strftime("%m/%d/%Y %I:%M %p")
