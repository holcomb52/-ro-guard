"""Morning brief text — no Streamlit dependency (safe for cloud API)."""

from __future__ import annotations

from datetime import datetime


def build_static_brief(metrics: dict) -> str:
    if not metrics or not metrics.get("review_count"):
        return "No review data loaded yet. Connect Supabase to activate your morning brief."

    pending = int(metrics.get("pending_outcome_count", 0))
    rejected = int(metrics.get("rejected_count", 0))
    protected = float(metrics.get("protected_value", 0))
    needs_review = int(metrics.get("needs_review_count", 0))

    focus = []
    if pending:
        focus.append(f"{pending} claim(s) still pending an OEM outcome")
    if rejected:
        focus.append(f"{rejected} rejection(s) on record")
    if needs_review:
        focus.append(f"{needs_review} RO(s) flagged needs review")
    focus_line = ", ".join(focus) if focus else "no urgent outcome backlog detected"

    period_label = str(metrics.get("report_period_label") or "Month to date").strip()
    return (
        f"Morning snapshot · {datetime.now().strftime('%A, %B %d')}\n"
        f"Scope: {period_label}\n\n"
        f"You have {metrics.get('review_count', 0):,} reviews in scope with "
        f"{metrics.get('first_pass_pct_resolved', 0):.1f}% first-pass paid on resolved claims. "
        f"Average days to submit: {metrics.get('avg_days_to_submit', 0):.1f}. "
        f"Protected value flagged: ${protected:,.0f}. Priority watch: {focus_line}."
    )
