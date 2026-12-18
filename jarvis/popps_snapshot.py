"""Load Dealer POPPS reports from Supabase and format them for JARVIS context."""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from typing import Any


def _normalize_popps_library(raw: dict | None) -> dict:
    raw = raw or {}
    reports = raw.get("reports")
    if not isinstance(reports, dict):
        reports = {}
    return {
        "active_fingerprint": str(raw.get("active_fingerprint") or "").strip(),
        "reports": dict(reports),
    }


def _popps_period_sort_key(entry: dict) -> int:
    """YYYYMM for sorting — uses report period, filename, and upload time."""
    try:
        import sys
        from pathlib import Path

        root = str(Path(__file__).resolve().parents[2] / "ro_guard")
        if root not in sys.path:
            sys.path.insert(0, root)
        from core.popps_report import popps_period_sort_key
    except Exception:
        return int(entry.get("period_sort") or 0)

    report = entry.get("report") if isinstance(entry.get("report"), dict) else {}
    period_label = str(entry.get("period_label") or report.get("period_label") or "").strip()
    return popps_period_sort_key(
        period_label,
        file_name=str(entry.get("file_name") or ""),
        uploaded_at=str(entry.get("uploaded_at") or ""),
    )


def _enrich_entry_quarter_fields(entry: dict) -> dict:
    entry = dict(entry)
    period_sort = _popps_period_sort_key(entry)
    if period_sort:
        entry["period_sort"] = period_sort
    else:
        period_sort = int(entry.get("period_sort") or 0)
    if period_sort >= 100001:
        year = period_sort // 100
        month = period_sort % 100
        if 1 <= month <= 12:
            quarter = (month - 1) // 3 + 1
            entry["quarter_sort"] = year * 10 + quarter
            entry["quarter_label"] = f"Q{quarter} {year}"
    return entry


def _sort_popps_entries(entries: list[dict], *, newest_first: bool = False) -> list[dict]:
    enriched = [_enrich_entry_quarter_fields(entry) for entry in entries]
    return sorted(
        enriched,
        key=lambda entry: (
            int(entry.get("period_sort") or 0),
            str(entry.get("uploaded_at") or ""),
            str(entry.get("fingerprint") or ""),
        ),
        reverse=newest_first,
    )


def _month_value_from_period_sort(period_sort: int) -> str:
    if period_sort < 100001:
        return ""
    year = period_sort // 100
    month = period_sort % 100
    if month < 1 or month > 12:
        return ""
    return f"{year:04d}-{month:02d}"


