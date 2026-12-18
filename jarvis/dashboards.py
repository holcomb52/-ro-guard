"""Visual dashboards for JARVIS — RO Guard reviews and Dealer POPPS."""

from __future__ import annotations

import re
from typing import Any

import pandas as pd
import streamlit as st

from jarvis.popps_daze_ui import render_popps_daze_overview
from jarvis.popps_pdf import popps_entry_from_pdf_bytes
from jarvis.popps_snapshot import (
    daze_looks_corrupt,
    hydrate_daze_in_report,
    resolve_trusted_popps_entry,
)


def _panel_title(title: str) -> None:
    st.markdown(f'<div class="hud-panel-title">{title}</div>', unsafe_allow_html=True)


def _slug_token(text: Any, *, max_len: int = 40) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", str(text or "").strip()).strip("-").lower()
    return slug[:max_len] if slug else "na"


def _section_review_key(section: dict) -> str:
    rank = _slug_token(section.get("priority_rank"), max_len=24)
    lop = _slug_token(section.get("labor_operation_code"), max_len=24)
    desc = _slug_token(section.get("repair_description"), max_len=40)
    return f"section:{rank}:{lop}:{desc}"


def _summary_rows_to_df(rows: list[dict], *, limit: int = 12) -> pd.DataFrame:
    records = []
    for row in rows[:limit]:
        if not isinstance(row, dict):
            continue
        code = str(row.get("labor_operation_code") or "").strip()
        desc = str(row.get("repair_description") or "").strip()
        label = f"{code} {desc}".strip() or "—"
        conditions = str(row.get("total_conditions") or "").strip()
        try:
            count = float(re.sub(r"[^\d.]", "", conditions) or 0)
        except ValueError:
            count = 0.0
        records.append(
            {
                "item": label[:48],
                "conditions": count,
                "mar": str(row.get("march_percent") or row.get("march_group_value") or "—"),
                "apr": str(row.get("april_percent") or row.get("april_group_value") or "—"),
                "may": str(row.get("may_percent") or row.get("may_group_value") or row.get("may_expense") or "—"),
            }
        )
    return pd.DataFrame(records)


def render_ro_guard_dashboard(df: pd.DataFrame, metrics: dict, *, error: str = "") -> None:
    if error:
        st.warning(error)
    if df.empty or not metrics:
        if error:
            st.caption("Fix the connection above, click **Refresh data** in the sidebar, or restart from **JARVIS Browser**.")
        else:
            st.info("No RO Guard reviews this month yet. Complete audits in RO Shield and sync Supabase.")
        return

    period_label = str(metrics.get("report_period_label") or "Month to date").strip()
    _panel_title("RO Guard · Warranty audits")
    st.caption(f"Reporting scope: **{period_label}** (matches RO Guard desktop Overview)")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Reviews", f"{metrics.get('review_count', 0):,}", help=period_label)
    c2.metric("Avg score", f"{float(metrics.get('avg_score', 0)):.0f}")
    c3.metric("First-pass", f"{float(metrics.get('first_pass_pct_resolved', 0)):.1f}%", help="Of resolved claims")
    c4.metric("Pending OEM", f"{int(metrics.get('pending_outcome_count', 0)):,}")
    c5.metric("Protected $", f"${float(metrics.get('protected_value', 0)):,.0f}")

    left, right = st.columns(2)

    with left:
        st.markdown("**OEM outcomes**")
        outcome_df = pd.DataFrame(
            {
                "outcome": [
                    "First-pass paid",
                    "Rejected",
                    "Paid after rejection",
                    "Pending",
                ],
                "count": [
                    int(metrics.get("first_pass_count", 0)),
                    int(metrics.get("rejected_count", 0)),
                    int(metrics.get("paid_after_rejection_count", 0)),
                    int(metrics.get("pending_outcome_count", 0)),
                ],
            }
        )
        st.bar_chart(outcome_df.set_index("outcome")["count"], height=260)

        weekly = metrics.get("weekly_trend")
        if isinstance(weekly, pd.DataFrame) and not weekly.empty:
            st.markdown("**Activity by week**")
            trend = weekly.copy()
            st.line_chart(
                trend.set_index("week")[["reviews", "hard_stops"]],
                height=240,
            )

    with right:
        advisors = metrics.get("advisor_summary")
        if isinstance(advisors, pd.DataFrame) and not advisors.empty:
            st.markdown("**Top advisors (protected value)**")
            adv = advisors.head(8).copy()
            adv["label"] = adv["advisor"].astype(str).str.slice(0, 20)
            st.bar_chart(
                adv.set_index("label")["protected_value"],
                height=220,
            )

        rejections = metrics.get("rejection_reasons")
        if isinstance(rejections, pd.DataFrame) and not rejections.empty:
            st.markdown("**Top rejection reasons**")
            rej = rejections.head(8).copy()
            rej["label"] = rej["rejection_reason"].astype(str).str.slice(0, 28)
            st.bar_chart(
                rej.set_index("label")["count"],
                height=220,
            )

    st.markdown("**Recent reviews**")
    recent = df.copy()
    if "created_at" in recent.columns:
        recent = recent.sort_values("created_at", ascending=False)
    show_cols = [
        c
        for c in (
            "created_at",
            "ro_number",
            "advisor",
            "score",
            "status",
            "total_claim_value",
            "hard_stop_count",
            "outcome_status",
        )
        if c in recent.columns
    ]
    if show_cols:
        table = recent[show_cols].head(20).copy()
        if "created_at" in table.columns:
            table["created_at"] = pd.to_datetime(table["created_at"], errors="coerce").dt.strftime(
                "%Y-%m-%d"
            )
        if "total_claim_value" in table.columns:
            table["total_claim_value"] = table["total_claim_value"].apply(
                lambda v: f"${float(v):,.0f}" if pd.notna(v) else "—"
            )
        st.dataframe(table, use_container_width=True, hide_index=True)


