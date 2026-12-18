"""Specialty Tool Room snapshot + mutations for Ops Command mobile."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from jarvis.tool_room_store import (
    OVERDUE_AFTER_DAYS,
    checkin_checkout,
    checkout_tool,
    days_checked_out,
    format_when,
    inventory_stats,
    list_overdue_checkouts,
    load_inventory,
    load_technicians,
    save_inventory,
    search_tools,
)


def _checkout_row(checkout: dict[str, Any]) -> dict[str, Any]:
    days = int(checkout.get("days_out") or days_checked_out(checkout))
    return {
        "id": checkout.get("id") or "",
        "tool_id": checkout.get("tool_id") or "",
        "tool_no": checkout.get("tool_no") or "",
        "description": checkout.get("description") or "",
        "tech_name": checkout.get("tech_name") or "",
        "qty": int(checkout.get("qty") or 1),
        "ro_number": checkout.get("ro_number") or "",
        "note": checkout.get("note") or "",
        "checked_out_at": checkout.get("checked_out_at") or "",
        "checked_out_label": format_when(str(checkout.get("checked_out_at") or "")),
        "days_out": days,
        "overdue": days >= OVERDUE_AFTER_DAYS,
    }


def build_tool_room_mobile_snapshot() -> dict[str, Any]:
    data, err = load_inventory()
    techs = load_technicians()
    stats = inventory_stats(data)
    checkouts = sorted(
        list(data.get("active_checkouts") or []),
        key=lambda c: c.get("checked_out_at") or "",
        reverse=True,
    )
    overdue = list_overdue_checkouts(data)
    history = list(data.get("history") or [])[:25]
    history_rows = []
    for entry in history:
        history_rows.append(
            {
                "id": entry.get("id") or "",
                "action": entry.get("action") or "",
                "tool_no": entry.get("tool_no") or "",
                "description": entry.get("description") or "",
                "tech_name": entry.get("tech_name") or "",
                "ro_number": entry.get("ro_number") or "",
                "at": entry.get("at") or "",
                "at_label": format_when(str(entry.get("at") or "")),
            }
        )

    return {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "has_data": bool(data.get("tools")),
        "error": err,
        "stats": stats,
        "overdue_after_days": OVERDUE_AFTER_DAYS,
        "technicians": techs,
        "out_now": [_checkout_row(c) for c in checkouts],
        "overdue": [_checkout_row(c) for c in overdue],
        "recent_history": history_rows,
    }


def search_tool_room_catalog(query: str = "", limit: int = 40) -> dict[str, Any]:
    data, err = load_inventory()
    tools = search_tools(data, query, limit=limit) if data.get("tools") else []
    return {
        "error": err,
        "query": query,
        "tools": tools,
        "technicians": load_technicians(),
    }


def perform_tool_checkout(
    *,
    tool_id: str,
    tech_name: str,
    ro_number: str,
    qty: int = 1,
    note: str = "",
) -> dict[str, Any]:
    data, err = load_inventory()
    if err and not data.get("tools"):
        return {"ok": False, "message": err}
    ok, message = checkout_tool(
        data,
        tool_id,
        tech_name,
        qty=qty,
        note=note,
        ro_number=ro_number,
    )
    if not ok:
        return {"ok": False, "message": message}
    saved, save_err = save_inventory(data)
    if not saved:
        return {"ok": False, "message": save_err or "Could not save checkout."}
    snap = build_tool_room_mobile_snapshot()
    return {"ok": True, "message": message, "snapshot": snap}


def perform_tool_checkin(*, checkout_id: str, note: str = "") -> dict[str, Any]:
    data, err = load_inventory()
    if err and not data.get("active_checkouts"):
        return {"ok": False, "message": err or "No open checkouts."}
    ok, message = checkin_checkout(data, checkout_id, note=note)
    if not ok:
        return {"ok": False, "message": message}
    saved, save_err = save_inventory(data)
    if not saved:
        return {"ok": False, "message": save_err or "Could not save check-in."}
    snap = build_tool_room_mobile_snapshot()
    return {"ok": True, "message": message, "snapshot": snap}
