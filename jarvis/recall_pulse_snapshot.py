"""Read-only RecallPulse snapshot for JARVIS — mirrors review_snapshot + popps_snapshot pattern."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd

NO_FOLLOW_UP_STATUSES = frozenset(
    {"completed", "no_longer_owns", "incorrect_contact", "invalid"}
)

CONTACTED_STATUSES = frozenset({"contacted", "scheduled", "completed"})

STATUS_LABELS = {
    "not_contacted": "Not contacted",
    "attempted": "Attempted",
    "contacted": "Contacted",
    "scheduled": "Scheduled",
    "completed": "Completed",
    "declined": "Declined",
    "invalid": "Invalid",
    "no_longer_owns": "No longer owns vehicle",
    "incorrect_contact": "Incorrect contact information",
}

OUTCOME_LABELS = {
    "no_answer": "No answer",
    "voicemail": "Voicemail",
    "spoke_owner": "Spoke with owner",
    "wrong_number": "Wrong number",
    "scheduled": "Scheduled",
    "declined": "Declined",
    "callback": "Callback requested",
}


def _needs_follow_up(status: str) -> bool:
    return str(status or "").strip() not in NO_FOLLOW_UP_STATUSES


def _agent_display(name: Any) -> str:
    text = str(name or "").strip()
    return text if text else "Unassigned"


def _agent_key(name: Any) -> str:
    return " ".join(_agent_display(name).lower().split())


def _derive_login_hints(display_name: str) -> list[str]:
    parts = _agent_display(display_name).lower().split()
    if len(parts) < 2:
        return []
    first, last = parts[0], parts[-1]
    hints: list[str] = []
    if first and last:
        hints.append(f"{first[0]}{last}")
        hints.append(f"{first}{last}")
    return hints


def build_agent_alias_map(team_agents: pd.DataFrame | None) -> dict[str, str]:
    """Map login/alias keys → roster display name (mirrors RecallPulse agentAliases)."""
    alias_map: dict[str, str] = {}

    def set_alias(alias: str, display: str) -> None:
        key = _agent_key(alias)
        if not key or key == "unassigned":
            return
        existing = alias_map.get(key)
        if existing and existing != display:
            return
        alias_map[key] = display

    if team_agents is None or team_agents.empty:
        return alias_map

    rows = team_agents.to_dict(orient="records")
    active_rows = [
        row
        for row in rows
        if bool(row.get("active", True))
    ]

    for row in rows:
        display = _agent_display(row.get("name"))
        if display == "Unassigned":
            continue
        set_alias(display, display)
        aliases = row.get("aliases") or []
        if isinstance(aliases, str):
            aliases = [a.strip() for a in aliases.split(",") if a.strip()]
        if isinstance(aliases, list):
            for alias in aliases:
                set_alias(str(alias), display)

    for row in active_rows:
        display = _agent_display(row.get("name"))
        if display == "Unassigned":
            continue
        email = str(row.get("email") or "").strip()
        local = email.split("@")[0].strip().lower() if email else ""
        if local:
            set_alias(local, display)
        for hint in _derive_login_hints(display):
            set_alias(hint, display)

    last_counts: dict[str, int] = {}
    for row in active_rows:
        parts = _agent_display(row.get("name")).lower().split()
        if len(parts) >= 2:
            last = parts[-1]
            last_counts[last] = last_counts.get(last, 0) + 1
    for row in active_rows:
        display = _agent_display(row.get("name"))
        parts = display.lower().split()
        if len(parts) >= 2 and last_counts.get(parts[-1], 0) == 1:
            set_alias(parts[-1], display)

    return alias_map


def resolve_agent_display_name(raw: Any, alias_map: dict[str, str]) -> str:
    display = _agent_display(raw)
    if display == "Unassigned":
        return display
    return alias_map.get(_agent_key(display), display)


def _extra_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip().startswith("{"):
        try:
            import json

            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def _has_appointment_details(row: pd.Series) -> bool:
    extra = _extra_dict(row.get("extra"))
    return bool(str(extra.get("appointment_date") or "").strip()) and bool(
        str(extra.get("appointment_time") or "").strip()
    )


def _appointment_visit_key(row: pd.Series) -> str:
    """VIN + appointment date/time — same visit identity as RecallPulse."""
    extra = _extra_dict(row.get("extra"))
    vin = str(row.get("vin") or "").strip().upper()
    appt_date = str(extra.get("appointment_date") or "").strip()
    appt_time = str(extra.get("appointment_time") or "").strip()
    if vin and appt_date and appt_time:
        return f"vin:{vin}|{appt_date}|{appt_time}"
    if vin and appt_date:
        return f"vin:{vin}|{appt_date}"
    return f"recall:{row.get('id')}"


def _detail_to_scheduled(detail: Any) -> bool:
    if isinstance(detail, dict):
        return str(detail.get("to") or "").strip() == "scheduled"
    if isinstance(detail, str) and detail.strip().startswith("{"):
        try:
            import json

            parsed = json.loads(detail)
            return isinstance(parsed, dict) and str(parsed.get("to") or "").strip() == "scheduled"
        except Exception:
            return False
    return False


def _as_naive_timestamp_series(series: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(series, errors="coerce")
    try:
        if getattr(parsed.dt, "tz", None) is not None:
            return parsed.dt.tz_convert(None)
    except Exception:
        pass
    return parsed


def count_agent_appointments_set(
    recalls: pd.DataFrame,
    call_logs: pd.DataFrame | None,
    activity: pd.DataFrame | None,
    *,
    start_date: Any = None,
    end_date: Any = None,
    alias_map: dict[str, str] | None = None,
) -> pd.DataFrame:
    """
    Match RecallPulse countAgentAppointmentsSetInRange.

    ``call_logs`` / ``activity`` should already be filtered to the report range.
    ``recalls`` should be the full (or wide) recall set so visit keys and the
    assigned-agent fallback still resolve when the recall was imported earlier.
    """
    alias_map = alias_map or {}
    if recalls is None:
        recalls = pd.DataFrame()

    by_id: dict[str, pd.Series] = {}
    if not recalls.empty and "id" in recalls.columns:
        for _, row in recalls.iterrows():
            by_id[str(row.get("id"))] = row

    named_call_ids: set[str] = set()
    named_activity_ids: set[str] = set()
    agent_to_ids: dict[str, set[str]] = {}

    def credit(agent_raw: Any, recall_id: str) -> None:
        rid = str(recall_id or "").strip()
        if not rid:
            return
        display = resolve_agent_display_name(agent_raw, alias_map)
        if display == "Unassigned":
            return
        agent_to_ids.setdefault(display, set()).add(rid)

    if call_logs is not None and not call_logs.empty and "outcome" in call_logs.columns:
        scheduled = call_logs[call_logs["outcome"].astype(str).str.strip() == "scheduled"]
        for _, row in scheduled.iterrows():
            rid = str(row.get("recall_id") or "").strip()
            agent = str(row.get("agent") or "").strip()
            if agent and agent != "Unassigned":
                named_call_ids.add(rid)
            credit(agent, rid)

    if activity is not None and not activity.empty and "type" in activity.columns:
        status_changes = activity[activity["type"].astype(str).str.strip() == "status_change"]
        for _, row in status_changes.iterrows():
            if not _detail_to_scheduled(row.get("detail")):
                continue
            rid = str(row.get("recall_id") or "").strip()
            agent = str(row.get("agent") or "").strip()
            if agent and agent != "Unassigned":
                named_activity_ids.add(rid)
            credit(agent, rid)

    # Fallback: booked via status/date without a named booking agent on call/activity.
    if not recalls.empty and "status" in recalls.columns:
        status_ts = (
            _as_naive_timestamp_series(recalls["status_updated_at"])
            if "status_updated_at" in recalls.columns
            else pd.Series(pd.NaT, index=recalls.index)
        )
        for idx, row in recalls.iterrows():
            if str(row.get("status") or "").strip() != "scheduled":
                continue
            if not _has_appointment_details(row):
                continue
            ts = status_ts.loc[idx] if idx in status_ts.index else pd.NaT
            if pd.isna(ts):
                continue
            day = ts.date() if hasattr(ts, "date") else None
            if day is None:
                continue
            if start_date is not None and day < start_date:
                continue
            if end_date is not None and day > end_date:
                continue
            rid = str(row.get("id") or "").strip()
            if not rid or rid in named_call_ids or rid in named_activity_ids:
                continue
            credit(row.get("assigned_agent"), rid)

    rows: list[dict[str, Any]] = []
    for agent, recall_ids in agent_to_ids.items():
        visit_keys: set[str] = set()
        for rid in recall_ids:
            row = by_id.get(rid)
            if row is not None:
                visit_keys.add(_appointment_visit_key(row))
            else:
                visit_keys.add(f"recall:{rid}")
        rows.append({"agent": agent, "appointments": len(visit_keys)})

    if not rows:
        return pd.DataFrame(columns=["agent", "appointments"])
    return pd.DataFrame(rows).sort_values("appointments", ascending=False)


def _pct(n: float, d: float) -> float:
    if d <= 0:
        return 0.0
    return round((n / d) * 1000) / 10


def _str(value: Any, default: str = "—") -> str:
    text = str(value or "").strip()
    return text if text else default


def _status_label(status: str) -> str:
    return STATUS_LABELS.get(str(status or "").strip(), str(status or "—") or "—")


def _outcome_label(outcome: str) -> str:
    return OUTCOME_LABELS.get(str(outcome or "").strip(), str(outcome or "—") or "—")


def _recallpulse_access_error(exc: Exception) -> str:
    import os

    msg = str(exc).lower()
    has_service_key = bool(os.getenv("RECALLPULSE_SUPABASE_SERVICE_KEY", "").strip())
    if any(
        token in msg
        for token in (
            "connection refused",
            "errno 61",
            "proxyerror",
            "403 forbidden",
            "nodename nor servname",
        )
    ):
        return (
            "RecallPulse could not reach Supabase (network/proxy). "
            "Restart JARVIS from **JARVIS Browser** on your Desktop, then click **Refresh data**. "
            f"Detail: {exc}"
        )
    if any(token in msg for token in ("403", "401", "jwt", "permission", "forbidden", "unauthorized")):
        if has_service_key:
            return (
                "RecallPulse could not reach Supabase with your service key. "
                "Restart JARVIS after editing `jarvis/.env`, confirm the **service_role** secret in "
                "Supabase → Settings → API, then click **Refresh data**. "
                f"Detail: {exc}"
            )
        return (
            "RecallPulse blocked read access (tables require a logged-in user). "
            "Add **RECALLPULSE_SUPABASE_SERVICE_KEY** to `jarvis/.env` — "
            "Supabase → Settings → API → **service_role** secret (local JARVIS only; never deploy or commit)."
        )
    return f"RecallPulse query failed: {exc}"


def _probe_recallpulse_access(supabase) -> str:
    for table in ("declined_service", "recalls"):
        try:
            supabase.table(table).select("id").limit(1).execute()
            return ""
        except Exception:
            continue
    try:
        supabase.table("recalls").select("id").limit(1).execute()
        return ""
    except Exception as exc:
        return _recallpulse_access_error(exc)


def _paginated_table(
    supabase,
    table: str,
    *,
    order_col: str,
    max_rows: int,
    desc: bool = True,
    page_size: int = 1000,
    tie_break_col: str = "id",
) -> pd.DataFrame:
    """Fetch all rows — PostgREST often caps a single request below the true table size."""
    if supabase is None or max_rows <= 0:
        return pd.DataFrame()

    rows: list[dict] = []
    offset = 0
    while offset < max_rows:
        end = min(offset + page_size - 1, max_rows - 1)
        query = (
            supabase.table(table)
            .select("*")
            .order(order_col, desc=desc)
            .order(tie_break_col, desc=desc)
            .range(offset, end)
        )
        response = query.execute()
        batch = response.data or []
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    if "id" in df.columns:
        df = df.drop_duplicates(subset=["id"], keep="last")
    return df


def _safe_table_load(label: str, loader) -> tuple[pd.DataFrame, str]:
    try:
        return loader(), ""
    except Exception as exc:
        return pd.DataFrame(), f"{label}: {exc}"


def load_recalls(supabase, *, limit: int = 20000) -> pd.DataFrame:
    return _paginated_table(
        supabase,
        "recalls",
        order_col="imported_at",
        max_rows=limit,
    )


def load_call_logs(supabase, *, limit: int = 15000) -> pd.DataFrame:
    return _paginated_table(
        supabase,
        "call_logs",
        order_col="created_at",
        max_rows=limit,
    )


def load_activity_log(supabase, *, limit: int = 20000) -> pd.DataFrame:
    return _paginated_table(
        supabase,
        "activity_log",
        order_col="at",
        max_rows=limit,
    )


def load_team_agents(supabase, *, limit: int = 200) -> pd.DataFrame:
    return _paginated_table(
        supabase,
        "team_agents",
        order_col="sort_order",
        max_rows=limit,
        desc=False,
    )


def load_declined_service(supabase, *, limit: int = 20000) -> pd.DataFrame:
    # Smaller pages avoid truncated JSON bodies on large declined_service rows.
    return _paginated_table(
        supabase,
        "declined_service",
        order_col="imported_at",
        max_rows=limit,
        page_size=250,
    )


def _is_warranty_extension_campaign(campaign_id: str) -> bool:
    cid = str(campaign_id or "").strip()
    if not cid:
        return False
    return cid[0].upper() == "X"


def _split_pipe_field(value: str) -> list[str]:
    return [part.strip() for part in str(value or "").split("|")]


def _join_pipe_field(parts: list[str]) -> str:
    return " | ".join(part for part in parts if part)


def _sanitize_recall_row(row: pd.Series) -> pd.Series | None:
    """Drop warranty-extension campaigns — mirrors RecallPulse campaignFilter.ts."""
    recall_id = str(row.get("recall_id") or "")
    recall_description = str(row.get("recall_description") or "")
    campaign = str(row.get("campaign") or "")

    ids = _split_pipe_field(recall_id)
    titles = _split_pipe_field(recall_description)
    campaigns = _split_pipe_field(campaign)
    multi = len(ids) > 1 or len(titles) > 1 or len(campaigns) > 1

    if not multi:
        cid = recall_id.strip() or campaign.strip()
        if not cid or _is_warranty_extension_campaign(cid):
            return None
        return row

    kept_ids: list[str] = []
    kept_titles: list[str] = []
    kept_campaigns: list[str] = []
    length = max(len(ids), len(titles), len(campaigns), 1)
    for i in range(length):
        cid = ids[i] if i < len(ids) else (ids[0] if ids else "")
        if not cid or _is_warranty_extension_campaign(cid):
            continue
        kept_ids.append(cid)
        kept_titles.append(titles[i] if i < len(titles) else (titles[0] if titles else ""))
        camp = campaigns[i] if i < len(campaigns) else (campaigns[0] if campaigns else cid)
        if camp and not _is_warranty_extension_campaign(camp):
            kept_campaigns.append(camp)
        else:
            kept_campaigns.append(cid)

    if not kept_ids:
        return None

    cleaned = row.copy()
    cleaned["recall_id"] = _join_pipe_field(kept_ids)
    cleaned["recall_description"] = _join_pipe_field(kept_titles)
    cleaned["campaign"] = _join_pipe_field(kept_campaigns or kept_ids)
    return cleaned


def _recall_dedupe_key(row: pd.Series) -> str:
    """Same key as RecallPulse dedupeKey — VIN + recall id, not raw row id."""
    vin = str(row.get("vin") or "").strip().upper()
    recall = str(row.get("recall_id") or "").strip().upper()
    if not recall:
        recall = str(row.get("campaign") or "").strip().upper()
    if vin and recall:
        return f"{vin}::{recall}"
    return str(row.get("id") or "")


def normalize_recalls_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()

    sanitized_rows: list[pd.Series] = []
    for _, row in df.iterrows():
        cleaned = _sanitize_recall_row(row)
        if cleaned is not None:
            sanitized_rows.append(cleaned)
    if not sanitized_rows:
        return pd.DataFrame()

    out = pd.DataFrame(sanitized_rows).reset_index(drop=True)
    for col in ("imported_at", "last_contact_at", "first_contact_at", "completed_at", "status_updated_at"):
        if col in out.columns:
            out[col] = pd.to_datetime(out[col], errors="coerce")

    if "status" in out.columns:
        out["status_label"] = out["status"].astype(str).map(_status_label)
        out["needs_follow_up"] = out["status"].astype(str).map(
            lambda s: 1 if _needs_follow_up(s) else 0
        )
        out["is_contacted"] = out["status"].astype(str).map(
            lambda s: 1 if str(s) in CONTACTED_STATUSES else 0
        )
        out["is_completed"] = (out["status"].astype(str) == "completed").astype(int)

    if "vin" in out.columns:
        out["customer_key"] = out["vin"].astype(str).str.strip().str.upper()
    else:
        out["customer_key"] = ""

    # Re-imports create duplicate UUIDs for the same VIN/recall — match RecallPulse mergeAppData.
    out["_dedupe_key"] = out.apply(_recall_dedupe_key, axis=1)
    sort_cols = [c for c in ("imported_at", "id") if c in out.columns]
    if sort_cols:
        out = out.sort_values(sort_cols, ascending=[True] * len(sort_cols), na_position="first")
    out = out.drop_duplicates(subset=["_dedupe_key"], keep="last").drop(columns=["_dedupe_key"])
    return out.reset_index(drop=True)


def normalize_call_logs_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.copy()
    if "created_at" in out.columns:
        out["created_at"] = pd.to_datetime(out["created_at"], errors="coerce")
    if "outcome" in out.columns:
        out["outcome_label"] = out["outcome"].astype(str).map(_outcome_label)
    if "duration_minutes" in out.columns:
        out["duration_minutes"] = pd.to_numeric(out["duration_minutes"], errors="coerce").fillna(0)
    return out


def _declined_line_amount(row: pd.Series) -> float:
    grand = float(row.get("grand_total") or 0)
    if grand > 0:
        return grand
    return float(row.get("est_labor") or 0) + float(row.get("est_parts") or 0)


def _declined_dedupe_key(row: pd.Series) -> str:
    """Same key as RecallPulse declinedDedupeKey — RO + op code, not raw row id."""
    ro = str(row.get("ro_number") or "").strip().upper()
    op = str(row.get("op_code") or "").strip().upper()
    if ro and op:
        return f"{ro}::{op}"
    return str(row.get("id") or "")


def _declined_customer_key(row: pd.Series) -> str:
    phone = "".join(ch for ch in str(row.get("phone") or "") if ch.isdigit())
    if len(phone) >= 7:
        return f"phone:{phone}"
    customer_no = str(row.get("customer_no") or "").strip()
    if customer_no:
        return f"cust:{customer_no}"
    name = str(row.get("owner_name") or "").strip().lower()
    if name:
        return f"name:{name}"
    return f"id:{row.get('id', '')}"


def _counts_toward_declined_dollars(status: str) -> bool:
    return str(status or "").strip() != "scheduled"


def normalize_declined_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()

    out = df.copy()
    for col in ("imported_at", "last_contact_at", "first_contact_at", "completed_at", "status_updated_at"):
        if col in out.columns:
            out[col] = pd.to_datetime(out[col], errors="coerce")
    for col in ("est_labor", "est_parts", "grand_total"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0)

    if "status" in out.columns:
        out["status_label"] = out["status"].astype(str).map(_status_label)
        out["needs_follow_up"] = out["status"].astype(str).map(
            lambda s: 1 if _needs_follow_up(s) else 0
        )
        out["counts_toward_dollars"] = out["status"].astype(str).map(
            lambda s: 1 if _counts_toward_declined_dollars(s) else 0
        )
        out["is_contacted"] = out["status"].astype(str).map(
            lambda s: 1 if str(s) in CONTACTED_STATUSES else 0
        )
        out["is_completed"] = (out["status"].astype(str) == "completed").astype(int)

    out["line_amount"] = out.apply(_declined_line_amount, axis=1)
    out["customer_key"] = out.apply(_declined_customer_key, axis=1)

    # Re-imports create duplicate UUIDs for the same RO/op — match RecallPulse mergeDeclinedData.
    out["_dedupe_key"] = out.apply(_declined_dedupe_key, axis=1)
    sort_cols = [c for c in ("imported_at", "id") if c in out.columns]
    if sort_cols:
        out = out.sort_values(sort_cols, ascending=[True] * len(sort_cols), na_position="first")
    out = out.drop_duplicates(subset=["_dedupe_key"], keep="last").drop(columns=["_dedupe_key"])
    return out.reset_index(drop=True)


def _fmt_money(amount: float) -> str:
    if not amount or amount <= 0:
        return "$0.00"
    return f"${amount:,.2f}"


def compute_declined_metrics(
    declined: pd.DataFrame,
    call_logs: pd.DataFrame | None = None,
    activity: pd.DataFrame | None = None,
) -> dict:
    """Aggregate declined-service KPIs — mirrors RecallPulse declinedMetrics.ts."""
    empty = {
        "line_count": 0,
        "customer_count": 0,
        "open_lines": 0,
        "active_lines": 0,
        "gross_declined_dollars": 0.0,
        "scheduled_recovery_dollars": 0.0,
        "remaining_declined_dollars": 0.0,
        "open_declined_dollars": 0.0,
        "contacted": 0,
        "completed": 0,
        "attempted": 0,
        "scheduled": 0,
        "declined": 0,
        "no_longer_owns": 0,
        "incorrect_contact": 0,
        "invalid": 0,
        "contact_rate": 0.0,
        "schedule_rate": 0.0,
        "completion_rate": 0.0,
        "customer_contact_rate": 0.0,
        "dollar_recovery_rate": 0.0,
        "call_count": 0,
        "by_status": pd.DataFrame(),
        "by_agent": pd.DataFrame(),
        "by_op_code": pd.DataFrame(),
        "by_outcome": pd.DataFrame(),
        "top_customers": pd.DataFrame(),
        "recent_lines": pd.DataFrame(),
    }
    if declined is None or declined.empty:
        return empty

    d = declined
    total_lines = len(d)
    line_ids = set(d["id"].astype(str)) if "id" in d.columns else set()
    open_lines = int(
        ((d["needs_follow_up"] == 1) & (d["counts_toward_dollars"] == 1)).sum()
    ) if {"needs_follow_up", "counts_toward_dollars"}.issubset(d.columns) else 0
    active_lines = int(d["needs_follow_up"].sum()) if "needs_follow_up" in d.columns else 0

    gross_declined_dollars = float(d["line_amount"].sum()) if "line_amount" in d.columns else 0.0
    scheduled_mask = d["status"].astype(str) == "scheduled" if "status" in d.columns else pd.Series(False, index=d.index)
    scheduled_lines = d[scheduled_mask]
    scheduled = len(scheduled_lines)
    scheduled_recovery_dollars = (
        float(scheduled_lines["line_amount"].sum()) if not scheduled_lines.empty and "line_amount" in scheduled_lines.columns else 0.0
    )
    remaining_declined_dollars = max(0.0, gross_declined_dollars - scheduled_recovery_dollars)

    if {"needs_follow_up", "counts_toward_dollars"}.issubset(d.columns):
        open_mask = (d["needs_follow_up"] == 1) & (d["counts_toward_dollars"] == 1)
    else:
        open_mask = pd.Series(False, index=d.index)
    open_declined_dollars = (
        float(d.loc[open_mask, "line_amount"].sum()) if open_mask.any() and "line_amount" in d.columns else 0.0
    )

    contacted = int(d["is_contacted"].sum()) if "is_contacted" in d.columns else 0
    completed = int((d["status"].astype(str) == "completed").sum()) if "status" in d.columns else 0
    attempted = int((d["status"].astype(str) == "attempted").sum()) if "status" in d.columns else 0
    declined_status = int((d["status"].astype(str) == "declined").sum()) if "status" in d.columns else 0
    no_longer_owns = int((d["status"].astype(str) == "no_longer_owns").sum()) if "status" in d.columns else 0
    incorrect_contact = int((d["status"].astype(str) == "incorrect_contact").sum()) if "status" in d.columns else 0
    invalid = int((d["status"].astype(str) == "invalid").sum()) if "status" in d.columns else 0

    customer_count = 0
    customers_contacted = 0
    if "customer_key" in d.columns:
        keys = d["customer_key"].replace("", pd.NA).dropna().unique()
        customer_count = len(keys)
        if "is_contacted" in d.columns and customer_count:
            contacted_by_customer = d.groupby("customer_key", dropna=True)["is_contacted"].max()
            customers_contacted = int((contacted_by_customer > 0).sum())

    by_status = pd.DataFrame()
    if "status_label" in d.columns:
        by_status = (
            d.groupby("status_label", dropna=False)
            .size()
            .reset_index(name="count")
            .rename(columns={"status_label": "status"})
            .sort_values("count", ascending=False)
        )

    declined_calls = pd.DataFrame()
    call_count = 0
    by_outcome = pd.DataFrame()
    if call_logs is not None and not call_logs.empty and line_ids and "recall_id" in call_logs.columns:
        declined_calls = call_logs[call_logs["recall_id"].astype(str).isin(line_ids)].copy()
        call_count = len(declined_calls)
        if "outcome_label" in declined_calls.columns:
            by_outcome = (
                declined_calls.groupby("outcome_label", dropna=False)
                .size()
                .reset_index(name="count")
                .rename(columns={"outcome_label": "outcome"})
                .sort_values("count", ascending=False)
            )

    by_agent = pd.DataFrame()
    if "assigned_agent" in d.columns:
        agents = d["assigned_agent"].fillna("").astype(str).str.strip().replace("", "Unassigned")
        agent_stats = d.assign(_agent=agents).groupby("_agent").agg(
            scheduled=("status", lambda s: int((s.astype(str) == "scheduled").sum())),
            completed=("status", lambda s: int((s.astype(str) == "completed").sum())),
        )
        if not declined_calls.empty and "agent" in declined_calls.columns:
            calls_by_agent = declined_calls["agent"].fillna("").astype(str).str.strip().replace("", "Unassigned").value_counts()
        else:
            calls_by_agent = pd.Series(dtype=int)
        scheduled_dollars = (
            d.assign(_agent=agents)
            .loc[d["status"].astype(str) == "scheduled"]
            .groupby("_agent")["line_amount"]
            .sum()
            if "line_amount" in d.columns and "status" in d.columns
            else pd.Series(dtype=float)
        )
        by_agent = agent_stats.reset_index().rename(columns={"_agent": "agent"})
        by_agent["calls"] = by_agent["agent"].map(calls_by_agent).fillna(0).astype(int)
        by_agent["scheduled_dollars"] = by_agent["agent"].map(scheduled_dollars).fillna(0.0)
        by_agent = by_agent.sort_values("calls", ascending=False)

    by_op_code = pd.DataFrame()
    if "op_code" in d.columns:
        op = d["op_code"].fillna("").astype(str).str.strip().replace("", "Unknown")
        op_desc = d["op_desc"].fillna("").astype(str).str.strip() if "op_desc" in d.columns else pd.Series("", index=d.index)
        op_frame = d.assign(_op=op, _desc=op_desc)
        by_op_code = (
            op_frame.groupby("_op")
            .agg(
                label=("_desc", lambda s: next((x for x in s.astype(str) if str(x).strip()), "Unknown")),
                total=("id", "count"),
                scheduled=("status", lambda s: int((s.astype(str) == "scheduled").sum())),
                dollars=("line_amount", "sum") if "line_amount" in d.columns else ("id", "count"),
            )
            .reset_index()
            .rename(columns={"_op": "op_code"})
            .sort_values("dollars", ascending=False)
            .head(15)
        )

    top_customers = pd.DataFrame()
    if "customer_key" in d.columns:
        rows = []
        for key, group in d.groupby("customer_key", dropna=True):
            open_group = group
            if {"needs_follow_up", "counts_toward_dollars"}.issubset(group.columns):
                open_group = group[(group["needs_follow_up"] == 1) & (group["counts_toward_dollars"] == 1)]
            open_dollars = float(open_group["line_amount"].sum()) if "line_amount" in open_group.columns else 0.0
            open_line_count = len(open_group)
            if open_dollars <= 0 and open_line_count <= 0:
                continue
            name = str(group.iloc[0].get("owner_name") or "Unknown")
            rows.append(
                {
                    "customer_key": key,
                    "name": name,
                    "open_dollars": open_dollars,
                    "open_lines": open_line_count,
                    "total_lines": len(group),
                }
            )
        if rows:
            top_customers = (
                pd.DataFrame(rows)
                .sort_values(["open_dollars", "open_lines"], ascending=False)
                .head(12)
            )

    recent_lines = d.head(20)

    return {
        "line_count": total_lines,
        "customer_count": customer_count,
        "open_lines": open_lines,
        "active_lines": active_lines,
        "gross_declined_dollars": gross_declined_dollars,
        "scheduled_recovery_dollars": scheduled_recovery_dollars,
        "remaining_declined_dollars": remaining_declined_dollars,
        "open_declined_dollars": open_declined_dollars,
        "contacted": contacted,
        "completed": completed,
        "attempted": attempted,
        "scheduled": scheduled,
        "declined": declined_status,
        "no_longer_owns": no_longer_owns,
        "incorrect_contact": incorrect_contact,
        "invalid": invalid,
        "contact_rate": _pct(contacted, total_lines),
        "schedule_rate": _pct(scheduled, total_lines),
        "completion_rate": _pct(completed, total_lines),
        "customer_contact_rate": _pct(customers_contacted, customer_count),
        "dollar_recovery_rate": _pct(scheduled_recovery_dollars, gross_declined_dollars),
        "call_count": call_count,
        "by_status": by_status,
        "by_agent": by_agent,
        "by_op_code": by_op_code,
        "by_outcome": by_outcome,
        "top_customers": top_customers,
        "recent_lines": recent_lines,
    }


def compute_recall_metrics(
    recalls: pd.DataFrame,
    call_logs: pd.DataFrame | None = None,
    activity: pd.DataFrame | None = None,
    declined: pd.DataFrame | None = None,
    *,
    appointment_recalls: pd.DataFrame | None = None,
    team_agents: pd.DataFrame | None = None,
    range_start: Any = None,
    range_end: Any = None,
) -> dict:
    """Aggregate RecallPulse KPIs for dashboards and LLM context."""
    empty = {
        "recall_count": 0,
        "customer_count": 0,
        "open_recalls": 0,
        "contacted": 0,
        "completed": 0,
        "attempted": 0,
        "scheduled": 0,
        "declined": 0,
        "contact_rate": 0.0,
        "completion_rate": 0.0,
        "customer_contact_rate": 0.0,
        "call_count": 0,
        "declined_count": 0,
        "by_status": pd.DataFrame(),
        "by_agent": pd.DataFrame(),
        "by_campaign": pd.DataFrame(),
        "by_outcome": pd.DataFrame(),
        "by_make": pd.DataFrame(),
        "recent_calls": pd.DataFrame(),
        "recent_activity": pd.DataFrame(),
    }
    if recalls is None or recalls.empty:
        return empty

    r = recalls
    total = len(r)
    open_recalls = int(r["needs_follow_up"].sum()) if "needs_follow_up" in r.columns else 0
    contacted = int(r["is_contacted"].sum()) if "is_contacted" in r.columns else 0
    completed = int(r["is_completed"].sum()) if "is_completed" in r.columns else 0
    attempted = int((r["status"] == "attempted").sum()) if "status" in r.columns else 0
    scheduled = int((r["status"] == "scheduled").sum()) if "status" in r.columns else 0
    declined_status = int((r["status"] == "declined").sum()) if "status" in r.columns else 0

    customer_count = 0
    customers_contacted = 0
    if "customer_key" in r.columns:
        keys = r["customer_key"].replace("", pd.NA).dropna().unique()
        customer_count = len(keys)
        if "is_contacted" in r.columns and customer_count:
            contacted_by_customer = (
                r.groupby("customer_key", dropna=True)["is_contacted"].max()
            )
            customers_contacted = int((contacted_by_customer > 0).sum())

    by_status = pd.DataFrame()
    if "status_label" in r.columns:
        by_status = (
            r.groupby("status_label", dropna=False)
            .size()
            .reset_index(name="count")
            .rename(columns={"status_label": "status"})
            .sort_values("count", ascending=False)
        )

    by_agent = pd.DataFrame()
    agent_stats = pd.DataFrame()
    alias_map = build_agent_alias_map(team_agents)

    # Extend aliases from names seen in data (bsistrunk ↔ Brandy Sistrunk, etc.).
    known_names: list[str] = []
    if "assigned_agent" in r.columns:
        known_names.extend(r["assigned_agent"].fillna("").astype(str).tolist())
    if call_logs is not None and not call_logs.empty and "agent" in call_logs.columns:
        known_names.extend(call_logs["agent"].fillna("").astype(str).tolist())
    if activity is not None and not activity.empty and "agent" in activity.columns:
        known_names.extend(activity["agent"].fillna("").astype(str).tolist())
    for raw in known_names:
        display = resolve_agent_display_name(raw, alias_map)
        if display == "Unassigned" or " " not in display:
            continue
        key = _agent_key(display)
        alias_map.setdefault(key, display)
        for hint in _derive_login_hints(display):
            alias_map.setdefault(_agent_key(hint), display)

    if "assigned_agent" in r.columns:
        agents = r["assigned_agent"].map(lambda v: resolve_agent_display_name(v, alias_map))
        agent_stats = r.assign(_agent=agents).groupby("_agent").agg(
            recalls=("id", "count"),
            completed=("is_completed", "sum") if "is_completed" in r.columns else ("id", "count"),
            scheduled_recalls=(
                ("status", lambda s: int((s.astype(str) == "scheduled").sum()))
                if "status" in r.columns
                else ("id", "count")
            ),
        )

    calls_by_agent = pd.Series(dtype=int)
    if call_logs is not None and not call_logs.empty and "agent" in call_logs.columns:
        call_agents = call_logs["agent"].map(lambda v: resolve_agent_display_name(v, alias_map))
        calls_by_agent = call_agents.value_counts()

    appt_source = appointment_recalls if appointment_recalls is not None else r
    appointments_df = count_agent_appointments_set(
        appt_source,
        call_logs,
        activity,
        start_date=range_start,
        end_date=range_end,
        alias_map=alias_map,
    )
    appointments_by_agent = (
        appointments_df.set_index("agent")["appointments"]
        if not appointments_df.empty
        else pd.Series(dtype=int)
    )

    agent_names = sorted(
        set(agent_stats.index if not agent_stats.empty else [])
        | set(calls_by_agent.index)
        | set(appointments_by_agent.index)
    )
    if agent_names:
        rows: list[dict[str, Any]] = []
        for name in agent_names:
            rows.append(
                {
                    "agent": name,
                    "recalls": int(agent_stats.loc[name, "recalls"]) if name in agent_stats.index else 0,
                    "completed": int(agent_stats.loc[name, "completed"]) if name in agent_stats.index else 0,
                    "scheduled_recalls": int(agent_stats.loc[name, "scheduled_recalls"]) if name in agent_stats.index else 0,
                    "calls": int(calls_by_agent.get(name, 0)),
                    "appointments": int(appointments_by_agent.get(name, 0)),
                }
            )
        by_agent = pd.DataFrame(rows).sort_values(["calls", "appointments", "recalls"], ascending=False)

    by_campaign = pd.DataFrame()
    if "campaign" in r.columns:
        camp = r["campaign"].fillna("").astype(str).str.strip().replace("", "—")
        by_campaign = (
            r.assign(_campaign=camp)
            .groupby("_campaign")
            .agg(total=("id", "count"), completed=("is_completed", "sum") if "is_completed" in r.columns else ("id", "count"))
            .reset_index()
            .rename(columns={"_campaign": "campaign"})
            .sort_values("total", ascending=False)
            .head(15)
        )

    by_make = pd.DataFrame()
    if "make" in r.columns:
        makes = r["make"].fillna("").astype(str).str.strip()
        makes = makes[makes != ""]
        if not makes.empty:
            by_make = makes.value_counts().head(10).reset_index()
            by_make.columns = ["make", "count"]

    call_count = len(call_logs) if call_logs is not None and not call_logs.empty else 0
    by_outcome = pd.DataFrame()
    recent_calls = pd.DataFrame()
    if call_logs is not None and not call_logs.empty:
        if "outcome_label" in call_logs.columns:
            by_outcome = (
                call_logs.groupby("outcome_label", dropna=False)
                .size()
                .reset_index(name="count")
                .rename(columns={"outcome_label": "outcome"})
                .sort_values("count", ascending=False)
            )
        recent_calls = call_logs.head(20)

    recent_activity = pd.DataFrame()
    if activity is not None and not activity.empty:
        recent_activity = activity.head(12)

    declined_count = len(declined) if declined is not None and not declined.empty else 0

    return {
        "recall_count": total,
        "customer_count": customer_count,
        "open_recalls": open_recalls,
        "contacted": contacted,
        "completed": completed,
        "attempted": attempted,
        "scheduled": scheduled,
        "declined": declined_status,
        "contact_rate": _pct(contacted, total),
        "completion_rate": _pct(completed, total),
        "customer_contact_rate": _pct(customers_contacted, customer_count),
        "call_count": call_count,
        "declined_count": declined_count,
        "by_status": by_status,
        "by_agent": by_agent,
        "by_campaign": by_campaign,
        "by_outcome": by_outcome,
        "by_make": by_make,
        "recent_calls": recent_calls,
        "recent_activity": recent_activity,
    }


def format_recall_pulse_context(
    recalls: pd.DataFrame,
    metrics: dict,
    *,
    call_logs: pd.DataFrame | None = None,
    activity: pd.DataFrame | None = None,
) -> str:
    """Plain-text RecallPulse snapshot for the local LLM (same role as review + POPPS blocks)."""
    if recalls is None or recalls.empty or not metrics:
        return ""

    lines = [
        "RECALLPULSE DATA SNAPSHOT (recall outreach call center)",
        "======================================================",
        f"Recalls on file: {metrics.get('recall_count', 0):,}",
        f"Unique customers (by VIN): {metrics.get('customer_count', 0):,}",
        f"Open recalls (need follow-up): {metrics.get('open_recalls', 0):,}",
        f"Contacted: {metrics.get('contacted', 0):,} ({metrics.get('contact_rate', 0):.1f}% of recalls)",
        f"Completed: {metrics.get('completed', 0):,} ({metrics.get('completion_rate', 0):.1f}% of recalls)",
        f"Customer contact rate: {metrics.get('customer_contact_rate', 0):.1f}%",
        f"Call logs on file: {metrics.get('call_count', 0):,}",
        f"Declined service records: {metrics.get('declined_count', 0):,}",
        "",
        "STATUS BREAKDOWN",
    ]

    by_status = metrics.get("by_status")
    if isinstance(by_status, pd.DataFrame) and not by_status.empty:
        for _, row in by_status.head(12).iterrows():
            lines.append(f"- {_str(row.get('status'))}: {int(row.get('count', 0)):,}")
    else:
        lines.append("- (none)")

    by_campaign = metrics.get("by_campaign")
    if isinstance(by_campaign, pd.DataFrame) and not by_campaign.empty:
        lines.extend(["", "TOP CAMPAIGNS"])
        for _, row in by_campaign.head(10).iterrows():
            lines.append(
                f"- {_str(row.get('campaign'))}: {int(row.get('total', 0)):,} recalls, "
                f"{int(row.get('completed', 0)):,} completed"
            )

    by_agent = metrics.get("by_agent")
    if isinstance(by_agent, pd.DataFrame) and not by_agent.empty:
        lines.extend(["", "AGENT ACTIVITY"])
        for _, row in by_agent.head(10).iterrows():
            lines.append(
                f"- {_str(row.get('agent'))}: {int(row.get('recalls', 0)):,} recalls assigned, "
                f"{int(row.get('calls', 0)):,} calls logged, "
                f"{int(row.get('appointments', 0)):,} appointments set, "
                f"{int(row.get('completed', 0)):,} completed"
            )

    by_outcome = metrics.get("by_outcome")
    if isinstance(by_outcome, pd.DataFrame) and not by_outcome.empty:
        lines.extend(["", "CALL OUTCOMES (all time on file)"])
        for _, row in by_outcome.head(10).iterrows():
            lines.append(f"- {_str(row.get('outcome'))}: {int(row.get('count', 0)):,}")

    lines.extend(["", "RECENT CALLS (newest first, capped at 15)"])
    recent_calls = metrics.get("recent_calls")
    if isinstance(recent_calls, pd.DataFrame) and not recent_calls.empty:
        for _, row in recent_calls.head(15).iterrows():
            created = row.get("created_at")
            when = ""
            if pd.notna(created):
                when = pd.to_datetime(created).strftime("%Y-%m-%d")
            lines.append(
                f"- {when} | agent {_str(row.get('agent'))} | "
                f"outcome {_str(row.get('outcome_label') or row.get('outcome'))} | "
                f"recall {_str(row.get('recall_id'))}"
            )
    else:
        lines.append("- (none)")

    lines.extend(["", "RECENT ACTIVITY"])
    recent_activity = metrics.get("recent_activity")
    if isinstance(recent_activity, pd.DataFrame) and not recent_activity.empty:
        for _, row in recent_activity.head(10).iterrows():
            at = row.get("at")
            when = ""
            if pd.notna(at):
                when = pd.to_datetime(at, errors="coerce")
                if pd.notna(when):
                    when = when.strftime("%Y-%m-%d %H:%M")
            lines.append(
                f"- {when} | {_str(row.get('label'))}"
                + (f" | {_str(row.get('agent'))}" if str(row.get("agent") or "").strip() else "")
            )
    else:
        lines.append("- (none)")

    lines.extend([
        "",
        "RECALLPULSE NOTES FOR ASSISTANT",
        "- RecallPulse is separate from RO Guard warranty audits and Dealer POPPS.",
        "- Open recalls exclude completed, no longer owns, incorrect contact, and invalid.",
        "- Use only facts above; do not invent VINs, campaigns, or call outcomes.",
    ])
    return "\n".join(lines)


def format_declined_service_context(
    declined: pd.DataFrame,
    metrics: dict,
    *,
    call_logs: pd.DataFrame | None = None,
) -> str:
    """Plain-text declined-service snapshot for the local LLM."""
    if declined is None or declined.empty or not metrics:
        return ""

    lines = [
        "RECALLPULSE DECLINED SERVICE SNAPSHOT",
        "====================================",
        f"Declined service lines: {metrics.get('line_count', 0):,}",
        f"Customers: {metrics.get('customer_count', 0):,}",
        f"Open lines (need follow-up): {metrics.get('open_lines', 0):,}",
        f"Active lines: {metrics.get('active_lines', 0):,}",
        f"Declined parts & labor (gross): {_fmt_money(float(metrics.get('gross_declined_dollars', 0)))}",
        f"Scheduled recovery: {_fmt_money(float(metrics.get('scheduled_recovery_dollars', 0)))} "
        f"({int(metrics.get('scheduled', 0)):,} lines)",
        f"Remaining declined $: {_fmt_money(float(metrics.get('remaining_declined_dollars', 0)))}",
        f"Open declined $: {_fmt_money(float(metrics.get('open_declined_dollars', 0)))}",
        f"Contact rate: {float(metrics.get('contact_rate', 0)):.1f}%",
        f"Schedule rate: {float(metrics.get('schedule_rate', 0)):.1f}%",
        f"Dollar recovery rate: {float(metrics.get('dollar_recovery_rate', 0)):.1f}%",
        f"Declined-service calls logged: {int(metrics.get('call_count', 0)):,}",
        "",
        "STATUS BREAKDOWN",
    ]

    by_status = metrics.get("by_status")
    if isinstance(by_status, pd.DataFrame) and not by_status.empty:
        for _, row in by_status.head(12).iterrows():
            lines.append(f"- {_str(row.get('status'))}: {int(row.get('count', 0)):,}")
    else:
        lines.append("- (none)")

    by_op_code = metrics.get("by_op_code")
    if isinstance(by_op_code, pd.DataFrame) and not by_op_code.empty:
        lines.extend(["", "TOP OP CODES (by dollars)"])
        for _, row in by_op_code.head(10).iterrows():
            lines.append(
                f"- {_str(row.get('op_code'))} {_str(row.get('label'))}: "
                f"{_fmt_money(float(row.get('dollars', 0)))} "
                f"({int(row.get('total', 0)):,} lines, {int(row.get('scheduled', 0)):,} scheduled)"
            )

    by_agent = metrics.get("by_agent")
    if isinstance(by_agent, pd.DataFrame) and not by_agent.empty:
        lines.extend(["", "AGENT ACTIVITY (declined service)"])
        for _, row in by_agent.head(10).iterrows():
            lines.append(
                f"- {_str(row.get('agent'))}: {int(row.get('calls', 0)):,} calls, "
                f"{int(row.get('scheduled', 0)):,} scheduled "
                f"({_fmt_money(float(row.get('scheduled_dollars', 0)))}), "
                f"{int(row.get('completed', 0)):,} completed"
            )

    top_customers = metrics.get("top_customers")
    if isinstance(top_customers, pd.DataFrame) and not top_customers.empty:
        lines.extend(["", "TOP OPEN CUSTOMERS (by declined $)"])
        for _, row in top_customers.head(10).iterrows():
            lines.append(
                f"- {_str(row.get('name'))}: {_fmt_money(float(row.get('open_dollars', 0)))} "
                f"({int(row.get('open_lines', 0)):,} open / {int(row.get('total_lines', 0)):,} total lines)"
            )

    lines.extend([
        "",
        "DECLINED SERVICE NOTES FOR ASSISTANT",
        "- Declined service is separate from recall campaigns in RecallPulse.",
        "- Scheduled lines are booked and excluded from open declined dollar totals.",
        "- Use only facts above; do not invent RO numbers, op codes, or dollar amounts.",
    ])
    return "\n".join(lines)


def load_recall_pulse_bundle(
    supabase,
    *,
    recall_limit: int = 20000,
    declined_limit: int = 20000,
    call_limit: int | None = None,
    activity_limit: int | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict, dict, str]:
    """
    Load RecallPulse tables from Supabase.
    Returns (recalls_df, call_logs_df, activity_df, declined_df, recall_metrics, declined_metrics, error).
    """
    if supabase is None:
        return (
            pd.DataFrame(),
            pd.DataFrame(),
            pd.DataFrame(),
            pd.DataFrame(),
            {},
            {},
            "RecallPulse Supabase is not configured. Set RECALLPULSE_SUPABASE_URL + RECALLPULSE_SUPABASE_KEY in jarvis/.env.",
        )

    load_errors: list[str] = []
    raw_recalls, err = _safe_table_load(
        "recalls",
        lambda: load_recalls(supabase, limit=recall_limit),
    )
    if err:
        load_errors.append(err)
    from jarvis.config import ACTIVITY_LOG_LIMIT, CALL_LOG_LIMIT

    raw_calls, err = _safe_table_load(
        "call_logs",
        lambda: load_call_logs(supabase, limit=call_limit or CALL_LOG_LIMIT),
    )
    if err:
        load_errors.append(err)
    raw_activity, err = _safe_table_load(
        "activity_log",
        lambda: load_activity_log(supabase, limit=activity_limit or ACTIVITY_LOG_LIMIT),
    )
    if err:
        load_errors.append(err)
    raw_declined, err = _safe_table_load(
        "declined_service",
        lambda: load_declined_service(supabase, limit=declined_limit),
    )
    if err:
        load_errors.append(err)
    raw_team_agents, err = _safe_table_load(
        "team_agents",
        lambda: load_team_agents(supabase),
    )
    if err:
        # Roster is optional for metrics; keep going without aliases.
        raw_team_agents = pd.DataFrame()

    recalls = normalize_recalls_dataframe(raw_recalls)
    calls = normalize_call_logs_dataframe(raw_calls)
    declined = normalize_declined_dataframe(raw_declined)
    activity = raw_activity
    if not activity.empty and "at" in activity.columns:
        activity = activity.copy()
        activity["at"] = pd.to_datetime(activity["at"], errors="coerce")
    team_agents = raw_team_agents if isinstance(raw_team_agents, pd.DataFrame) else pd.DataFrame()

    if recalls.empty and calls.empty and declined.empty:
        access_err = _probe_recallpulse_access(supabase)
        if access_err:
            return recalls, calls, activity, declined, {}, {}, access_err
        return (
            recalls,
            calls,
            activity,
            declined,
            {},
            {},
            "RecallPulse is connected but no recalls, call logs, or declined service lines are in Supabase yet.",
        )

    recall_metrics = (
        compute_recall_metrics(
            recalls,
            calls,
            activity,
            declined,
            appointment_recalls=recalls,
            team_agents=team_agents,
        )
        if not recalls.empty
        else {}
    )
    if recall_metrics:
        recall_metrics["raw_row_count"] = len(raw_recalls)
        recall_metrics["deduped_row_count"] = len(recalls)
    declined_metrics = compute_declined_metrics(declined, calls, activity)
    note = "; ".join(load_errors)
    # Attach roster for callers that need aliases (must be stripped before JSON).
    if isinstance(recall_metrics, dict):
        recall_metrics = {**recall_metrics, "_team_agents": team_agents}
    return recalls, calls, activity, declined, recall_metrics, declined_metrics, note


def load_recall_pulse_context(supabase) -> tuple[str, str]:
    """Return (formatted text for LLM, error message)."""
    from jarvis.config import DECLINED_SERVICE_LIMIT, RECALLPULSE_LIMIT

    recalls, calls, activity, declined, recall_metrics, declined_metrics, err = load_recall_pulse_bundle(
        supabase,
        recall_limit=RECALLPULSE_LIMIT,
        declined_limit=DECLINED_SERVICE_LIMIT,
    )
    if err and recalls.empty and declined.empty:
        return "", err

    parts: list[str] = []
    recall_text = format_recall_pulse_context(recalls, recall_metrics, call_logs=calls, activity=activity)
    if recall_text:
        parts.append(recall_text)
    declined_text = format_declined_service_context(declined, declined_metrics, call_logs=calls)
    if declined_text:
        parts.append(declined_text)

    text = "\n\n".join(parts)
    if not text:
        return "", err or "RecallPulse data could not be formatted."
    return text, err