def _render_popps_pdf_uploader() -> dict | None:
    """Let the owner load a POPPS PDF directly — bypasses bad cloud snapshots."""
    st.markdown("**Load POPPS PDF** (uses the same parser as RO Guard)")
    uploaded = st.file_uploader(
        "Upload Dealer POPPS PDF",
        type=["pdf"],
        key="jarvis_popps_pdf_upload",
        help="Use this if cloud data looks wrong. Try your May 2026 POPPS file from DealerCONNECT.",
    )
    if uploaded is None:
        return None

    pdf_bytes = uploaded.getvalue()
    file_name = str(uploaded.name or "POPPS report.pdf")
    entry, err = popps_entry_from_pdf_bytes(pdf_bytes, file_name)
    if err:
        st.error(err)
        return None

    if daze_looks_corrupt((entry.get("report") or {}).get("daze")):
        st.error("Parsed PDF but DAZE metrics still look wrong. Try the full Dealer POPPS PDF.")
        return None

    st.session_state["popps_local_entry"] = entry
    st.success(f"Loaded **{file_name}** — DAZE and summaries parsed from the PDF.")
    return entry


def render_popps_dashboard(
    entry: dict | None,
    *,
    reviews: dict[str, dict] | None = None,
    library: dict | None = None,
) -> None:
    uploaded_entry = _render_popps_pdf_uploader()
    session_local = st.session_state.get("popps_local_entry")
    if uploaded_entry:
        session_local = uploaded_entry

    try:
        trusted, cleaned_local, notes = resolve_trusted_popps_entry(
            entry, session_local, library=library
        )
    except TypeError:
        trusted, cleaned_local, notes = resolve_trusted_popps_entry(entry, session_local)
    if cleaned_local is not None:
        st.session_state["popps_local_entry"] = cleaned_local
    else:
        st.session_state.pop("popps_local_entry", None)

    for note in notes:
        if "Downloads" in note or "Cleared stale" in note:
            st.warning(note) if "Cleared" in note else st.info(note)
        else:
            st.caption(note)

    if not trusted or not isinstance(trusted.get("report"), dict):
        st.info(
            "No trustworthy POPPS report yet. **Upload May 26.pdf** above, or re-save in "
            "**RO Guard → POPPS Report**, then click **Refresh data** in the sidebar."
        )
        return

    entry = trusted
    if session_local or uploaded_entry or any("Downloads" in n for n in notes):
        library = library or {"reports": {entry.get("fingerprint", "local"): entry}}

    reviews = reviews or {}
    report = hydrate_daze_in_report(entry["report"])
    entry = {**entry, "report": report}
    if daze_looks_corrupt(report.get("daze")):
        st.error(
            "DAZE warranty dollars are still missing. Put **May 26.pdf** in Downloads "
            "or upload it above, then click **Refresh data**."
        )
        return
    period = str(entry.get("period_label") or report.get("period_label") or "POPPS").strip()
    dealer = str(report.get("dealer_code") or "").strip()
    dealer_name = str(report.get("dealer_name") or "").strip()
    uploaded_at = str(entry.get("uploaded_at") or "")[:19].replace("T", " ")
    quarter_label = str(entry.get("quarter_label") or "").strip()

    st.success(
        f"Showing **most recent POPPS month on file**: {period}"
        + (f" ({quarter_label})" if quarter_label else "")
        + (f" · uploaded {uploaded_at} UTC" if uploaded_at else "")
    )

    st.markdown(
        f"""
<div class="hud-panel" style="margin-bottom:1rem">
  <div class="hud-panel-title">Performance Overview &amp; Potential Problem Summary</div>
  <div class="hud-brief" style="font-size:0.95rem">
    <strong>Dealer:</strong> {dealer or "—"}{(" — " + dealer_name) if dealer_name else ""}<br>
    <strong>Report period:</strong> {period}<br>
    <strong>Source file:</strong> {str(entry.get("file_name") or "—")}
  </div>
</div>
        """,
        unsafe_allow_html=True,
    )

    archive_count = len((library or {}).get("reports") or {})
    if archive_count > 1:
        st.caption(f"{archive_count} monthly POPPS report(s) saved in Supabase archive.")

    daze = report.get("daze") if isinstance(report.get("daze"), dict) else {}
    render_popps_daze_overview(daze)

    st.markdown("---")
    _panel_title("POPPS summaries & priorities")

    col_a, col_b = st.columns(2)
    with col_a:
        top_df = _summary_rows_to_df(report.get("top_problems") or [], limit=10)
        if not top_df.empty:
            st.markdown("**Top problems**")
            st.bar_chart(top_df.set_index("item")["conditions"], height=260)
            st.dataframe(top_df, use_container_width=True, hide_index=True)

    with col_b:
        warn_df = _summary_rows_to_df(report.get("early_warning") or [], limit=8)
        if not warn_df.empty:
            st.markdown("**Early warning**")
            st.bar_chart(warn_df.set_index("item")["conditions"], height=260)
            st.dataframe(warn_df, use_container_width=True, hide_index=True)

    care = report.get("customer_care") or []
    if care:
        st.markdown("**Customer care metrics**")
        care_rows = []
        for row in care[:15]:
            if not isinstance(row, dict):
                continue
            care_rows.append(
                {
                    "metric": str(row.get("metric_name") or "—")[:40],
                    "mar": str(row.get("march_value") or "—"),
                    "apr": str(row.get("april_value") or "—"),
                    "may": str(row.get("may_value") or "—"),
                }
            )
        if care_rows:
            st.dataframe(pd.DataFrame(care_rows), use_container_width=True, hide_index=True)

    sections = report.get("priority_sections") or []
    if sections:
        st.markdown("**Priority repair groups**")
        pri_rows = []
        for section in sections[:20]:
            if not isinstance(section, dict):
                continue
            rank = str(section.get("priority_rank") or "").strip()
            if rank.upper().startswith("MSG"):
                continue
            op = str(section.get("labor_operation_code") or "").strip()
            desc = str(section.get("repair_description") or "").strip()
            note = str((reviews.get(_section_review_key(section)) or {}).get("note") or "").strip()
            claims = section.get("claims") or []
            pri_rows.append(
                {
                    "priority": rank,
                    "labor op": op,
                    "repair": desc[:36],
                    "conditions": str(section.get("total_conditions") or "—"),
                    "on POPPS": str(section.get("quarters_on_popps") or "—"),
                    "sample claims": len(claims) if isinstance(claims, list) else 0,
                    "note": "✓" if note else "—",
                }
            )
        if pri_rows:
            st.dataframe(pd.DataFrame(pri_rows), use_container_width=True, hide_index=True)
        else:
            st.caption("No numeric priority sections in this report.")


