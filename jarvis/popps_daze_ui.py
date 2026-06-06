"""POPPS DAZE three-month overview — matches RO Guard POPPS tab layout."""

from __future__ import annotations

import html
import re

import streamlit as st

DAZE_ACRONYM = "DAZE"
DAZE_FULL_NAME = "Dealer Average Zone Expense"
DAZE_LABEL = f"{DAZE_ACRONYM} ({DAZE_FULL_NAME})"
DAZE_WAM_DEFINITION = (
    f"{DAZE_LABEL} is a DWIN warranty performance measure. Your dealership index is compared "
    "to the business center (zone) benchmark each month. DAZE expense is warranty dollars "
    "counted in that measure."
)
DAZE_HELP_DEALERSHIP = DAZE_WAM_DEFINITION
DAZE_HELP_BUSINESS_CENTER = (
    f"{DAZE_WAM_DEFINITION} This value is the zone (Business Center) benchmark for comparison."
)
DAZE_HELP_EXPENSE = (
    f"{DAZE_FULL_NAME} ({DAZE_ACRONYM}) expense dollars for this month — warranty costs "
    "counted in the DAZE measure per WAM / DWIN POPPS reporting."
)
DAZE_COMPARE_MARGIN_PCT = 0.35
MONTH_LABELS = ("March", "April", "May")

_DAZE_CSS = """
.popps-daze-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 20px;
  margin: 0.35rem 0 0.85rem 0;
  font-size: 0.88rem !important;
  color: #7a9bb8 !important;
}
.popps-daze-legend span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.popps-daze-swatch {
  width: 11px;
  height: 11px;
  border-radius: 3px;
  display: inline-block;
}
.popps-daze-month-heading {
  font-family: "Orbitron", sans-serif;
  font-size: 1rem;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: #00d4ff !important;
  margin: 0 0 0.65rem 0;
  text-align: center;
}
.popps-daze-section-title {
  font-family: "Orbitron", sans-serif;
  font-size: 0.95rem;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: #6ee7ff !important;
  margin: 1.25rem 0 0.35rem 0;
}
div[data-testid="stVerticalBlockBorderWrapper"] {
  margin-bottom: 0.55rem;
  background: rgba(8, 20, 40, 0.72) !important;
  border-color: rgba(0, 212, 255, 0.22) !important;
}
.popps-daze-metric-label-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px !important;
}
.popps-daze-metric-label {
  color: #7a9bb8 !important;
  font-size: 0.84rem !important;
  line-height: 1.35 !important;
  margin-bottom: 6px !important;
  flex: 1;
  min-width: 0;
}
.popps-daze-metric-label-row .popps-daze-metric-label {
  margin-bottom: 0 !important;
}
.popps-daze-help {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 1.05rem;
  height: 1.05rem;
  border-radius: 50%;
  border: 1px solid rgba(0, 212, 255, 0.35);
  color: #7a9bb8 !important;
  font-size: 0.68rem !important;
  font-weight: 700 !important;
  cursor: help;
}
.popps-daze-metric-value {
  font-family: "Rajdhani", sans-serif;
  font-size: 1.45rem !important;
  font-weight: 700 !important;
  line-height: 1.2 !important;
  margin: 0 !important;
  white-space: nowrap !important;
  overflow: visible !important;
  word-break: keep-all !important;
}
.popps-daze-metric-hint {
  color: #7a9bb8 !important;
  font-size: 0.78rem !important;
  margin-top: 4px !important;
}
.popps-daze-good { color: #34d399 !important; }
.popps-daze-watch { color: #fbbf24 !important; }
.popps-daze-high { color: #f87171 !important; }
.popps-daze-neutral { color: #d8ecff !important; }
.popps-daze-swatch-good { background: #34d399; }
.popps-daze-swatch-watch { background: #fbbf24; }
.popps-daze-swatch-high { background: #f87171; }
"""


def inject_popps_daze_styles() -> None:
    st.markdown(f"<style>{_DAZE_CSS}</style>", unsafe_allow_html=True)


def _parse_percent_number(raw: str) -> float | None:
    match = re.search(r"([\d.]+)", str(raw or "").replace(",", ""))
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def _parse_money_number(raw: str) -> float | None:
    match = re.search(r"([\d,]+(?:\.\d+)?)", str(raw or "").replace("$", ""))
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:
        return None


def _daze_compare_zone(dealer_raw: str, zone_raw: str) -> tuple[str, str]:
    dealer = _parse_percent_number(dealer_raw)
    zone = _parse_percent_number(zone_raw)
    if dealer is None or zone is None:
        return "neutral", ""
    if zone > 75 and dealer < 25:
        return "neutral", "Zone benchmark unavailable for color compare"
    diff = dealer - zone
    zone_display = str(zone_raw or "").strip() or f"{zone:g}%"
    if diff <= -DAZE_COMPARE_MARGIN_PCT:
        return "good", f"At or below zone ({zone_display})"
    if diff <= DAZE_COMPARE_MARGIN_PCT:
        return "watch", f"Near zone average ({zone_display})"
    return "high", f"Above zone ({zone_display})"


def _daze_expense_trend(current_raw: str, prior_raw: str | None) -> tuple[str, str]:
    current = _parse_money_number(current_raw)
    prior = _parse_money_number(prior_raw) if prior_raw else None
    if current is None or prior is None:
        return "neutral", ""
    diff = current - prior
    if diff < -1:
        return "good", f"Down ${abs(diff):,.0f} vs prior month"
    if diff > 1:
        return "high", f"Up ${diff:,.0f} vs prior month"
    return "watch", "Flat vs prior month"