def list_popps_month_options(library: dict | None) -> list[dict[str, str]]:
    """Month picker options for mobile — newest first."""
    reports = (library or {}).get("reports") if isinstance(library, dict) else {}
    if not isinstance(reports, dict):
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in _sort_popps_entries(list(reports.values()), newest_first=True):
        period_sort = int(entry.get("period_sort") or _popps_period_sort_key(entry) or 0)
        value = _month_value_from_period_sort(period_sort)
        if not value or value in seen:
            continue
        seen.add(value)
        label = str(entry.get("period_label") or "").strip()
        if not label and period_sort >= 100001:
            label = datetime(period_sort // 100, period_sort % 100, 1).strftime("%B %Y")
        out.append({"value": value, "label": label or value})
    return out


def resolve_popps_entry_for_month(library: dict | None, month: str) -> dict | None:
    """Pick archived POPPS report for YYYY-MM (e.g. 2026-05)."""
    text = str(month or "").strip()
    if not text or "-" not in text:
        return None
    try:
        year_s, month_s = text.split("-", 1)
        target = int(year_s) * 100 + int(month_s)
    except ValueError:
        return None
    reports = (library or {}).get("reports") if isinstance(library, dict) else {}
    if not isinstance(reports, dict):
        return None
    for entry in _sort_popps_entries(list(reports.values()), newest_first=True):
        period_sort = int(entry.get("period_sort") or _popps_period_sort_key(entry) or 0)
        if period_sort == target:
            return ensure_popps_entry(entry)
    return None


def _newest_library_fingerprint(reports: dict[str, dict]) -> str:
    """Newest POPPS report month on file (May 2026 beats March 2026, etc.)."""
    if not reports:
        return ""
    ordered = _sort_popps_entries(list(reports.values()), newest_first=True)
    return str(ordered[0].get("fingerprint") or "")


def _migrate_legacy_active_into_library(library: dict, active_blob: dict | None) -> dict:
    if not active_blob or not active_blob.get("report"):
        return library
    report = active_blob.get("report")
    if not isinstance(report, dict):
        return library
    file_name = str(active_blob.get("file_name") or "POPPS report").strip()
    fingerprint = str(active_blob.get("fingerprint") or "").strip()
    if not fingerprint:
        period = re.sub(r"\s+", " ", str(report.get("period_label") or "").strip())
        dealer = str(report.get("dealer_code") or "").strip()
        fingerprint = f"{dealer}|{period}|{file_name}"
    entry = {
        "fingerprint": fingerprint,
        "file_name": file_name,
        "period_label": str(report.get("period_label") or "").strip(),
        "dealer_code": str(report.get("dealer_code") or "").strip(),
        "uploaded_at": str(active_blob.get("uploaded_at") or ""),
        "uploaded_by": str(active_blob.get("uploaded_by") or "").strip(),
        "report": report,
    }
    if fingerprint not in library["reports"]:
        library["reports"][fingerprint] = entry
    if not library["active_fingerprint"]:
        library["active_fingerprint"] = fingerprint
    if library["reports"]:
        library["active_fingerprint"] = _newest_library_fingerprint(library["reports"])
    return library


def load_popps_library(supabase) -> dict:
    library = _normalize_popps_library({})
    if supabase is None:
        return library
    try:
        response = (
            supabase.table("dealer_settings")
            .select("popps_reports_library, popps_active_report")
            .eq("id", 1)
            .limit(1)
            .execute()
        )
        rows = response.data or []
        if not rows:
            return library
        library = _normalize_popps_library(rows[0].get("popps_reports_library"))
        library = _migrate_legacy_active_into_library(
            library,
            rows[0].get("popps_active_report"),
        )
        if library["reports"]:
            library["active_fingerprint"] = _newest_library_fingerprint(library["reports"])
        return library
    except Exception:
        return library


def _load_popps_reviews_for_fingerprint(supabase, fingerprint: str) -> dict[str, dict]:
    if supabase is None or not fingerprint:
        return {}
    try:
        response = (
            supabase.table("dealer_settings")
            .select("popps_reviews")
            .eq("id", 1)
            .limit(1)
            .execute()
        )
        rows = response.data or []
        if not rows:
            return {}
        blob = rows[0].get("popps_reviews") or {}
        reports = blob.get("reports") if isinstance(blob, dict) else {}
        if not isinstance(reports, dict):
            return {}
        report_blob = reports.get(fingerprint) or {}
        entries = report_blob.get("entries") if isinstance(report_blob, dict) else {}
        return dict(entries) if isinstance(entries, dict) else {}
    except Exception:
        return {}


def _days_since_timestamp(uploaded_at: str) -> int | None:
    text = str(uploaded_at or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - dt.astimezone(timezone.utc)
        return max(0, delta.days)
    except Exception:
        return None


_DAZE_VALUE_KEYS = (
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


def daze_has_values(daze: dict | None) -> bool:
    if not isinstance(daze, dict):
        return False
    return any(str(daze.get(key) or "").strip() for key in _DAZE_VALUE_KEYS)


def _normalize_popps_raw_text(text: str) -> str:
    text = str(text or "").replace("\r", "\n")
    text = text.replace("—", "-").replace("–", "-")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_money_token(raw: str) -> str:
    cleaned = str(raw or "").strip()
    if not cleaned or cleaned.upper() == "N/A":
        return ""
    if cleaned.startswith("$"):
        return cleaned
    digits = re.sub(r"[^\d.]", "", cleaned)
    if not digits:
        return ""
    try:
        return f"${float(digits):,.0f}"
    except ValueError:
        return ""


def _format_pct_token(raw: str) -> str:
    match = re.search(r"([\d.]+)", str(raw or ""))
    if not match:
        return ""
    try:
        return f"{float(match.group(1)):.2f}%"
    except ValueError:
        return ""


def _money_tokens_from_line(line: str) -> list[str]:
    """Dollar amounts on a DAZE Expense line (ignore small table integers)."""
    after_label = re.split(r"DAZE\s+Expense", line, maxsplit=1, flags=re.IGNORECASE)[-1]
    tokens = re.findall(r"\d[\d,]*", after_label)
    picked: list[str] = []
    for token in tokens:
        digits = re.sub(r"\D", "", token)
        if "," in token or len(digits) >= 3:
            picked.append(token)
    return picked


def _extract_three_percents_from_line(line: str) -> list[str]:
    """
    Pull Mar/Apr/May % from a DAZE line.
    Handles PDF spacing like '5. 53%' (not only '5.53%').
    """
    pairs = re.findall(r"(\d+)\s*\.\s*(\d+)\s*%", line)
    if len(pairs) >= 3:
        return [f"{whole}.{frac}%" for whole, frac in pairs[:3]]

    compact = re.findall(r"(\d+\.\d+)\s*%", line)
    if len(compact) >= 3:
        return [f"{value}%" if not str(value).endswith("%") else str(value) for value in compact[:3]]

    loose = re.findall(r"([\d.]+)\s*%", line)
    if len(loose) >= 3 and all("." in token and len(token) > 2 for token in loose[:3]):
        return [_format_pct_token(token) for token in loose[:3]]
    return []


def _parse_daze_from_text(raw: str) -> dict[str, str]:
    """
    Parse DAZE rows line-by-line (matches Dealer POPPS PDF layout).
    More reliable than whole-document regex when columns are spaced apart.
    """
    parsed: dict[str, str] = {}
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        if re.search(r"Dealership\s+DAZE", stripped, re.IGNORECASE):
            pcts = _extract_three_percents_from_line(stripped)
            if len(pcts) >= 3:
                parsed["dealership_march"] = pcts[0]
                parsed["dealership_april"] = pcts[1]
                parsed["dealership_may"] = pcts[2]
            continue

        if re.search(r"Business\s+Center\s+DAZE", stripped, re.IGNORECASE):
            pcts = _extract_three_percents_from_line(stripped)
            if len(pcts) >= 3:
                parsed["business_center_march"] = pcts[0]
                parsed["business_center_april"] = pcts[1]
                parsed["business_center_may"] = pcts[2]
            continue

        if re.search(r"DAZE\s+Expense", stripped, re.IGNORECASE):
            money = _money_tokens_from_line(stripped)
            if len(money) >= 3:
                parsed["expense_march"] = _parse_money_token(money[0])
                parsed["expense_april"] = _parse_money_token(money[1])
                parsed["expense_may"] = _parse_money_token(money[2])

    return parsed


def _parse_daze_whole_text(raw: str) -> dict[str, str]:
    """Fallback: single-line regex on normalized document text."""
    parsed: dict[str, str] = {}

    dealer = re.search(
        r"Dealership\s+DAZE\s*:?\s*([\d.]+)\s*%?\s*([\d.]+)\s*%?\s*([\d.]+)\s*%?",
        raw,
        re.IGNORECASE,
    )
    if dealer:
        parsed["dealership_march"] = _format_pct_token(dealer.group(1))
        parsed["dealership_april"] = _format_pct_token(dealer.group(2))
        parsed["dealership_may"] = _format_pct_token(dealer.group(3))

    center = re.search(
        r"Business\s+Center\s+DAZE\s*:?\s*([\d.]+)\s*%?\s*([\d.]+)\s*%?\s*([\d.]+)\s*%?",
        raw,
        re.IGNORECASE,
    )
    if center:
        parsed["business_center_march"] = _format_pct_token(center.group(1))
        parsed["business_center_april"] = _format_pct_token(center.group(2))
        parsed["business_center_may"] = _format_pct_token(center.group(3))

    expense = re.search(
        r"DAZE\s+Expense\s*:?\s*\$?\s*([\d,]+)\s+\$?\s*([\d,]+)\s+\$?\s*([\d,]+)",
        raw,
        re.IGNORECASE,
    )
    if expense:
        parsed["expense_march"] = _parse_money_token(expense.group(1))
        parsed["expense_april"] = _parse_money_token(expense.group(2))
        parsed["expense_may"] = _parse_money_token(expense.group(3))

    return parsed


def _parse_money_number(raw: str) -> float | None:
    digits = re.sub(r"[^\d.]", "", str(raw or ""))
    if not digits:
        return None
    try:
        return float(digits)
    except ValueError:
        return None


def _daze_value_valid(key: str, raw: str) -> bool:
    text = str(raw or "").strip()
    if not text or text in ("—", "-", "N/A", "n/a", "NA"):
        return False
    if key.startswith("expense_"):
        amount = _parse_money_number(text)
        return amount is not None and amount >= 500
    if key.startswith("business_center_"):
        zone = _parse_money_number(text)
        return zone is not None and zone >= 50
    return bool(text)


def daze_is_complete(daze: dict | None) -> bool:
    if not isinstance(daze, dict):
        return False
    return all(_daze_value_valid(key, daze.get(key)) for key in _DAZE_VALUE_KEYS)


def daze_looks_corrupt(daze: dict | None) -> bool:
    """Detect broken cloud snapshots (5.%, $1, $808, missing warranty $, etc.)."""
    if not isinstance(daze, dict):
        return True
    if not daze_is_complete(daze):
        return True
    for key in ("dealership_march", "dealership_april", "dealership_may"):
        text = str(daze.get(key) or "").strip()
        if re.fullmatch(r"\d+\.\s*%", text) or re.fullmatch(r"\d+\.%", text):
            return True
    for key in ("expense_march", "expense_april", "expense_may"):
        amount = _parse_money_number(daze.get(key))
        if amount is not None and amount < 500:
            return True
    for key in ("business_center_march", "business_center_april", "business_center_may"):
        zone = _parse_money_number(daze.get(key))  # re-use parser for percent numbers
        if zone is not None and zone < 1:
            return True
    return False


def hydrate_daze_in_report(report: dict | None) -> dict:
    """Re-parse DAZE from stored PDF text — overwrites bad values saved earlier."""
    report = dict(report or {})
    daze = dict(report.get("daze") if isinstance(report.get("daze"), dict) else {})
    original_raw = str(report.get("raw_text") or "")
    raw = _normalize_popps_raw_text(original_raw)
    if not raw:
        report["daze"] = daze
        return report

    line_parsed = _parse_daze_from_text(original_raw)
    if not daze_has_values(line_parsed):
        line_parsed = _parse_daze_from_text(raw)
    whole_parsed = _parse_daze_whole_text(raw)
    merged: dict[str, str] = {}
    for key in _DAZE_VALUE_KEYS:
        value = line_parsed.get(key) or whole_parsed.get(key) or ""
        if str(value).strip():
            merged[key] = value

    months = ("march", "april", "may")
    complete = (
        all(merged.get(f"dealership_{m}") for m in months)
        and all(merged.get(f"business_center_{m}") for m in months)
        and all(merged.get(f"expense_{m}") for m in months)
    )
    if complete:
        report["daze"] = merged
    elif merged:
        for key, value in merged.items():
            daze[key] = value
        report["daze"] = daze
    elif daze_looks_corrupt(daze):
        report["daze"] = {}

    return report


def ensure_popps_entry(entry: dict | None) -> dict | None:
    """Hydrate report; return None if entry is unusable after repair."""
    if not entry:
        return None
    out = dict(entry)
    report = out.get("report")
    if isinstance(report, dict):
        out["report"] = hydrate_daze_in_report(report)
        if daze_looks_corrupt((out["report"] or {}).get("daze")):
            return None
    return out


def _trusted_popps_candidates(
    cloud_entry: dict | None,
    local_entry: dict | None,
    library: dict | None,
) -> list[dict]:
    seen: set[str] = set()
    candidates: list[dict] = []

    def add(entry: dict | None) -> None:
        if not entry:
            return
        fingerprint = str(entry.get("fingerprint") or "")
        if fingerprint and fingerprint in seen:
            return
        if fingerprint:
            seen.add(fingerprint)
        candidates.append(dict(entry))

    for entry in (library or {}).get("reports", {}).values():
        add(entry)
    add(cloud_entry)
    add(local_entry)
    return _sort_popps_entries(candidates, newest_first=True)


def resolve_trusted_popps_entry(
    cloud_entry: dict | None,
    local_entry: dict | None,
    library: dict | None = None,
) -> tuple[dict | None, dict | None, list[str]]:
    """
    Pick the newest POPPS month with complete, trustworthy DAZE numbers.
    Returns (entry, cleaned_local_entry_or_none, status_messages).
    """
    notes: list[str] = []
    had_bad_local = False
    pdf_entry: dict | None = None
    pdf_err = ""

    if not os.getenv("JARVIS_SKIP_DOWNLOADS_POPPS", "").strip():
        try:
            from jarvis.popps_pdf import try_load_downloads_popps_pdf

            pdf_entry, pdf_err = try_load_downloads_popps_pdf()
        except Exception as exc:
            pdf_entry, pdf_err = None, str(exc)

    if pdf_entry and not daze_looks_corrupt((pdf_entry.get("report") or {}).get("daze")):
        period = str(pdf_entry.get("period_label") or "").strip()
        notes.append(
            f"Using **{pdf_entry.get('file_name', 'POPPS PDF')}** from Downloads"
            + (f" ({period})" if period else "")
            + " — full DAZE including warranty dollars."
        )
        return pdf_entry, pdf_entry, notes

    for entry in _trusted_popps_candidates(cloud_entry, local_entry, library):
        repaired = ensure_popps_entry(entry)
        if not repaired:
            continue
        daze = (repaired.get("report") or {}).get("daze")
        if daze_looks_corrupt(daze):
            if entry is local_entry or str(entry.get("uploaded_by") or "") == "JARVIS local PDF":
                had_bad_local = True
            continue
        period = str(repaired.get("period_label") or "POPPS").strip()
        file_name = str(repaired.get("file_name") or "").strip()
        notes.append(f"Showing latest month on file: **{period}** ({file_name}).")
        keep_local = (
            str(repaired.get("uploaded_by") or "") == "JARVIS local PDF"
            or entry is local_entry
        )
        return repaired, repaired if keep_local else None, notes

    if had_bad_local:
        notes.append("Cleared stale local POPPS data (wrong month or incomplete DAZE).")

    if pdf_err:
        notes.append(pdf_err)
    notes.append("Cloud POPPS data is incomplete. Re-upload the latest month in RO Guard → POPPS Report.")
    return None, None, notes


def hydrate_popps_entry(entry: dict | None) -> dict | None:
    if not entry:
        return None
    out = dict(entry)
    report = out.get("report")
    if isinstance(report, dict):
        out["report"] = hydrate_daze_in_report(report)
    return out


def pick_newest_popps_entry(library: dict) -> dict | None:
    """Entry for the most recent POPPS month saved in Supabase."""
    reports = library.get("reports") or {}
    if not reports:
        return None
    fingerprint = _newest_library_fingerprint(reports)
    if not fingerprint:
        fingerprint = str(library.get("active_fingerprint") or "").strip()
    entry = reports.get(fingerprint)
    return hydrate_popps_entry(dict(entry) if entry else None)


def _str(value: Any, default: str = "—") -> str:
    text = str(value or "").strip()
    return text if text else default


def _format_summary_rows(rows: list[dict], *, label: str, limit: int = 8) -> list[str]:
    lines = [f"", f"{label}"]
    if not rows:
        lines.append("- (none parsed)")
        return lines
    for row in rows[:limit]:
        code = _str(row.get("labor_operation_code"))
        desc = _str(row.get("repair_description"))
        total = _str(row.get("total_conditions"))
        mar = _str(row.get("march_percent") or row.get("march_group_value"))
        apr = _str(row.get("april_percent") or row.get("april_group_value"))
        may = _str(row.get("may_percent") or row.get("may_group_value") or row.get("may_expense"))
        concern = _str(row.get("concern_type"))
        lines.append(
            f"- {code} {desc}: conditions {total}; Mar/Apr/May {mar}/{apr}/{may}"
            + (f"; concern {concern}" if concern != "—" else "")
        )
    if len(rows) > limit:
        lines.append(f"- … plus {len(rows) - limit} more")
    return lines


def format_popps_context(entry: dict, *, library: dict | None = None, reviews: dict | None = None) -> str:
    """Turn one saved POPPS library entry into plain text for the LLM."""
    report = entry.get("report")
    if not isinstance(report, dict):
        return ""

    library = library or {}
    reviews = reviews or {}
    file_name = _str(entry.get("file_name"), "")
    period_label = _str(entry.get("period_label") or report.get("period_label"), "POPPS report")
    dealer_code = _str(report.get("dealer_code"), "")
    dealer_name = _str(report.get("dealer_name"), "")
    quarter_label = _str(entry.get("quarter_label"), "")
    uploaded_at = _str(entry.get("uploaded_at"), "")[:19].replace("T", " ")
    archive_count = len(library.get("reports") or {})

    note_count = sum(1 for item in reviews.values() if str(item.get("note") or "").strip())
    priority_sections = report.get("priority_sections") or []
    sections_needing_notes = 0
    for section in priority_sections:
        if not isinstance(section, dict):
            continue
        rank = str(section.get("priority_rank") or "").strip().upper()
        if rank.startswith("MSG"):
            continue
        if section.get("claims") or section.get("no_claims_message"):
            sections_needing_notes += 1

    lines = [
        "DEALER POPPS REPORT (Stellantis Performance Overview)",
        "======================================================",
        f"Displaying: most recent POPPS month on file — {period_label}",
        f"Period: {period_label}",
        f"File: {file_name}" if file_name else "File: (unknown)",
        f"Dealer: {dealer_code}" + (f" — {dealer_name}" if dealer_name != "—" else ""),
    ]
    if quarter_label != "—":
        lines.append(f"Calendar quarter: {quarter_label}")
    if uploaded_at != "—":
        lines.append(f"Uploaded: {uploaded_at} UTC")
    if archive_count > 1:
        lines.append(
            f"POPPS archive on file: {archive_count} monthly report(s); "
            "JARVIS uses the newest report period above for chat and dashboards"
        )

    days = _days_since_timestamp(str(entry.get("uploaded_at") or ""))
    if days is not None:
        lines.append(f"Days since upload: {days}")
    if sections_needing_notes:
        lines.append(
            f"Claim notes in RO Guard: {note_count} saved note(s); "
            f"{sections_needing_notes} repair group(s) expect claim notes"
        )

    daze = report.get("daze") if isinstance(report.get("daze"), dict) else {}
    if daze:
        lines.extend([
            "",
            "DAZE (Days in Approved Zone for Expense) — dealership vs business center",
            f"- Dealership %: Mar {_str(daze.get('dealership_march'))} | "
            f"Apr {_str(daze.get('dealership_april'))} | May {_str(daze.get('dealership_may'))}",
            f"- Business center %: Mar {_str(daze.get('business_center_march'))} | "
            f"Apr {_str(daze.get('business_center_april'))} | May {_str(daze.get('business_center_may'))}",
            f"- Expense $: Mar {_str(daze.get('expense_march'))} | "
            f"Apr {_str(daze.get('expense_april'))} | May {_str(daze.get('expense_may'))}",
        ])

    lines.extend(_format_summary_rows(report.get("top_problems") or [], label="TOP PROBLEMS (labor ops)", limit=10))
    lines.extend(
        _format_summary_rows(
            report.get("early_warning") or [],
            label="EARLY WARNING INDICATORS",
            limit=8,
        )
    )

    customer_care = report.get("customer_care") or []
    if customer_care:
        lines.extend(["", "CUSTOMER CARE / BUSINESS CENTER METRICS"])
        for row in customer_care[:12]:
            if not isinstance(row, dict):
                continue
            lines.append(
                f"- {_str(row.get('metric_name'))}: Mar {_str(row.get('march_value'))} | "
                f"Apr {_str(row.get('april_value'))} | May {_str(row.get('may_value'))}"
            )

    if priority_sections:
        lines.extend(["", "PRIORITY REPAIR GROUPS (add notes in RO Guard POPPS tab)"])
        for section in priority_sections[:14]:
            if not isinstance(section, dict):
                continue
            rank = _str(section.get("priority_rank"))
            desc = _str(section.get("repair_description"))
            op = _str(section.get("labor_operation_code"))
            quarters = _str(section.get("quarters_on_popps"))
            total = _str(section.get("total_conditions"))
            concerns = _str(section.get("concern_codes_plain") or section.get("concern_codes_raw"))
            lines.append(
                f"- Priority {rank} · {op} · {desc}: {total} conditions; "
                f"on POPPS {quarters}; concerns {concerns}"
            )
            claims = section.get("claims") or []
            for claim in claims[:3]:
                if not isinstance(claim, dict):
                    continue
                lines.append(
                    f"    · claim { _str(claim.get('claim_condition_or_number')) } | "
                    f"tech {_str(claim.get('technician_id'))} | "
                    f"${_str(claim.get('expense_amount'))} | "
                    f"days {_str(claim.get('days_to_process'))} | "
                    f"{_str(claim.get('concern_codes_plain') or claim.get('concern_codes_raw'))}"
                )
            if len(claims) > 3:
                lines.append(f"    · … plus {len(claims) - 3} more sample claim(s)")
        if len(priority_sections) > 14:
            lines.append(f"- … plus {len(priority_sections) - 14} more priority section(s)")

    warnings = report.get("parse_warnings") or []
    if warnings:
        lines.extend(["", "PARSE NOTES"])
        for warning in warnings[:5]:
            lines.append(f"- {_str(warning)}")

    lines.extend([
        "",
        "POPPS NOTES FOR ASSISTANT",
        "- POPPS is OEM dealer performance data (separate from RO Guard audit reviews).",
        "- DAZE compares your dealership to the business center; lower dealership % vs zone is risk.",
        "- Priority sections need claim notes in RO Guard within ~15 days of upload.",
        "- Do not invent labor op codes, percentages, or dollar amounts not listed above.",
    ])
    return "\n".join(lines)


def _entry_from_legacy_active(active_blob: dict | None) -> dict | None:
    if not active_blob or not active_blob.get("report"):
        return None
    report = active_blob.get("report")
    if not isinstance(report, dict):
        return None
    file_name = str(active_blob.get("file_name") or "POPPS report").strip()
    period = re.sub(r"\s+", " ", str(report.get("period_label") or "").strip())
    dealer = str(report.get("dealer_code") or "").strip()
    fingerprint = str(active_blob.get("fingerprint") or "").strip()
    if not fingerprint:
        fingerprint = f"{dealer}|{period}|{file_name}"
    return hydrate_popps_entry(
        {
            "fingerprint": fingerprint,
            "file_name": file_name,
            "period_label": period,
            "dealer_code": dealer,
            "uploaded_at": str(active_blob.get("uploaded_at") or ""),
            "uploaded_by": str(active_blob.get("uploaded_by") or "").strip(),
            "report": report,
        }
    )


def load_active_popps_bundle(supabase) -> tuple[dict | None, dict, dict[str, dict], str]:
    """Return (active entry, library, review notes by entry_key, error)."""
    if supabase is None:
        return None, _normalize_popps_library({}), {}, ""
    library = load_popps_library(supabase)
    entry = pick_newest_popps_entry(library)
    if not entry:
        try:
            response = (
                supabase.table("dealer_settings")
                .select("popps_active_report")
                .eq("id", 1)
                .limit(1)
                .execute()
            )
            rows = response.data or []
            if rows:
                entry = _entry_from_legacy_active(rows[0].get("popps_active_report"))
        except Exception:
            entry = None
    if not entry:
        return None, library, {}, ""
    fingerprint = str(entry.get("fingerprint") or library.get("active_fingerprint") or "")
    reviews = _load_popps_reviews_for_fingerprint(supabase, fingerprint)
    return entry, library, reviews, ""


def load_popps_context(supabase) -> tuple[str, str]:
    """Return (formatted POPPS text, error message)."""
    entry, library, reviews, err = load_active_popps_bundle(supabase)
    if not entry:
        return "", err
    text = format_popps_context(entry, library=library, reviews=reviews)
    if not text:
        return "", "POPPS report on file could not be formatted."
    return text, err