def _fmt_declined_money(amount: float) -> str:
    if not amount or amount <= 0:
        return "$0.00"
    return f"${amount:,.2f}"


def _render_recall_outreach_dashboard(
    recalls: pd.DataFrame,
    metrics: dict,
    *,
    call_logs: pd.DataFrame | None = None,
) -> None:
    if recalls.empty or not metrics:
        st.info("No recall campaigns imported yet.")
        return

    _panel_title("Recall outreach")
    raw_rows = int(metrics.get("raw_row_count", 0) or 0)
    deduped = int(metrics.get("deduped_row_count", metrics.get("recall_count", 0)) or 0)
    if raw_rows and deduped and raw_rows != deduped:
        st.caption(
            f"Supabase had {raw_rows:,} raw rows → {deduped:,} unique recalls "
            f"(matches RecallPulse dedupe) · {int(metrics.get('customer_count', 0)):,} customers"
        )
    else:
        st.caption(
            f"{int(metrics.get('open_recalls', metrics.get('recall_count', 0))):,} active recalls · "
            f"{int(metrics.get('customer_count', 0)):,} customers · "
            f"{float(metrics.get('contact_rate', 0)):.1f}% contact rate"
        )
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Active recalls", f"{int(metrics.get('open_recalls', 0)):,}")
    c2.metric("Total recalls", f"{int(metrics.get('recall_count', 0)):,}")
    c3.metric("Contact rate", f"{float(metrics.get('contact_rate', 0)):.1f}%")
    c4.metric("Completed", f"{int(metrics.get('completed', 0)):,}")
    c5.metric("Calls logged", f"{int(metrics.get('call_count', 0)):,}")

    left, right = st.columns(2)
    with left:
        by_status = metrics.get("by_status")
        if isinstance(by_status, pd.DataFrame) and not by_status.empty:
            st.markdown("**Recall status**")
            st.bar_chart(by_status.set_index("status")["count"], height=260)

        by_campaign = metrics.get("by_campaign")
        if isinstance(by_campaign, pd.DataFrame) and not by_campaign.empty:
            st.markdown("**Top campaigns**")
            camp = by_campaign.head(8).copy()
            camp["label"] = camp["campaign"].astype(str).str.slice(0, 28)
            st.bar_chart(camp.set_index("label")["total"], height=220)

    with right:
        by_agent = metrics.get("by_agent")
        if isinstance(by_agent, pd.DataFrame) and not by_agent.empty:
            st.markdown("**Agents (calls logged)**")
            ag = by_agent.head(8).copy()
            ag["label"] = ag["agent"].astype(str).str.slice(0, 20)
            st.bar_chart(ag.set_index("label")["calls"], height=220)

        by_outcome = metrics.get("by_outcome")
        if isinstance(by_outcome, pd.DataFrame) and not by_outcome.empty:
            st.markdown("**Call outcomes**")
            st.bar_chart(by_outcome.set_index("outcome")["count"], height=220)

    st.markdown("**Recent recalls**")
    show_cols = [
        c
        for c in (
            "imported_at",
            "owner_name",
            "phone",
            "campaign",
            "status_label",
            "assigned_agent",
            "vin",
        )
        if c in recalls.columns
    ]
    if show_cols:
        table = recalls[show_cols].head(20).copy()
        if "imported_at" in table.columns:
            table["imported_at"] = pd.to_datetime(table["imported_at"], errors="coerce").dt.strftime(
                "%Y-%m-%d"
            )
        st.dataframe(table, use_container_width=True, hide_index=True)

    if call_logs is not None and not call_logs.empty:
        st.markdown("**Recent calls**")
        call_cols = [c for c in ("created_at", "agent", "outcome_label", "recall_id", "notes") if c in call_logs.columns]
        if call_cols:
            calls = call_logs[call_cols].head(15).copy()
            if "created_at" in calls.columns:
                calls["created_at"] = pd.to_datetime(calls["created_at"], errors="coerce").dt.strftime(
                    "%Y-%m-%d %H:%M"
                )
            st.dataframe(calls, use_container_width=True, hide_index=True)


