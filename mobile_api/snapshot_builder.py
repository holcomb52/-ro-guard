"""Build JSON snapshot for Ops Command mobile app (same metrics as JARVIS)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

import pandas as pd

from jarvis.app_links import (
    FIXED_OPS_HUB_URL,
    RECALLPULSE_URL,
    RO_GUARD_URL,
    resolve_fixed_ops_hub_url,
    resolve_recallpulse_url,
    resolve_ro_guard_url,
)
from jarvis.morning_brief import build_static_brief

SNAPSHOT_SCHEMA_VERSION = 6
from jarvis.mobile_date_filters import (
    default_month_to_date,
    filter_frame_by_date_column,
    parse_iso_date,
    prepare_review_bundle,
)
from jarvis.appointment_dashboard import build_recall_appointment_dashboard
from jarvis.maintenance_snapshot import (
    build_first_year_inactive_mobile_snapshot,
    build_maintenance_mobile_snapshot,
)
from jarvis.popps_snapshot import (
    hydrate_daze_in_report,
    list_popps_month_options,
    resolve_popps_entry_for_month,
    resolve_trusted_popps_entry,
)
from jarvis.recall_pulse_snapshot import compute_declined_metrics, compute_recall_metrics
from jarvis.supabase_client import (
    get_client,
    load_popps_bundle,
    load_recall_pulse_full_bundle,
    load_review_dataframe,
)


def _df_records(df: pd.DataFrame | None, *, limit: int = 12) -> list[dict[str, Any]]:
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return []
    out = df.head(limit).copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = out[col].astype(str)
    return out.where(pd.notnull(out), None).to_dict(orient="records")


def _metric_numbers(metrics: dict) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in metrics.items():
        if isinstance(value, pd.DataFrame):
            continue
        if isinstance(value, (int, float, str, bool)) or value is None:
            clean[key] = value
    return clean


def _popps_daze(popps_entry: dict | None) -> str:
    if not popps_entry:
        return ""
    report = popps_entry.get("report") if isinstance(popps_entry.get("report"), dict) else {}
    daze = report.get("daze") if isinstance(report.get("daze"), dict) else {}
    return str(daze.get("dealership_may") or "").strip()


def _popps_summary_rows(rows: list | None, *, limit: int = 10) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in (rows or [])[:limit]:
        if not isinstance(row, dict):
            continue
        code = str(row.get("labor_operation_code") or "").strip()
        desc = str(row.get("repair_description") or "").strip()
        label = f"{code} {desc}".strip() or "—"
        out.append(
            {
                "label": label[:56],
                "labor_operation_code": code,
                "repair_description": desc,
                "conditions": str(row.get("total_conditions") or row.get("conditions") or "—"),
                "march": str(
                    row.get("march_percent") or row.get("march_group_value") or "—"
                ),
                "april": str(
                    row.get("april_percent") or row.get("april_group_value") or "—"
                ),
                "may": str(
                    row.get("may_percent")
                    or row.get("may_group_value")
                    or row.get("may_expense")
                    or "—"
                ),
            }
        )
    return out


def _popps_period(popps_entry: dict | None) -> str:
    if not popps_entry:
        return ""
    for key in ("display_label", "period_label", "label"):
        val = str(popps_entry.get(key) or "").strip()
        if val:
            return val
    report = popps_entry.get("report") if isinstance(popps_entry.get("report"), dict) else {}
    return str(report.get("period") or report.get("displaying") or "").strip()


def _attention_items(metrics: dict, recall_metrics: dict, recall_declined_metrics: dict) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    pending = int(metrics.get("pending_outcome_count", 0))
    if pending:
        items.append(
            {
                "severity": "warn",
                "label": f"{pending} claim(s) pending OEM outcome",
            }
        )
    rejected = int(metrics.get("rejected_count", 0))
    if rejected:
        items.append({"severity": "warn", "label": f"{rejected} rejection(s) on record"})
    needs = int(metrics.get("needs_review_count", 0))
    if needs:
        items.append({"severity": "danger", "label": f"{needs} RO(s) flagged needs review"})
    open_recalls = int(recall_metrics.get("open_recalls", 0))
    if open_recalls:
        items.append(
            {
                "severity": "info",
                "label": f"{open_recalls:,} open recalls need follow-up",
            }
        )
    open_declined = float(recall_declined_metrics.get("open_declined_dollars", 0))
    if open_declined > 0:
        items.append(
            {
                "severity": "info",
                "label": f"${open_declined:,.0f} open declined dollars",
            }
        )
    return items


def build_mobile_snapshot(
    *,
    ro_from: str | None = None,
    ro_to: str | None = None,
    recall_from: str | None = None,
    recall_to: str | None = None,
    maint_from: str | None = None,
    maint_to: str | None = None,
    fyi_from: str | None = None,
    fyi_to: str | None = None,
    popps_month: str | None = None,
) -> dict[str, Any]:
    df, ro_err = load_review_dataframe()

    ro_start = parse_iso_date(ro_from)
    ro_end = parse_iso_date(ro_to)
    if ro_start is None or ro_end is None:
        ro_start, ro_end = default_month_to_date()
    if ro_start > ro_end:
        ro_start, ro_end = ro_end, ro_start

    scoped_df, metrics, period_label = prepare_review_bundle(
        df, start_date=ro_start, end_date=ro_end
    )
    if df.empty:
        metrics = {}
        period_label = ""

    client = get_client()
    if client is None:
        popps_entry, popps_library, popps_reviews, popps_err = None, {}, {}, "Supabase not configured"
    else:
        popps_entry, popps_library, popps_reviews, popps_err = load_popps_bundle()

    popps_notes: list[str] = []
    month_options = list_popps_month_options(popps_library)
    selected_month = str(popps_month or "").strip()
    if selected_month:
        picked = resolve_popps_entry_for_month(popps_library, selected_month)
        if picked:
            popps_entry = picked
            popps_err = ""
            popps_notes.append(f"Showing POPPS report for **{selected_month}**.")
        else:
            popps_err = f"No POPPS report found for {selected_month}."
    else:
        trusted_popps, _, popps_notes = resolve_trusted_popps_entry(
            popps_entry, None, library=popps_library
        )
        if trusted_popps:
            popps_entry = trusted_popps
            popps_err = ""
        elif popps_notes:
            popps_err = " · ".join(n.replace("**", "") for n in popps_notes)

    (
        recall_recalls,
        recall_calls,
        recall_activity,
        recall_declined,
        recall_metrics,
        recall_declined_metrics,
        recall_err,
    ) = load_recall_pulse_full_bundle()

    # Keep full frames for ROI / show-rate (attributed to close date, not import date)
    # and for maintenance / first-year range metrics (before recall date filter).
    full_recalls = recall_recalls.copy() if recall_recalls is not None else pd.DataFrame()
    full_calls = recall_calls.copy() if recall_calls is not None else pd.DataFrame()
    full_activity = recall_activity.copy() if recall_activity is not None else pd.DataFrame()
    maintenance_call_logs = full_calls.copy() if not full_calls.empty else None
    fyi_call_logs = full_calls.copy() if not full_calls.empty else None

    recall_start = parse_iso_date(recall_from)
    recall_end = parse_iso_date(recall_to)
    if recall_start is None or recall_end is None:
        recall_start, recall_end = default_month_to_date()
    if recall_start > recall_end:
        recall_start, recall_end = recall_end, recall_start

    recall_label = f"{recall_start.strftime('%b %d, %Y')} – {recall_end.strftime('%b %d, %Y')}"
    try:
        appointment_dashboard = build_recall_appointment_dashboard(
            full_recalls,
            full_calls,
            full_activity,
            start=recall_start,
            end=recall_end,
            range_label=recall_label,
        )
    except Exception as exc:
        appointment_dashboard = {"error": str(exc)}

    recall_recalls = filter_frame_by_date_column(
        recall_recalls, start_date=recall_start, end_date=recall_end, column="imported_at"
    )
    recall_declined = filter_frame_by_date_column(
        recall_declined, start_date=recall_start, end_date=recall_end, column="imported_at"
    )
    recall_calls = filter_frame_by_date_column(
        recall_calls, start_date=recall_start, end_date=recall_end, column="created_at"
    )
    recall_activity = filter_frame_by_date_column(
        recall_activity, start_date=recall_start, end_date=recall_end, column="at"
    )
    if not recall_recalls.empty or not recall_declined.empty:
        team_agents = None
        if isinstance(recall_metrics, dict):
            team_agents = recall_metrics.pop("_team_agents", None)
        recall_metrics = (
            compute_recall_metrics(
                recall_recalls,
                recall_calls,
                recall_activity,
                recall_declined,
                appointment_recalls=full_recalls,
                team_agents=team_agents if isinstance(team_agents, pd.DataFrame) else None,
                range_start=recall_start,
                range_end=recall_end,
            )
            if not recall_recalls.empty
            else {}
        )
        recall_declined_metrics = (
            compute_declined_metrics(recall_declined, recall_calls, recall_activity)
            if not recall_declined.empty
            else {}
        )
        recall_metrics = recall_metrics or {}
        recall_declined_metrics = recall_declined_metrics or {}
        recall_metrics.pop("_team_agents", None)
        recall_metrics["report_period_label"] = recall_label
        recall_declined_metrics["report_period_label"] = recall_label
    elif isinstance(recall_metrics, dict):
        recall_metrics.pop("_team_agents", None)

    maint_start = parse_iso_date(maint_from)
    maint_end = parse_iso_date(maint_to)
    if maint_start is None or maint_end is None:
        # Maintenance dashboard defaults to today (matches RecallPulse UI).
        today = date.today()
        maint_start, maint_end = today, today
    if maint_start > maint_end:
        maint_start, maint_end = maint_end, maint_start
    try:
        maintenance = build_maintenance_mobile_snapshot(
            start_date=maint_start,
            end_date=maint_end,
            call_logs=maintenance_call_logs,
        )
    except Exception as exc:
        maintenance = {
            "has_data": False,
            "error": str(exc),
            "imported_lines": 0,
            "customers_ready": 0,
            "report_period_label": f"{maint_start.strftime('%b %d, %Y')} – {maint_end.strftime('%b %d, %Y')}",
        }

    fyi_start = parse_iso_date(fyi_from)
    fyi_end = parse_iso_date(fyi_to)
    if fyi_start is None or fyi_end is None:
        today = date.today()
        fyi_start, fyi_end = today, today
    if fyi_start > fyi_end:
        fyi_start, fyi_end = fyi_end, fyi_start
    try:
        first_year_inactive = build_first_year_inactive_mobile_snapshot(
            start_date=fyi_start,
            end_date=fyi_end,
            call_logs=fyi_call_logs,
        )
    except Exception as exc:
        first_year_inactive = {
            "has_data": False,
            "error": str(exc),
            "imported_lines": 0,
            "customers_ready": 0,
            "report_period_label": f"{fyi_start.strftime('%b %d, %Y')} – {fyi_end.strftime('%b %d, %Y')}",
        }

    ro_url, _ = resolve_ro_guard_url()
    rp_url, _ = resolve_recallpulse_url()
    foh_url, _ = resolve_fixed_ops_hub_url()

    daze = _popps_daze(popps_entry)
    brief = build_static_brief(metrics) if metrics else "No review data loaded yet."

    outcomes = [
        {"outcome": "First-pass paid", "count": int(metrics.get("first_pass_count", 0))},
        {"outcome": "Rejected", "count": int(metrics.get("rejected_count", 0))},
        {
            "outcome": "Paid after rejection",
            "count": int(metrics.get("paid_after_rejection_count", 0)),
        },
        {"outcome": "Pending", "count": int(metrics.get("pending_outcome_count", 0))},
    ]

    popps_report: dict[str, Any] = {}
    if popps_entry and isinstance(popps_entry.get("report"), dict):
        popps_report = hydrate_daze_in_report(popps_entry["report"])

    total_reviews = int(metrics.get("total_review_count", len(df) if df is not None and not df.empty else 0))

    payload = {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "home": {
            "review_count": int(metrics.get("review_count", 0)),
            "total_review_count": total_reviews,
            "report_scope": str(metrics.get("report_scope", "month_to_date")),
            "report_period_label": period_label or str(metrics.get("report_period_label", "")),
            "protected_value": float(metrics.get("protected_value", 0)),
            "first_pass_pct_resolved": float(metrics.get("first_pass_pct_resolved", 0)),
            "pending_outcome_count": int(metrics.get("pending_outcome_count", 0)),
            "open_recalls": int(recall_metrics.get("open_recalls", 0)),
            "declined_dollars": float(recall_declined_metrics.get("gross_declined_dollars", 0)),
            "declined_lines": int(recall_declined_metrics.get("line_count", 0)),
            "popps_daze": daze,
            "morning_brief": brief,
            "attention": _attention_items(metrics, recall_metrics, recall_declined_metrics),
        },
        "ro_guard": {
            "metrics": _metric_numbers(metrics),
            "report_period_label": period_label or str(metrics.get("report_period_label", "")),
            "report_scope": str(metrics.get("report_scope", "month_to_date")),
            "outcomes": outcomes,
            "weekly_trend": _df_records(metrics.get("weekly_trend"), limit=12),
            "advisors": _df_records(metrics.get("advisor_summary"), limit=10),
            "rejection_reasons": _df_records(metrics.get("rejection_reasons"), limit=10),
            "error": ro_err or "",
        },
        "popps": {
            "period": _popps_period(popps_entry),
            "selected_month": selected_month or (
                month_options[0]["value"] if month_options else ""
            ),
            "available_months": month_options,
            "quarter_label": str(popps_entry.get("quarter_label") or "").strip() if popps_entry else "",
            "file_name": str(popps_entry.get("file_name") or "").strip() if popps_entry else "",
            "dealer_code": str(popps_report.get("dealer_code") or "").strip(),
            "dealer_name": str(popps_report.get("dealer_name") or "").strip(),
            "daze": popps_report.get("daze") if isinstance(popps_report.get("daze"), dict) else {},
            "top_problems": _popps_summary_rows(popps_report.get("top_problems")),
            "early_warning": _popps_summary_rows(popps_report.get("early_warning")),
            "warnings": _popps_summary_rows(popps_report.get("early_warning")),
            "status_notes": list(popps_notes) if popps_notes else [],
            "error": popps_err or "",
            "has_data": bool(popps_entry),
        },
        "recall": {
            "metrics": _metric_numbers(recall_metrics),
            "report_period_label": recall_label,
            "by_status": _df_records(recall_metrics.get("by_status"), limit=10),
            "by_campaign": _df_records(recall_metrics.get("by_campaign"), limit=10),
            "by_agent": _df_records(recall_metrics.get("by_agent"), limit=10),
            "by_outcome": _df_records(recall_metrics.get("by_outcome"), limit=10),
            "appointment": appointment_dashboard,
            "error": recall_err or "",
        },
        "declined": {
            "metrics": _metric_numbers(recall_declined_metrics),
            "report_period_label": recall_label,
            "by_status": _df_records(recall_declined_metrics.get("by_status"), limit=10),
            "by_op_code": _df_records(recall_declined_metrics.get("by_op_code"), limit=10),
            "by_agent": _df_records(recall_declined_metrics.get("by_agent"), limit=10),
            "top_customers": _df_records(recall_declined_metrics.get("top_customers"), limit=8),
            "error": recall_err or "",
        },
        "maintenance": maintenance,
        "first_year_inactive": first_year_inactive,
        "links": {
            "ro_guard": ro_url,
            "recallpulse": rp_url,
            "fixed_ops_hub": foh_url,
        },
    }
    # Counts only. A missing key or a failed read must not fail the snapshot.
    try:
        from jarvis.diagnostic_pods_snapshot import diagnostic_pods_counts_summary

        pods_summary = diagnostic_pods_counts_summary()
    except Exception:
        pods_summary = None
    if isinstance(pods_summary, dict):
        payload["pods"] = pods_summary
    return payload
