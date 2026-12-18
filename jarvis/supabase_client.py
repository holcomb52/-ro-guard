"""Read-only Supabase access for JARVIS — separate from RO Guard app code."""

from __future__ import annotations

import os

import pandas as pd

from jarvis.cloud_snapshot import cache_note, load_snapshot, rows_to_df, save_snapshot
from jarvis.config import (
    DECLINED_SERVICE_LIMIT,
    FIXED_OPS_SUPABASE_KEY,
    FIXED_OPS_SUPABASE_URL,
    RECALLPULSE_LIMIT,
    RECALLPULSE_SUPABASE_KEY,
    RECALLPULSE_SUPABASE_URL,
    REVIEW_LIMIT,
    SUPABASE_KEY,
    SUPABASE_URL,
    TOOL_ROOM_SUPABASE_KEY,
    TOOL_ROOM_SUPABASE_URL,
)
from jarvis.popps_snapshot import load_active_popps_bundle, load_popps_context
from jarvis.recall_pulse_snapshot import (
    compute_declined_metrics,
    compute_recall_metrics,
    format_declined_service_context,
    format_recall_pulse_context,
    load_recall_pulse_bundle,
    load_recall_pulse_context,
    normalize_call_logs_dataframe,
    normalize_declined_dataframe,
    normalize_recalls_dataframe,
)
from jarvis.context import build_context
from jarvis.review_snapshot import (
    compute_roi_metrics,
    load_reviews,
    normalize_reviews_dataframe,
    scope_reviews_month_to_date,
)
from jarvis.supabase_rest import SupabaseRestClient


def _cloud_api_mode() -> bool:
    """Railway mobile API — always prefer live Supabase, not Mac snapshot cache."""
    return os.getenv("JARVIS_CLOUD_API", "").strip().lower() in ("1", "true", "yes")


def _rest_client(url: str, key: str) -> SupabaseRestClient | None:
    if not url or not key:
        return None
    return SupabaseRestClient(base_url=url, api_key=key)


def get_client() -> SupabaseRestClient | None:
    return _rest_client(SUPABASE_URL, SUPABASE_KEY)


def get_recallpulse_client() -> SupabaseRestClient | None:
    return _rest_client(RECALLPULSE_SUPABASE_URL, RECALLPULSE_SUPABASE_KEY)


def get_fixed_ops_client() -> SupabaseRestClient | None:
    """Payroll tables live in Fixed Ops Hub Supabase, not RO Guard.

    Diagnostic pods must not use this client. It falls back to RO Guard when
    Fixed Ops settings are missing. Use get_fixed_ops_pods_client() instead.
    """
    return _rest_client(FIXED_OPS_SUPABASE_URL, FIXED_OPS_SUPABASE_KEY) or get_client()


def get_fixed_ops_pods_client() -> SupabaseRestClient:
    """Fixed Ops Hub client for diagnostic pods. No RO Guard fallback.

    Requires FIXED_OPS_SUPABASE_URL and FIXED_OPS_SUPABASE_SERVICE_KEY.
    Raises FixedOpsPodsNotConfigured when either is missing or the URL is
    not the Fixed Ops Hub project.
    """
    from jarvis.diagnostic_pods_snapshot import (
        get_fixed_ops_pods_client as _pods_client,
    )

    return _pods_client()


def get_tool_room_client() -> SupabaseRestClient | None:
    """Specialty Tool Room inventory store (separate Supabase project)."""
    return _rest_client(TOOL_ROOM_SUPABASE_URL, TOOL_ROOM_SUPABASE_KEY)


def _connection_error_hint(exc: Exception) -> str:
    msg = str(exc).lower()
    if any(
        token in msg
        for token in (
            "connection refused",
            "errno 61",
            "nodename nor servname",
            "network is unreachable",
            "timed out",
            "temporary failure in name resolution",
            "could not resolve host",
        )
    ):
        return (
            "Could not reach Supabase. Double-click **JARVIS Sync Data** on your Desktop, "
            "then click **Refresh data**."
        )
    if any(token in msg for token in ("401", "403", "jwt", "permission", "forbidden")):
        return "Check API keys in `jarvis/.env`, then run **JARVIS Sync Data**."
    return "Run **JARVIS Sync Data** on your Desktop, then click **Refresh data**."


def _load_reviews_from_cache(live_err: str) -> tuple[pd.DataFrame, str]:
    snap = load_snapshot()
    df = rows_to_df(snap.get("ro_reviews"))
    if df.empty:
        return df, live_err
    return normalize_reviews_dataframe(df), cache_note(snap)


