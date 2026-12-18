"""Maintenance list metrics for Ops Command mobile — mirrors RecallPulse dashboard KPIs."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from jarvis.recall_pulse_snapshot import _paginated_table, _safe_table_load
from jarvis.supabase_client import get_recallpulse_client


# Mirrors recall-pulse NO_FOLLOW_UP + scheduled + no_show
CALL_QUEUE_EXCLUDED = frozenset(
    {
        "completed",
        "no_longer_owns",
        "incorrect_contact",
        "invalid",
        "no_services_available",
        "not_due_for_service",
        "scheduled",
        "no_show",
    }
)

STATUS_LABELS = {
    "not_contacted": "Not contacted",
    "attempted": "Attempted",
    "contacted": "Contacted",
    "scheduled": "Scheduled",
    "completed": "Completed",
    "declined": "Declined",
    "invalid": "Invalid",
    "no_longer_owns": "No longer owns",
    "incorrect_contact": "Incorrect contact",
    "no_services_available": "No services available",
    "not_due_for_service": "Not due for service",
    "no_show": "No show",
}


def _customer_key(row: pd.Series) -> str:
    phone = "".join(ch for ch in str(row.get("phone") or "") if ch.isdigit())
    if len(phone) >= 7:
        return f"phone:{phone}"
    vin = str(row.get("vin") or "").strip().upper()
    if vin:
        return f"vin:{vin}"
    return f"id:{row.get('id', '')}"


def _in_call_queue(status: str) -> bool:
    return str(status or "").strip() not in CALL_QUEUE_EXCLUDED


def _weekday_count(start: date, end: date) -> int:
    if end < start:
        return 0
    days = 0
    cur = start
    while cur <= end:
        if cur.weekday() < 5:
            days += 1
        cur += timedelta(days=1)
    return max(days, 1)


def _as_date(value: Any) -> date | None:
    """Coerce to datetime.date; never return pandas NaT (breaks date compares)."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    if isinstance(value, datetime):
        try:
            out = value.date()
        except Exception:
            return None
    elif type(value) is date:
        out = value
    else:
        try:
            parsed = pd.to_datetime(value, errors="coerce")
            if pd.isna(parsed):
                return None
            out = parsed.date()
        except Exception:
            return None

    # pd.Timestamp('NaT').date() returns NaT, which is not a real date
    try:
        if out is None or pd.isna(out) or type(out) is not date:
            return None
    except (TypeError, ValueError):
        return None
    return out


def _date_in_range(value: Any, start: date, end: date) -> bool:
    d = _as_date(value)
    if d is None:
        return False
    return start <= d <= end


def load_maintenance_list(supabase, *, limit: int = 20000) -> pd.DataFrame:
    return load_workflow_list(supabase, "maintenance_list", limit=limit)


def load_first_year_inactive_list(supabase, *, limit: int = 20000) -> pd.DataFrame:
    return load_workflow_list(supabase, "first_year_inactive_list", limit=limit)


def load_workflow_list(supabase, table: str, *, limit: int = 20000) -> pd.DataFrame:
    return _paginated_table(
        supabase,
        table,
        order_col="imported_at",
        max_rows=limit,
    )


