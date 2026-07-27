"""Morning Briefing — daily landing screen aggregating open claims, POPPS, and 7-day ROI."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from .review_store import compute_roi_metrics, normalize_reviews_dataframe
from .scheduled_reports import filter_reviews_for_period, report_period_for_frequency
from .ui_polish import render_form_section, render_section_hero


def _pending_claims_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    work = normalize_reviews_dataframe(df)
    work["first_pass_paid"] = pd.to_numeric(work.get("first_pass_paid", 0), errors="coerce").fillna(0).astype(int)
    work["rejected"] = pd.to_numeric(work.get("rejected", 0), errors="coerce").fillna(0).astype(int)
    work["paid_after_rejection"] = pd.to_numeric(
        work.get("paid_after_rejection", 0), errors="coerce"
    ).fillna(0).astype(int)
    pending = work[
        (work["first_pass_paid"] == 0)
        & (work["rejected"] == 0)
        & (work["paid_after_rejection"] == 0)
    ].copy()
    if pending.empty:
        return pending

    status_rank = {"🔴 DO NOT SUBMIT": 0, "🟡 NEEDS REVIEW": 1}
    pending["status_rank"] = pending.get("status", "").astype(str).map(status_rank).fillna(2)
    sort_cols = ["status_rank"]
    if "created_at" in pending.columns:
        pending["created_at"] = pd.to_datetime(pending["created_at"], errors="coerce")
        sort_cols.append("created_at")
    pending = pending.sort_values(sort_cols, ascending=[True, False][: len(sort_cols)])
    return pending.drop(columns=["status_rank"], errors="ignore")


def _pending_claim_counts(pending: pd.DataFrame) -> tuple[int, int, int]:
    if pending is None or pending.empty:
        return 0, 0, 0
    status = pending.get("status", pd.Series(dtype=str)).astype(str)
    total = len(pending)
    hard_stop = int(status.str.contains("DO NOT SUBMIT", na=False).sum())
    needs_review = int(status.str.contains("NEEDS REVIEW", na=False).sum())
    return total, hard_stop, needs_review


def _focus_items(
    *,
    open_total: int,
    hard_stop: int,
    needs_review: int,
    popps_status: dict | None,
    roi_metrics: dict,
) -> list[str]:
    items: list[str] = []
    if hard_stop:
        items.append(f"Clear {hard_stop} Do Not Submit claim{'s' if hard_stop != 1 else ''}")
    if needs_review:
        items.append(f"Finish review on {needs_review} Needs Review claim{'s' if needs_review != 1 else ''}")
    if open_total == 0:
        items.append("Open claims queue is clear")

    if popps_status:
        has_notes = bool(popps_status.get("has_notes"))
        days = int(popps_status.get("days_since_upload") or 0)
        label = str(popps_status.get("upload_label") or "POPPS")
        if not has_notes and popps_status.get("needs_warning"):
            items.append(f"Add POPPS claim notes ({label}, day {days})")
        elif not has_notes:
            items.append(f"Start POPPS notes for {label} ({days} day{'s' if days != 1 else ''} since upload)")
        else:
            items.append(f"POPPS notes on file for {label}")
    else:
        items.append("No POPPS report on file — upload when the monthly PDF arrives")

    review_count = int(roi_metrics.get("review_count") or 0)
    protected = float(roi_metrics.get("protected_value") or 0)
    if review_count == 0:
        items.append("Quiet week — no audits in the last 7 days")
    elif protected <= 0:
        items.append(f"{review_count} review{'s' if review_count != 1 else ''} in last 7 days — no hard-stop dollars yet")
    else:
        items.append(
            f"Last 7 days protected ${protected:,.0f} across {review_count} review{'s' if review_count != 1 else ''}"
        )

    return items[:6]


def gather_briefing_data(supabase, reviews_df: pd.DataFrame | None = None) -> dict[str, Any]:
    """Load pending queue, POPPS compliance, and rolling 7-day ROI once for the briefing."""
    df = normalize_reviews_dataframe(reviews_df if reviews_df is not None else pd.DataFrame())
    pending = _pending_claims_dataframe(df)
    open_total, hard_stop, needs_review = _pending_claim_counts(pending)

    top_pending: list[dict[str, Any]] = []
    if not pending.empty:
        for _, row in pending.head(5).iterrows():
            top_pending.append(
                {
                    "ro_number": str(row.get("ro_number") or "—"),
                    "status": str(row.get("status") or "—"),
                    "advisor": str(row.get("advisor") or "—"),
                    "total_claim_value": float(row.get("total_claim_value") or 0),
                    "score": row.get("score"),
                }
            )

    popps_status = None
    try:
        from .popps_report import process_popps_notes_compliance

        popps_status = process_popps_notes_compliance(supabase)
    except Exception:
        popps_status = None

    start, end, period_label = report_period_for_frequency("daily")
    scoped = filter_reviews_for_period(df, start, end)
    roi_metrics = compute_roi_metrics(scoped)

    return {
        "open_total": open_total,
        "hard_stop": hard_stop,
        "needs_review": needs_review,
        "top_pending": top_pending,
        "popps_status": popps_status,
        "roi_period_label": period_label,
        "roi_period_start": start,
        "roi_period_end": end,
        "roi_metrics": roi_metrics,
        "focus_items": _focus_items(
            open_total=open_total,
            hard_stop=hard_stop,
            needs_review=needs_review,
            popps_status=popps_status,
            roi_metrics=roi_metrics,
        ),
    }


def _jump_to(section: str) -> None:
    st.session_state["main_section_nav"] = section
    st.session_state["_rg_main_nav_collapsed"] = True
    st.rerun()


def render_morning_briefing(
    *,
    supabase=None,
    reviews_df: pd.DataFrame | None = None,
    is_warranty_admin: bool = False,
) -> None:
    """Daily landing screen — open claims, POPPS follow-up, rolling 7-day ROI, and focus list."""
    render_section_hero(
        "Morning Briefing",
        "Your warranty priorities for today — open claims, POPPS follow-up, and the last 7 days of ROI.",
        icon="☀️",
        tips=["Open queue", "POPPS notes", "7-day ROI"],
    )

    data = gather_briefing_data(supabase, reviews_df=reviews_df)
    focus_items = data.get("focus_items") or []

    render_form_section("Today’s focus", "Do these first, then jump into the matching workspace.")
    if focus_items:
        for item in focus_items:
            st.markdown(f"- {item}")
    else:
        st.caption("Nothing urgent — queue and POPPS look quiet.")

    jump = st.columns(4)
    with jump[0]:
        if st.button("Start audit", key="briefing_jump_review", use_container_width=True, type="primary"):
            _jump_to("Review")
    with jump[1]:
        if st.button("Open claims", key="briefing_jump_pending", use_container_width=True):
            _jump_to("Pending Claims")
    with jump[2]:
        if st.button("POPPS report", key="briefing_jump_popps", use_container_width=True):
            _jump_to("POPPS Report")
    with jump[3]:
        if st.button("ROI dashboard", key="briefing_jump_roi", use_container_width=True):
            _jump_to("ROI Dashboard")

    render_form_section("Open claims", "Saved reviews still waiting on an OEM paid / rejected outcome.")
    c1, c2, c3 = st.columns(3)
    c1.metric("Open", f"{int(data['open_total']):,}")
    c2.metric("Do Not Submit", f"{int(data['hard_stop']):,}")
    c3.metric("Needs Review", f"{int(data['needs_review']):,}")

    top_pending = data.get("top_pending") or []
    if not top_pending:
        st.success("No open claims — every saved review has a recorded OEM outcome.")
    else:
        rows = []
        for item in top_pending:
            rows.append(
                {
                    "RO": item["ro_number"],
                    "Status": item["status"],
                    "Advisor": item["advisor"],
                    "Claim $": f"${item['total_claim_value']:,.2f}",
                    "Score": item.get("score") if item.get("score") is not None else "—",
                }
            )
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        if st.button("Go to Pending Claims", key="briefing_pending_cta", use_container_width=True):
            _jump_to("Pending Claims")

    render_form_section("POPPS follow-up", "Factory report notes and CAP work status.")
    popps_status = data.get("popps_status")
    if not popps_status:
        st.info("No POPPS upload on file yet. Upload the monthly Dealer POPPS Management Report when it arrives.")
        if st.button("Open POPPS Report", key="briefing_popps_empty_cta", use_container_width=True):
            _jump_to("POPPS Report")
    else:
        label = str(popps_status.get("upload_label") or "POPPS")
        days = int(popps_status.get("days_since_upload") or 0)
        has_notes = bool(popps_status.get("has_notes"))
        p1, p2, p3 = st.columns(3)
        p1.metric("Active period", label)
        p2.metric("Days since upload", f"{days}")
        p3.metric("Claim notes", "On file" if has_notes else "Missing")
        if is_warranty_admin and popps_status.get("needs_warning") and not has_notes:
            st.warning(
                f"POPPS notes are due for **{label}** ({days} days since upload). "
                "Open POPPS and add notes under each repair group with sample claims."
            )
        elif has_notes:
            st.success(f"Claim notes are on file for **{label}**.")
        else:
            st.caption(f"Notes not started yet for **{label}** ({days} days since upload).")
        if st.button("Open POPPS Report", key="briefing_popps_cta", use_container_width=True):
            _jump_to("POPPS Report")

    render_form_section(
        "Last 7 days ROI",
        str(data.get("roi_period_label") or "Rolling 7-day window"),
    )
    metrics = data.get("roi_metrics") or {}
    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Reviews audited", f"{int(metrics.get('review_count') or 0):,}")
    r2.metric("Claims protected", f"${float(metrics.get('protected_value') or 0):,.0f}")
    r3.metric("Hard stops", f"{int(metrics.get('hard_stop_count') or 0):,}")
    r4.metric("Warnings", f"{int(metrics.get('warning_count') or 0):,}")
    st.caption(
        f"Window: **{data.get('roi_period_start')}** → **{data.get('roi_period_end')}** · "
        f"Est. value captured ${float(metrics.get('total_estimated_value') or 0):,.0f}"
    )
    if st.button("Open ROI Dashboard", key="briefing_roi_cta", use_container_width=True):
        _jump_to("ROI Dashboard")