def render_declined_service_dashboard(
    declined: pd.DataFrame,
    metrics: dict,
    *,
    call_logs: pd.DataFrame | None = None,
    error: str = "",
) -> None:
    if declined.empty:
        if error:
            st.warning(error)
            st.caption("Restart from **JARVIS Browser** on your Desktop, then click **Refresh data**.")
        else:
            st.info(
                "No declined service lines yet. Import **DECLINED WORK** in RecallPulse to see metrics here."
            )
        return

    if not metrics:
        from jarvis.recall_pulse_snapshot import compute_declined_metrics

        metrics = compute_declined_metrics(
            declined,
            call_logs if call_logs is not None else pd.DataFrame(),
            pd.DataFrame(),
        )
    _panel_title("Declined service")
    if error:
        st.caption(error)
    st.caption(
        f"Loaded {int(metrics.get('line_count', 0)):,} lines · "
        f"{int(metrics.get('customer_count', 0)):,} customers · "
        f"{_fmt_declined_money(float(metrics.get('gross_declined_dollars', 0)))} declined parts & labor"
    )
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Lines", f"{int(metrics.get('line_count', 0)):,}")
    c2.metric("Customers", f"{int(metrics.get('customer_count', 0)):,}")
    c3.metric("Open lines", f"{int(metrics.get('open_lines', 0)):,}")
    c4.metric("Declined $", _fmt_declined_money(float(metrics.get("gross_declined_dollars", 0))))
    c5.metric("Scheduled recovery", _fmt_declined_money(float(metrics.get("scheduled_recovery_dollars", 0))))
    c6.metric("$ recovery rate", f"{float(metrics.get('dollar_recovery_rate', 0)):.1f}%")

    c7, c8, c9, c10, c11 = st.columns(5)
    c7.metric("Remaining declined $", _fmt_declined_money(float(metrics.get("remaining_declined_dollars", 0))))
    c8.metric("Open declined $", _fmt_declined_money(float(metrics.get("open_declined_dollars", 0))))
    c9.metric("Contact rate", f"{float(metrics.get('contact_rate', 0)):.1f}%")
    c10.metric("Schedule rate", f"{float(metrics.get('schedule_rate', 0)):.1f}%")
    c11.metric("Calls logged", f"{int(metrics.get('call_count', 0)):,}")

    left, right = st.columns(2)
    with left:
        by_status = metrics.get("by_status")
        if isinstance(by_status, pd.DataFrame) and not by_status.empty:
            st.markdown("**Line status**")
            st.bar_chart(by_status.set_index("status")["count"], height=260)

        by_op_code = metrics.get("by_op_code")
        if isinstance(by_op_code, pd.DataFrame) and not by_op_code.empty:
            st.markdown("**Top op codes (dollars)**")
            ops = by_op_code.head(8).copy()
            ops["label"] = ops.apply(
                lambda r: f"{str(r.get('op_code', ''))[:10]} {str(r.get('label', ''))[:18]}".strip(),
                axis=1,
            )
            st.bar_chart(ops.set_index("label")["dollars"], height=240)

    with right:
        by_agent = metrics.get("by_agent")
        if isinstance(by_agent, pd.DataFrame) and not by_agent.empty:
            st.markdown("**Agents (declined calls)**")
            ag = by_agent.head(8).copy()
            ag["label"] = ag["agent"].astype(str).str.slice(0, 20)
            st.bar_chart(ag.set_index("label")["calls"], height=220)

        by_outcome = metrics.get("by_outcome")
        if isinstance(by_outcome, pd.DataFrame) and not by_outcome.empty:
            st.markdown("**Call outcomes**")
            st.bar_chart(by_outcome.set_index("outcome")["count"], height=220)

    top_customers = metrics.get("top_customers")
    if isinstance(top_customers, pd.DataFrame) and not top_customers.empty:
        st.markdown("**Top open customers**")
        customers = top_customers.copy()
        customers["open_dollars"] = customers["open_dollars"].map(_fmt_declined_money)
        st.dataframe(
            customers[["name", "open_dollars", "open_lines", "total_lines"]],
            use_container_width=True,
            hide_index=True,
        )

    st.markdown("**Recent declined lines**")
    show_cols = [
        c
        for c in (
            "imported_at",
            "ro_number",
            "owner_name",
            "phone",
            "op_code",
            "op_desc",
            "line_amount",
            "status_label",
            "assigned_agent",
        )
        if c in declined.columns
    ]
    if show_cols:
        table = declined[show_cols].head(20).copy()
        if "imported_at" in table.columns:
            table["imported_at"] = pd.to_datetime(table["imported_at"], errors="coerce").dt.strftime(
                "%Y-%m-%d"
            )
        if "line_amount" in table.columns:
            table["line_amount"] = table["line_amount"].map(_fmt_declined_money)
        st.dataframe(table, use_container_width=True, hide_index=True)