def _daze_metric_label_html(label: str, help_text: str = "") -> str:
    safe_label = html.escape(str(label or ""))
    if not str(help_text or "").strip():
        return f'<div class="popps-daze-metric-label">{safe_label}</div>'
    safe_help = html.escape(str(help_text), quote=True)
    return (
        f'<div class="popps-daze-metric-label-row">'
        f'<span class="popps-daze-metric-label">{safe_label}</span>'
        f'<span class="popps-daze-help" title="{safe_help}" aria-label="Metric help">?</span>'
        f"</div>"
    )


def _render_daze_colored_metric(
    label: str,
    value: str,
    *,
    tone: str,
    hint: str = "",
    help_text: str = "",
) -> None:
    display = html.escape(str(value or "").strip() or "—")
    hint_html = (
        f'<div class="popps-daze-metric-hint">{html.escape(hint)}</div>' if hint else ""
    )
    with st.container(border=True):
        st.markdown(
            f'<div class="popps-daze-metric-card">'
            f"{_daze_metric_label_html(label, help_text)}"
            f'<div class="popps-daze-metric-value popps-daze-{tone}">{display}</div>'
            f"{hint_html}"
            f"</div>",
            unsafe_allow_html=True,
        )


def _daze_has_values(daze: dict) -> bool:
    keys = (
        "dealership_march",
        "dealership_april",
        "dealership_may",
        "business_center_march",
        "business_center_april",
        "business_center_may",
        "expense_march",
        "expense_april",
        "expense_may",
    )
    return any(str(daze.get(key) or "").strip() for key in keys)


def render_popps_daze_overview(daze: dict) -> None:
    """Three-column March / April / May cards like RO Guard POPPS tab."""
    daze = dict(daze or {})
    has_pct = any(
        str(daze.get(key) or "").strip()
        for key in (
            "dealership_march",
            "dealership_april",
            "dealership_may",
            "business_center_march",
            "business_center_april",
            "business_center_may",
        )
    )
    if not has_pct and not _daze_has_values(daze):
        st.warning(
            "DAZE numbers are not in this saved POPPS file yet. "
            "In **RO Guard → POPPS Report**, upload the latest Dealer POPPS PDF again "
            "(wait for the success message), then in JARVIS click **Refresh data**."
        )
        return

    if not any(str(daze.get(f"expense_{m}") or "").strip() for m in ("march", "april", "may")):
        st.warning(
            "DAZE warranty dollar amounts are missing. Click **Refresh data** in the sidebar. "
            "If still empty, re-upload the POPPS PDF in RO Guard."
        )

    inject_popps_daze_styles()
    st.markdown(
        f'<div class="popps-daze-section-title">Three-month dealership overview ({DAZE_LABEL})</div>',
        unsafe_allow_html=True,
    )
    st.caption(DAZE_WAM_DEFINITION)
    st.markdown(
        '<div class="popps-daze-legend">'
        '<span><i class="popps-daze-swatch popps-daze-swatch-good"></i> '
        "At or below zone — favorable</span>"
        '<span><i class="popps-daze-swatch popps-daze-swatch-watch"></i> '
        "Near zone average</span>"
        '<span><i class="popps-daze-swatch popps-daze-swatch-high"></i> '
        "Above zone — higher spend vs benchmark</span>"
        "</div>",
        unsafe_allow_html=True,
    )

    dealership = [
        str(daze.get("dealership_march") or "").strip(),
        str(daze.get("dealership_april") or "").strip(),
        str(daze.get("dealership_may") or "").strip(),
    ]
    business_center = [
        str(daze.get("business_center_march") or "").strip(),
        str(daze.get("business_center_april") or "").strip(),
        str(daze.get("business_center_may") or "").strip(),
    ]
    expense = [
        str(daze.get("expense_march") or "").strip(),
        str(daze.get("expense_april") or "").strip(),
        str(daze.get("expense_may") or "").strip(),
    ]

    overview = st.columns(3)
    for idx, col in enumerate(overview):
        with col:
            st.markdown(
                f'<div class="popps-daze-month-heading">{MONTH_LABELS[idx]}</div>',
                unsafe_allow_html=True,
            )
            dealer_tone, dealer_hint = _daze_compare_zone(
                dealership[idx], business_center[idx]
            )
            _render_daze_colored_metric(
                f"Dealership {DAZE_LABEL}",
                dealership[idx] or "—",
                tone=dealer_tone,
                hint=dealer_hint,
                help_text=DAZE_HELP_DEALERSHIP,
            )
            _render_daze_colored_metric(
                f"Business Center {DAZE_LABEL} (zone benchmark)",
                business_center[idx] or "—",
                tone="neutral",
                hint="Compare to your dealership index above",
                help_text=DAZE_HELP_BUSINESS_CENTER,
            )
            prior_expense = expense[idx - 1] if idx > 0 else None
            expense_tone, expense_hint = _daze_expense_trend(expense[idx], prior_expense)
            _render_daze_colored_metric(
                f"{DAZE_LABEL} — warranty dollars",
                expense[idx] or "—",
                tone=expense_tone,
                hint=expense_hint,
                help_text=DAZE_HELP_EXPENSE,
            )
