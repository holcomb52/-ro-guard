"""RecallPulse appointment ROI / show-rate / follow-up cards for Ops Command."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pandas as pd

from jarvis.maintenance_snapshot import _as_date, _date_in_range

WARRANTY_LABOR_RATE = 258.24
CUSTOMER_PAY_LABOR_RATE = 161.17
APPOINTMENT_GROSS_PROFIT_RATE = 0.82

CUSTOMER_PAY_KEY = "appointment_customer_pay"
WARRANTY_KEY = "appointment_warranty"
INTERNAL_KEY = "appointment_internal"
MILEAGE_KEY = "appointment_vehicle_mileage"
ROI_RECORDED_AT_KEY = "appointment_roi_at"
APPOINTMENT_DATE_KEY = "appointment_date"
APPOINTMENT_TIME_KEY = "appointment_time"

BRANDY_NEEDLES = ("brandy", "bsistrunk")
COMPLETED_STATUSES = frozenset({"completed", "follow_up_completed"})


def _extra(row: pd.Series) -> dict[str, str]:
    raw = row.get("extra")
    payload: Any = raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return {}
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return {}
    if not isinstance(payload, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in payload.items():
        if value is None:
            continue
        out[str(key)] = str(value).strip()
    return out


def _money(raw: str) -> float:
    cleaned = str(raw or "").replace("$", "").replace(",", "").strip()
    if not cleaned:
        return 0.0
    try:
        n = float(cleaned)
    except ValueError:
        return 0.0
    return n if n >= 0 else 0.0


def _mileage(raw: str) -> int:
    cleaned = str(raw or "").replace(",", "").strip()
    if not cleaned:
        return 0
    try:
        n = float(cleaned)
    except ValueError:
        return 0
    return int(round(n)) if n >= 0 else 0


def _is_brandy(name: str) -> bool:
    lowered = str(name or "").strip().lower()
    return any(needle in lowered for needle in BRANDY_NEEDLES)


def _event_detail(row: pd.Series) -> dict[str, Any]:
    raw = row.get("detail")
    payload: Any = raw
    if isinstance(raw, str):
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return {}
    return payload if isinstance(payload, dict) else {}


def _visit_key(row: pd.Series, extra: dict[str, str]) -> str:
    vin = str(row.get("vin") or "").strip().upper()
    appt_date = extra.get(APPOINTMENT_DATE_KEY, "")
    appt_time = extra.get(APPOINTMENT_TIME_KEY, "")
    if vin and appt_date and appt_time:
        return f"vin:{vin}|{appt_date}|{appt_time}"
    if vin and appt_date:
        return f"vin:{vin}|{appt_date}"
    return f"recall:{row.get('id')}"


def _has_roi(extra: dict[str, str]) -> bool:
    return bool(
        extra.get(CUSTOMER_PAY_KEY)
        or extra.get(WARRANTY_KEY)
        or extra.get(INTERNAL_KEY)
        or extra.get(MILEAGE_KEY)
    )


def _roi_recorded_at(row: pd.Series, extra: dict[str, str]) -> Any:
    stamped = extra.get(ROI_RECORDED_AT_KEY, "")
    if stamped:
        return stamped
    if not _has_roi(extra):
        return None
    status = str(row.get("status") or "").strip()
    if status == "follow_up_completed":
        return row.get("status_updated_at") or row.get("last_contact_at")
    return row.get("last_contact_at") or row.get("status_updated_at")


def _dollars(extra: dict[str, str]) -> dict[str, float]:
    return {
        "customer_pay": _money(extra.get(CUSTOMER_PAY_KEY, "")),
        "warranty": _money(extra.get(WARRANTY_KEY, "")),
        "internal": _money(extra.get(INTERNAL_KEY, "")),
        "mileage": float(_mileage(extra.get(MILEAGE_KEY, ""))),
    }


def _best_dollars(group: list[tuple[pd.Series, dict[str, str]]]) -> dict[str, float]:
    best = {"customer_pay": 0.0, "warranty": 0.0, "internal": 0.0, "mileage": 0.0}
    best_total = -1.0
    for _row, extra in group:
        dollars = _dollars(extra)
        total = dollars["customer_pay"] + dollars["warranty"] + dollars["internal"]
        if total > best_total or (total == best_total and _has_roi(extra)):
            best = dollars
            best_total = total
    return best


def compute_appointment_roi(
    recalls: pd.DataFrame,
    *,
    start: date,
    end: date,
) -> dict[str, Any]:
    empty = {
        "customer_pay_total": 0.0,
        "warranty_total": 0.0,
        "internal_total": 0.0,
        "grand_total": 0.0,
        "gross_profit_total": 0.0,
        "ticket_average": None,
        "ticket_ro_count": 0,
        "visits_with_roi": 0,
        "avg_warranty_hours": None,
        "avg_customer_pay_hours": None,
        "warranty_ro_count": 0,
        "customer_pay_ro_count": 0,
        "avg_mileage": None,
        "mileage_ro_count": 0,
        "zero_customer_pay_rate": None,
        "zero_customer_pay_count": 0,
        "follow_up_completed_roi_count": 0,
        "avg_mileage_zero_customer_pay": None,
        "zero_customer_pay_mileage_count": 0,
    }
    if recalls is None or recalls.empty:
        return empty

    visits: dict[str, list[tuple[pd.Series, dict[str, str]]]] = {}
    for _, row in recalls.iterrows():
        extra = _extra(row)
        if not _has_roi(extra):
            continue
        recorded = _roi_recorded_at(row, extra)
        if not _date_in_range(recorded, start, end):
            continue
        visits.setdefault(_visit_key(row, extra), []).append((row, extra))

    customer_pay_total = 0.0
    warranty_total = 0.0
    internal_total = 0.0
    visits_with_roi = 0
    warranty_hours_sum = 0.0
    warranty_ro_count = 0
    customer_pay_hours_sum = 0.0
    customer_pay_ro_count = 0
    mileage_sum = 0.0
    mileage_ro_count = 0
    follow_up_completed_roi_count = 0
    zero_customer_pay_count = 0
    zero_cp_mileage_sum = 0.0
    zero_customer_pay_mileage_count = 0

    for group in visits.values():
        dollars = _best_dollars(group)
        customer_pay_total += dollars["customer_pay"]
        warranty_total += dollars["warranty"]
        internal_total += dollars["internal"]
        total = dollars["customer_pay"] + dollars["warranty"] + dollars["internal"]
        if total > 0 or any(_has_roi(extra) for _row, extra in group):
            visits_with_roi += 1
        if dollars["warranty"] > 0:
            warranty_hours_sum += dollars["warranty"] / WARRANTY_LABOR_RATE
            warranty_ro_count += 1
        if dollars["customer_pay"] > 0:
            customer_pay_hours_sum += dollars["customer_pay"] / CUSTOMER_PAY_LABOR_RATE
            customer_pay_ro_count += 1
        if dollars["mileage"] > 0:
            mileage_sum += dollars["mileage"]
            mileage_ro_count += 1
        if not any(str(row.get("status") or "").strip() == "follow_up_completed" for row, _extra in group):
            continue
        follow_up_completed_roi_count += 1
        if dollars["customer_pay"] == 0:
            zero_customer_pay_count += 1
            if dollars["mileage"] > 0:
                zero_cp_mileage_sum += dollars["mileage"]
                zero_customer_pay_mileage_count += 1

    grand = customer_pay_total + warranty_total + internal_total
    return {
        "customer_pay_total": round(customer_pay_total, 2),
        "warranty_total": round(warranty_total, 2),
        "internal_total": round(internal_total, 2),
        "grand_total": round(grand, 2),
        "gross_profit_total": round(grand * APPOINTMENT_GROSS_PROFIT_RATE, 2),
        "ticket_average": round((customer_pay_total + warranty_total) / visits_with_roi, 2)
        if visits_with_roi
        else None,
        "ticket_ro_count": visits_with_roi,
        "visits_with_roi": visits_with_roi,
        "avg_warranty_hours": round(warranty_hours_sum / warranty_ro_count, 2)
        if warranty_ro_count
        else None,
        "avg_customer_pay_hours": round(customer_pay_hours_sum / customer_pay_ro_count, 2)
        if customer_pay_ro_count
        else None,
        "warranty_ro_count": warranty_ro_count,
        "customer_pay_ro_count": customer_pay_ro_count,
        "avg_mileage": round(mileage_sum / mileage_ro_count) if mileage_ro_count else None,
        "mileage_ro_count": mileage_ro_count,
        "zero_customer_pay_rate": round((zero_customer_pay_count / follow_up_completed_roi_count) * 100, 1)
        if follow_up_completed_roi_count
        else None,
        "zero_customer_pay_count": zero_customer_pay_count,
        "follow_up_completed_roi_count": follow_up_completed_roi_count,
        "avg_mileage_zero_customer_pay": round(zero_cp_mileage_sum / zero_customer_pay_mileage_count)
        if zero_customer_pay_mileage_count
        else None,
        "zero_customer_pay_mileage_count": zero_customer_pay_mileage_count,
    }


def _booked_ids(
    recalls: pd.DataFrame,
    calls: pd.DataFrame | None,
    activity: pd.DataFrame | None,
    *,
    start: date,
    end: date,
    brandy_only: bool = False,
) -> set[str]:
    ids: set[str] = set()
    named_call: set[str] = set()
    named_activity: set[str] = set()

    if calls is not None and not calls.empty:
        for _, row in calls.iterrows():
            if str(row.get("outcome") or "").strip() != "scheduled":
                continue
            if not _date_in_range(row.get("created_at"), start, end):
                continue
            rid = str(row.get("recall_id") or "").strip()
            if not rid:
                continue
            agent = str(row.get("agent") or "").strip()
            if agent and agent != "Unassigned":
                named_call.add(rid)
            if brandy_only and not _is_brandy(agent):
                continue
            ids.add(rid)

    if activity is not None and not activity.empty:
        for _, row in activity.iterrows():
            if str(row.get("type") or "").strip() != "status_change":
                continue
            detail = _event_detail(row)
            if str(detail.get("to") or "").strip() != "scheduled":
                continue
            if not _date_in_range(row.get("at"), start, end):
                continue
            rid = str(row.get("recall_id") or "").strip()
            if not rid:
                continue
            agent = str(row.get("agent") or "").strip()
            if agent and agent != "Unassigned":
                named_activity.add(rid)
            if brandy_only and not _is_brandy(agent):
                continue
            ids.add(rid)

    if recalls is not None and not recalls.empty:
        for _, row in recalls.iterrows():
            if str(row.get("status") or "").strip() != "scheduled":
                continue
            extra = _extra(row)
            if not extra.get(APPOINTMENT_DATE_KEY):
                continue
            if not _date_in_range(row.get("status_updated_at"), start, end):
                continue
            rid = str(row.get("id") or "").strip()
            if not rid or rid in named_call or rid in named_activity:
                continue
            if brandy_only and not _is_brandy(str(row.get("assigned_agent") or "")):
                continue
            ids.add(rid)
    return ids


def _visit_status(statuses: list[str]) -> str:
    rank = {
        "scheduled": 0,
        "no_show": 1,
        "completed": 2,
        "follow_up_completed": 2,
        "declined": 3,
    }
    best = statuses[0] if statuses else "not_contacted"
    best_rank = rank.get(best, 4)
    for status in statuses[1:]:
        current = rank.get(status, 4)
        if current < best_rank:
            best = status
            best_rank = current
    return best


def compute_show_rate(
    recalls: pd.DataFrame,
    calls: pd.DataFrame | None,
    activity: pd.DataFrame | None,
    *,
    start: date,
    end: date,
) -> dict[str, Any]:
    agent_label = "Brandy Sistrunk"
    booked = _booked_ids(recalls, calls, activity, start=start, end=end, brandy_only=True)
    by_id: dict[str, pd.Series] = {}
    if recalls is not None and not recalls.empty:
        for _, row in recalls.iterrows():
            rid = str(row.get("id") or "").strip()
            if rid:
                by_id[rid] = row

    visits: dict[str, list[str]] = {}
    for rid in booked:
        row = by_id.get(rid)
        if row is None:
            continue
        extra = _extra(row)
        visits.setdefault(_visit_key(row, extra), []).append(str(row.get("status") or "").strip())

    showed = 0
    no_show = 0
    open_count = 0
    for statuses in visits.values():
        status = _visit_status(statuses)
        if status in COMPLETED_STATUSES:
            showed += 1
        elif status == "no_show":
            no_show += 1
        elif status == "scheduled":
            open_count += 1

    decided = showed + no_show
    rate = round((showed / decided) * 1000) / 10 if decided else None
    booked_count = len(visits)
    if booked_count == 0:
        hint = f"No bookings by {agent_label} in this period"
    elif rate is None:
        hint = (
            f"{agent_label} · {open_count} still open"
            if open_count
            else f"{agent_label} · none kept or no-show yet"
        )
    else:
        parts = [f"{showed} showed", f"{no_show} no-show"]
        if open_count:
            parts.append(f"{open_count} open")
        hint = f"{agent_label} · {' · '.join(parts)}"
    return {
        "agent_label": agent_label,
        "rate": rate,
        "showed": showed,
        "no_show": no_show,
        "open": open_count,
        "booked": booked_count,
        "hint": hint,
    }


def _first_status_times(activity: pd.DataFrame | None, to_status: str) -> dict[str, Any]:
    first: dict[str, Any] = {}
    if activity is None or activity.empty:
        return first
    for _, row in activity.iterrows():
        if str(row.get("type") or "").strip() != "status_change":
            continue
        detail = _event_detail(row)
        if str(detail.get("to") or "").strip() != to_status:
            continue
        rid = str(row.get("recall_id") or "").strip()
        at = row.get("at")
        if not rid or at is None:
            continue
        prev = first.get(rid)
        if prev is None:
            first[rid] = at
            continue
        prev_d, at_d = _as_date(prev), _as_date(at)
        if prev_d and at_d and at_d < prev_d:
            first[rid] = at
    return first


def compute_period_reporting(
    recalls: pd.DataFrame,
    activity: pd.DataFrame | None,
    *,
    start: date,
    end: date,
) -> dict[str, Any]:
    completed_all = 0
    follow_up_done_all = 0
    completed_in_range = 0
    follow_up_needed = 0
    follow_up_done = 0
    if recalls is None or recalls.empty:
        return {
            "recalls_completed": 0,
            "recalls_completed_all_time": 0,
            "follow_up_needed": 0,
            "follow_up_done": 0,
            "follow_up_done_all_time": 0,
            "follow_up_eligible_all_time": 0,
        }

    completed_times = _first_status_times(activity, "completed")
    follow_times = _first_status_times(activity, "follow_up_completed")

    for _, row in recalls.iterrows():
        rid = str(row.get("id") or "").strip()
        status = str(row.get("status") or "").strip()
        if status in COMPLETED_STATUSES:
            completed_all += 1
        if status == "follow_up_completed":
            follow_up_done_all += 1

        completed_at = completed_times.get(rid)
        if completed_at is None and status in COMPLETED_STATUSES:
            completed_at = row.get("completed_at") or row.get("status_updated_at")
        if _date_in_range(completed_at, start, end):
            completed_in_range += 1
            if status == "completed":
                follow_up_needed += 1

        follow_at = follow_times.get(rid)
        if follow_at is None and status == "follow_up_completed":
            follow_at = row.get("status_updated_at")
        if _date_in_range(follow_at, start, end):
            follow_up_done += 1

    return {
        "recalls_completed": completed_in_range,
        "recalls_completed_all_time": completed_all,
        "follow_up_needed": follow_up_needed,
        "follow_up_done": follow_up_done,
        "follow_up_done_all_time": follow_up_done_all,
        "follow_up_eligible_all_time": completed_all,
    }


def build_recall_appointment_dashboard(
    recalls: pd.DataFrame,
    calls: pd.DataFrame | None,
    activity: pd.DataFrame | None,
    *,
    start: date,
    end: date,
    range_label: str,
) -> dict[str, Any]:
    roi = compute_appointment_roi(recalls, start=start, end=end)
    show = compute_show_rate(recalls, calls, activity, start=start, end=end)
    period = compute_period_reporting(recalls, activity, start=start, end=end)
    return {
        **roi,
        **period,
        "show_rate": show.get("rate"),
        "show_rate_hint": show.get("hint") or "",
        "showed": show.get("showed") or 0,
        "no_show": show.get("no_show") or 0,
        "open_bookings": show.get("open") or 0,
        "booked": show.get("booked") or 0,
        "agent_label": show.get("agent_label") or "Brandy Sistrunk",
        "range_label": range_label,
        "warranty_labor_rate": WARRANTY_LABOR_RATE,
        "customer_pay_labor_rate": CUSTOMER_PAY_LABOR_RATE,
        "gross_profit_rate": APPOINTMENT_GROSS_PROFIT_RATE,
    }