def render_recall_pulse_dashboard(
    recalls: pd.DataFrame,
    metrics: dict,
    *,
    call_logs: pd.DataFrame | None = None,
    error: str = "",
) -> None:
    if recalls.empty:
        if error:
            st.warning(error)
            st.caption("Restart from **JARVIS Browser** on your Desktop, then click **Refresh data**.")
        else:
            st.info(
                "No recall campaigns yet. Set **RECALLPULSE_SUPABASE_URL** and "
                "**RECALLPULSE_SUPABASE_SERVICE_KEY** in `jarvis/.env`, then import recalls in RecallPulse."
            )
        return

    if not metrics:
        from jarvis.recall_pulse_snapshot import compute_recall_metrics

        metrics = compute_recall_metrics(
            recalls,
            call_logs if call_logs is not None else pd.DataFrame(),
            pd.DataFrame(),
            pd.DataFrame(),
        )
    _render_recall_outreach_dashboard(recalls, metrics, call_logs=call_logs)


_DASH_SECTIONS = ("ro_guard", "popps", "recall", "declined")
_DASH_LABELS = ("RO Guard", "POPPS", "RecallPulse", "Declined service")


def render_dashboards_tab(
    *,
    df: pd.DataFrame,
    metrics: dict,
    popps_entry: dict | None,
    popps_reviews: dict | None,
    popps_library: dict | None = None,
    recall_recalls: pd.DataFrame | None = None,
    recall_metrics: dict | None = None,
    recall_call_logs: pd.DataFrame | None = None,
    recall_declined: pd.DataFrame | None = None,
    recall_declined_metrics: dict | None = None,
    recall_error: str = "",
    ro_guard_error: str = "",
) -> None:
    if st.session_state.pop("jarvis_from_command_center", False):
        st.caption("Opened from command center — tap a metric on the HUD to jump here anytime.")

    requested = st.session_state.pop("jarvis_dash_section", None)
    if requested in _DASH_SECTIONS:
        st.session_state["jarvis_dash_section_radio"] = _DASH_LABELS[
            _DASH_SECTIONS.index(requested)
        ]

    selected_label = st.radio(
        "Dashboard section",
        _DASH_LABELS,
        horizontal=True,
        label_visibility="collapsed",
        key="jarvis_dash_section_radio",
    )
    section = _DASH_SECTIONS[_DASH_LABELS.index(selected_label)]

    if section == "ro_guard":
        render_ro_guard_dashboard(df, metrics, error=ro_guard_error)
    elif section == "popps":
        render_popps_dashboard(
            popps_entry,
            reviews=popps_reviews,
            library=popps_library,
        )
    elif section == "recall":
        render_recall_pulse_dashboard(
            recall_recalls if recall_recalls is not None else pd.DataFrame(),
            recall_metrics or {},
            call_logs=recall_call_logs,
            error=recall_error,
        )
    else:
        render_declined_service_dashboard(
            recall_declined if recall_declined is not None else pd.DataFrame(),
            recall_declined_metrics or {},
            call_logs=recall_call_logs,
            error=recall_error,
        )