def compute_maintenance_metrics(
    lines: pd.DataFrame,
    call_logs: pd.DataFrame | None,
    *,
    start_date: date,
    end_date: date,
) -> dict[str, Any]:
    empty = {
        "imported_lines": 0,
        "customers_ready": 0,
        "calls_in_range": 0,
        "calls_total": 0,
        "booked_in_range": 0,
        "booked_total": 0,
        "completed_in_range": 0,
        "completed_total": 0,
        "follow_up_done_in_range": 0,
        "follow_up_done_total": 0,
        "follow_up_eligible_total": 0,
        "avg_calls_per_day": 0.0,
        "avg_appointments_per_day": 0.0,
        "workdays": 1,
        "no_longer_owns": 0,
        "incorrect_contact": 0,
        "no_services_available": 0,
        "not_due_for_service": 0,
        "still_scheduled": 0,
        "no_show": 0,
        "by_status": [],
        "by_agent": [],
        "report_period_label": "",
        "has_data": False,
        "error": "",
    }
    if lines is None or lines.empty:
        empty["error"] = "No maintenance list rows in RecallPulse yet."
        return empty

    df = lines.copy()
    if "status" not in df.columns:
        df["status"] = "not_contacted"
    df["status"] = df["status"].fillna("not_contacted").astype(str).str.strip()
    df["_customer_key"] = df.apply(_customer_key, axis=1)

    for col in ("status_updated_at", "completed_at", "last_contact_at", "imported_at"):
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")

    queue_mask = df["status"].map(_in_call_queue)
    queue_customers = df.loc[queue_mask, "_customer_key"].nunique()

    line_ids = set(df["id"].astype(str)) if "id" in df.columns else set()

    calls = call_logs.copy() if call_logs is not None and not call_logs.empty else pd.DataFrame()
    if not calls.empty and "recall_id" in calls.columns:
        calls = calls[calls["recall_id"].astype(str).isin(line_ids)].copy()
        if "created_at" in calls.columns:
            calls["created_at"] = pd.to_datetime(calls["created_at"], errors="coerce")
    else:
        calls = pd.DataFrame()

    calls_total = len(calls)
    calls_in_range = 0
    if not calls.empty and "created_at" in calls.columns:
        calls_in_range = int(
            sum(1 for value in calls["created_at"] if _date_in_range(value, start_date, end_date))
        )

    def customers_with_status(status: str) -> int:
        return int(df.loc[df["status"] == status, "_customer_key"].nunique())

    def lines_with_status(status: str) -> int:
        return int((df["status"] == status).sum())

    def in_range_status_count(status: str, date_col: str) -> int:
        if date_col not in df.columns:
            return 0
        subset = df[df["status"] == status]
        return int(
            sum(1 for _, row in subset.iterrows() if _date_in_range(row.get(date_col), start_date, end_date))
        )

    booked_total = lines_with_status("scheduled")
    booked_in_range = in_range_status_count("scheduled", "status_updated_at")
    # Also count call outcomes of "scheduled" in range when present
    if not calls.empty and "outcome" in calls.columns and "created_at" in calls.columns:
        for _, row in calls.iterrows():
            if str(row.get("outcome") or "").strip() != "scheduled":
                continue
            if _date_in_range(row.get("created_at"), start_date, end_date):
                booked_in_range += 1

    completed_total = lines_with_status("completed")
    completed_in_range = in_range_status_count("completed", "completed_at")
    if completed_in_range == 0:
        completed_in_range = in_range_status_count("completed", "status_updated_at")

    # Follow-up done: activity/status heuristic — use lines with completed + last_contact after complete
    follow_eligible = completed_total
    follow_done_total = 0
    follow_done_in_range = 0
    if "extra" in df.columns:
        # optional; leave zeros if not structured
        pass

    workdays = _weekday_count(start_date, end_date)
    avg_calls = round((calls_in_range / workdays) * 10) / 10
    avg_appts = round((booked_in_range / workdays) * 10) / 10

    by_status = (
        df.groupby("status", dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values("count", ascending=False)
    )
    by_status_rows = [
        {
            "status": STATUS_LABELS.get(str(row["status"]), str(row["status"])),
            "count": int(row["count"]),
        }
        for _, row in by_status.iterrows()
    ]

    by_agent_rows: list[dict[str, Any]] = []
    if "assigned_agent" in df.columns:
        agents = df["assigned_agent"].fillna("").astype(str).str.strip().replace("", "Unassigned")
        agent_df = df.assign(_agent=agents)
        for agent, group in agent_df.groupby("_agent"):
            agent_ids = set(group["id"].astype(str)) if "id" in group.columns else set()
            agent_calls = 0
            if not calls.empty and "agent" in calls.columns:
                agent_calls = int(
                    (calls["agent"].fillna("").astype(str).str.strip() == agent).sum()
                )
            elif not calls.empty and "recall_id" in calls.columns:
                agent_calls = int(calls["recall_id"].astype(str).isin(agent_ids).sum())
            by_agent_rows.append(
                {
                    "agent": str(agent),
                    "lines": int(len(group)),
                    "calls": agent_calls,
                    "completed": int((group["status"] == "completed").sum()),
                    "scheduled": int((group["status"] == "scheduled").sum()),
                }
            )
        by_agent_rows.sort(key=lambda r: (r["calls"], r["lines"]), reverse=True)

    label = f"{start_date.strftime('%b %d, %Y')} – {end_date.strftime('%b %d, %Y')}"
    return {
        "imported_lines": int(len(df)),
        "customers_ready": int(queue_customers),
        "calls_in_range": int(calls_in_range),
        "calls_total": int(calls_total),
        "booked_in_range": int(booked_in_range),
        "booked_total": int(booked_total),
        "completed_in_range": int(completed_in_range),
        "completed_total": int(completed_total),
        "follow_up_done_in_range": int(follow_done_in_range),
        "follow_up_done_total": int(follow_done_total),
        "follow_up_eligible_total": int(follow_eligible),
        "avg_calls_per_day": float(avg_calls),
        "avg_appointments_per_day": float(avg_appts),
        "workdays": int(workdays),
        "no_longer_owns": customers_with_status("no_longer_owns"),
        "incorrect_contact": customers_with_status("incorrect_contact"),
        "no_services_available": customers_with_status("no_services_available"),
        "not_due_for_service": customers_with_status("not_due_for_service"),
        "still_scheduled": lines_with_status("scheduled"),
        "no_show": customers_with_status("no_show"),
        "by_status": by_status_rows[:12],
        "by_agent": by_agent_rows[:12],
        "report_period_label": label,
        "has_data": True,
        "error": "",
    }


def build_maintenance_mobile_snapshot(
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    call_logs: pd.DataFrame | None = None,
) -> dict[str, Any]:
    return build_workflow_list_mobile_snapshot(
        table="maintenance_list",
        empty_error="No maintenance list rows in RecallPulse yet.",
        start_date=start_date,
        end_date=end_date,
        call_logs=call_logs,
    )


def build_first_year_inactive_mobile_snapshot(
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    call_logs: pd.DataFrame | None = None,
) -> dict[str, Any]:
    return build_workflow_list_mobile_snapshot(
        table="first_year_inactive_list",
        empty_error="No first-year inactive list rows in RecallPulse yet.",
        start_date=start_date,
        end_date=end_date,
        call_logs=call_logs,
    )


def build_workflow_list_mobile_snapshot(
    *,
    table: str,
    empty_error: str,
    start_date: date | None = None,
    end_date: date | None = None,
    call_logs: pd.DataFrame | None = None,
) -> dict[str, Any]:
    today = date.today()
    start = start_date or today
    end = end_date or today
    if start > end:
        start, end = end, start

    client = get_recallpulse_client()
    if client is None:
        return {
            **compute_maintenance_metrics(pd.DataFrame(), None, start_date=start, end_date=end),
            "error": "RecallPulse Supabase is not configured.",
            "has_data": False,
        }

    lines, err = _safe_table_load(
        table,
        lambda: load_workflow_list(client, table),
    )
    if lines is None or lines.empty:
        metrics = compute_maintenance_metrics(pd.DataFrame(), None, start_date=start, end_date=end)
        metrics["error"] = err or empty_error
        metrics["has_data"] = False
        return metrics

    metrics = compute_maintenance_metrics(lines, call_logs, start_date=start, end_date=end)
    if err and not metrics.get("has_data"):
        metrics["error"] = err
    elif err:
        metrics["error"] = err
    return metrics