def _load_recall_from_cache(live_err: str):
    snap = load_snapshot()
    recalls = normalize_recalls_dataframe(rows_to_df(snap.get("recallpulse_recalls")))
    calls = normalize_call_logs_dataframe(rows_to_df(snap.get("recallpulse_calls")))
    activity = rows_to_df(snap.get("recallpulse_activity"))
    declined = normalize_declined_dataframe(rows_to_df(snap.get("recallpulse_declined")))
    if recalls.empty and declined.empty:
        return (
            pd.DataFrame(),
            pd.DataFrame(),
            pd.DataFrame(),
            pd.DataFrame(),
            {},
            {},
            live_err,
        )
    recall_metrics = dict(snap.get("recallpulse_recall_metrics") or {})
    declined_metrics = dict(snap.get("recallpulse_declined_metrics") or {})
    if not recall_metrics and not recalls.empty:
        recall_metrics = compute_recall_metrics(recalls, calls, activity, declined)
    if not declined_metrics and not declined.empty:
        declined_metrics = compute_declined_metrics(declined, calls, activity)
    note = cache_note(snap)
    if live_err:
        note = f"{note} Live fetch failed: {live_err}"
    return recalls, calls, activity, declined, recall_metrics, declined_metrics, note


def _save_recall_snapshot(
    recalls: pd.DataFrame,
    calls: pd.DataFrame,
    activity: pd.DataFrame,
    declined: pd.DataFrame,
    recall_metrics: dict,
    declined_metrics: dict,
) -> None:
    snap = load_snapshot()
    snap.update(
        {
            "recallpulse_recalls": recalls.to_dict(orient="records"),
            "recallpulse_calls": calls.to_dict(orient="records"),
            "recallpulse_activity": activity.to_dict(orient="records"),
            "recallpulse_declined": declined.to_dict(orient="records"),
            "recallpulse_recall_metrics": recall_metrics,
            "recallpulse_declined_metrics": declined_metrics,
        }
    )
    save_snapshot(snap)


def load_cached_voice_context() -> tuple[str, str]:
    """Fast voice path — local cloud_snapshot.json only (no Supabase network)."""
    df, err = _load_reviews_from_cache("")
    recalls, calls, activity, declined, recall_metrics, declined_metrics, recall_err = _load_recall_from_cache(
        ""
    )
    recall_text = ""
    if not recalls.empty or not declined.empty:
        recall_text = format_recall_pulse_context(
            recalls,
            recall_metrics,
            call_logs=calls,
            activity=activity,
        )
        if not declined.empty:
            recall_text = (
                f"{recall_text}\n\n"
                f"{format_declined_service_context(declined, declined_metrics, call_logs=calls)}"
            )
    if df.empty and not recall_text.strip():
        return "", err or recall_err or "No cached data — run JARVIS Sync Data on your Desktop."
    scoped_df, metrics, _label = prepare_month_to_date_review_bundle(df)
    context = build_context(scoped_df, metrics, popps_text="", recall_pulse_text=recall_text)
    if not context.strip() or context.startswith("No RO Guard"):
        return "", err or recall_err or "No data loaded."
    return context, err or recall_err


def load_review_dataframe():
    if not _cloud_api_mode():
        snap = load_snapshot()
        if snap.get("ro_reviews"):
            cached_df, cached_err = _load_reviews_from_cache("")
            if not cached_df.empty:
                return cached_df, cached_err
    client = get_client()
    if client is None:
        return _load_reviews_from_cache(
            "Supabase is not configured. Set SUPABASE_URL + SUPABASE_KEY in `.env`."
        )
    try:
        probe = client.table("reviews").select("id", count="exact").limit(1).execute()
        total = int(probe.count or 0)
        df = load_reviews(client, limit=REVIEW_LIMIT)
    except Exception as exc:
        cached_df, cached_err = _load_reviews_from_cache(
            f"RO Guard Supabase connection failed. {_connection_error_hint(exc)} Detail: {exc}"
        )
        return cached_df, cached_err
    if df.empty:
        if total > 0:
            return df, f"Supabase has {total:,} reviews but none loaded — try **Refresh data**."
        cached_df, cached_err = _load_reviews_from_cache("")
        if not cached_df.empty:
            return cached_df, cached_err
        return df, "No reviews in Supabase yet. Run audits in RO Shield and sync."
    df = normalize_reviews_dataframe(df)
    snap = load_snapshot()
    snap["ro_reviews"] = df.to_dict(orient="records")
    save_snapshot(snap)
    return df, ""


