"""Shared date-range helpers for mobile API snapshots."""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd

from jarvis.review_snapshot import (
    filter_reviews_by_date_range,
    month_to_date_range,
    report_period_label,
)


def parse_iso_date(value: str | None) -> date | None:
    text = str(value or "").strip()[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def default_month_to_date() -> tuple[date, date]:
    return month_to_date_range()


def filter_frame_by_date_column(
    df: pd.DataFrame | None,
    *,
    start_date: date,
    end_date: date,
    column: str = "imported_at",
) -> pd.DataFrame:
    if df is None or df.empty or column not in df.columns:
        return pd.DataFrame()
    out = df.copy()
    out[column] = pd.to_datetime(out[column], errors="coerce")
    mask = (out[column].dt.date >= start_date) & (out[column].dt.date <= end_date)
    return out.loc[mask].reset_index(drop=True)


def prepare_review_bundle(
    df: pd.DataFrame,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[pd.DataFrame, dict, str]:
    from jarvis.review_snapshot import compute_roi_metrics, normalize_reviews_dataframe

    if start_date is None or end_date is None:
        start_date, end_date = default_month_to_date()

    scoped = filter_reviews_by_date_range(df, start_date, end_date)
    metrics = compute_roi_metrics(scoped)
    label = report_period_label(start_date, end_date)
    metrics["report_scope"] = "custom_range"
    metrics["report_period_label"] = label
    metrics["report_period_start"] = start_date.isoformat()
    metrics["report_period_end"] = end_date.isoformat()
    metrics["total_review_count"] = len(normalize_reviews_dataframe(df))
    return scoped, metrics, label
