"""Parse Dealer POPPS PDFs using the same logic as RO Guard."""

from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_RO_GUARD_ROOT = Path(__file__).resolve().parents[2] / "ro_guard"


def _ro_guard_parser():
    root = str(_RO_GUARD_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    from core.popps_report import (
        parse_popps_pdf,
        popps_period_sort_key,
        popps_quarter_from_period_sort,
        popps_report_to_storage_dict,
    )

    return parse_popps_pdf, popps_report_to_storage_dict, popps_period_sort_key, popps_quarter_from_period_sort


def _downloads_popps_pdf_paths() -> list[Path]:
    downloads = Path.home() / "Downloads"
    if not downloads.is_dir():
        return []
    patterns = ("May*.pdf", "MAY*.pdf", "April*.pdf", "March*.pdf", "*26.pdf", "POPPS*.pdf")
    found: dict[str, Path] = {}
    for pattern in patterns:
        for path in downloads.glob(pattern):
            if path.is_file():
                found[str(path.resolve())] = path
    return sorted(found.values(), key=lambda path: path.stat().st_mtime, reverse=True)


def try_load_downloads_popps_pdf() -> tuple[dict | None, str]:
    """Load the newest POPPS PDF in Downloads (prefers May 2026 over March 2026)."""
    candidates = _downloads_popps_pdf_paths()
    if not candidates:
        return None, "No POPPS PDF found in Downloads (looked for May/March/*26.pdf)."

    best_entry: dict | None = None
    best_sort = 0
    last_err = ""

    for path in candidates:
        entry, err = popps_entry_from_pdf_bytes(path.read_bytes(), path.name)
        if err:
            last_err = err
            continue
        period_sort = int(entry.get("period_sort") or 0)
        daze = (entry.get("report") or {}).get("daze") or {}
        from jarvis.popps_snapshot import daze_looks_corrupt

        if daze_looks_corrupt(daze):
            continue
        if period_sort >= best_sort:
            best_sort = period_sort
            best_entry = entry

    if best_entry:
        return best_entry, ""
    return None, last_err or "Could not parse a complete POPPS PDF from Downloads."


def popps_entry_from_pdf_bytes(pdf_bytes: bytes, file_name: str) -> tuple[dict | None, str]:
    """Return (library entry dict, error message)."""
    if not pdf_bytes:
        return None, "PDF file is empty."
    try:
        (
            parse_popps_pdf,
            popps_report_to_storage_dict,
            popps_period_sort_key,
            popps_quarter_from_period_sort,
        ) = _ro_guard_parser()
        report = parse_popps_pdf(pdf_bytes)
        report_dict = popps_report_to_storage_dict(report)
    except Exception as exc:
        return None, f"Could not parse POPPS PDF: {exc}"

    period_label = str(report.period_label or "").strip()
    dealer_code = str(report.dealer_code or "").strip()
    fingerprint = f"{dealer_code}|{re.sub(r' +', ' ', period_label)}|{file_name.strip()}"
    uploaded_at = datetime.now(timezone.utc).isoformat()
    period_sort = popps_period_sort_key(period_label, file_name=file_name, uploaded_at=uploaded_at)
    quarter_sort, quarter_label = popps_quarter_from_period_sort(period_sort)

    entry: dict[str, Any] = {
        "fingerprint": fingerprint,
        "file_name": file_name.strip() or "POPPS report.pdf",
        "period_label": period_label,
        "period_sort": period_sort,
        "quarter_sort": quarter_sort,
        "quarter_label": quarter_label,
        "dealer_code": dealer_code,
        "uploaded_at": uploaded_at,
        "uploaded_by": "JARVIS local PDF",
        "report": report_dict,
    }
    return entry, ""