def load_metrics(df: pd.DataFrame) -> dict:
    if df.empty:
        return {}
    return compute_roi_metrics(df)


def prepare_month_to_date_review_bundle(
    df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict, str]:
    """Filter reviews to calendar month-to-date, same as RO Guard Reporting Overview."""
    scoped, start_date, end_date, label = scope_reviews_month_to_date(df)
    metrics = compute_roi_metrics(scoped)
    metrics["report_scope"] = "month_to_date"
    metrics["report_period_label"] = label
    metrics["report_period_start"] = start_date.isoformat()
    metrics["report_period_end"] = end_date.isoformat()
    metrics["total_review_count"] = len(normalize_reviews_dataframe(df))
    return scoped, metrics, label


def load_popps_snapshot() -> tuple[str, str]:
    client = get_client()
    if client is None:
        return "", ""
    return load_popps_context(client)


def load_popps_bundle() -> tuple[dict | None, dict, dict, str]:
    client = get_client()
    if client is None:
        return None, {}, {}, ""
    entry, library, reviews, err = load_active_popps_bundle(client)
    return entry, library, reviews, err


def load_recall_pulse_dataframe():
    client = get_recallpulse_client()
    if client is None:
        recalls, calls, _, _, _, _, err = _load_recall_from_cache("RecallPulse not configured.")
        return recalls, calls, err
    recalls, calls, _a, _d, _rm, _dm, err = load_recall_pulse_bundle(client)
    if err and recalls.empty:
        recalls, calls, _, _, _, _, err = _load_recall_from_cache(err)
    return recalls, calls, err


def load_recall_pulse_snapshot() -> tuple[str, str]:
    snap = load_snapshot()
    if snap.get("recallpulse_recalls") or snap.get("recallpulse_declined"):
        recalls, calls, _a, declined, _rm, _dm, err = _load_recall_from_cache("")
        if not recalls.empty or not declined.empty:
            recall_metrics = compute_recall_metrics(recalls, calls, _a, declined) if not recalls.empty else {}
            declined_metrics = compute_declined_metrics(declined, calls, _a) if not declined.empty else {}
            text = format_recall_pulse_context(recalls, recall_metrics, call_logs=calls, activity=_a)
            if not declined.empty:
                text = f"{text}\n\n{format_declined_service_context(declined, declined_metrics, call_logs=calls)}"
            return text, err
    client = get_recallpulse_client()
    if client is None:
        recalls, calls, _a, declined, _rm, _dm, err = _load_recall_from_cache("")
        if recalls.empty and declined.empty:
            return "", err
        recall_metrics = compute_recall_metrics(recalls, calls, _a, declined) if not recalls.empty else {}
        declined_metrics = compute_declined_metrics(declined, calls, _a) if not declined.empty else {}
        text = format_recall_pulse_context(recalls, recall_metrics, call_logs=calls, activity=_a)
        if not declined.empty:
            text = f"{text}\n\n{format_declined_service_context(declined, declined_metrics, call_logs=calls)}"
        return text, err
    return load_recall_pulse_context(client)


def load_recall_pulse_full_bundle():
    if not _cloud_api_mode():
        snap = load_snapshot()
        if snap.get("recallpulse_recalls") or snap.get("recallpulse_declined"):
            cached = _load_recall_from_cache("")
            if not cached[0].empty or not cached[3].empty:
                return cached
    client = get_recallpulse_client()
    if client is None:
        return _load_recall_from_cache("RecallPulse Supabase is not configured.")
    try:
        recalls, calls, activity, declined, recall_metrics, declined_metrics, err = load_recall_pulse_bundle(
            client,
            recall_limit=RECALLPULSE_LIMIT,
            declined_limit=DECLINED_SERVICE_LIMIT,
        )
    except Exception as exc:
        return _load_recall_from_cache(
            f"RecallPulse could not reach Supabase. {_connection_error_hint(exc)} Detail: {exc}"
        )
    if not recalls.empty or not declined.empty:
        metrics_for_cache = (
            {k: v for k, v in recall_metrics.items() if k != "_team_agents"}
            if isinstance(recall_metrics, dict)
            else recall_metrics
        )
        _save_recall_snapshot(recalls, calls, activity, declined, metrics_for_cache, declined_metrics)
        return recalls, calls, activity, declined, recall_metrics, declined_metrics, err
    return _load_recall_from_cache(err or "Live RecallPulse fetch returned no rows.")
