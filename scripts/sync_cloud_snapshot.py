#!/usr/bin/env python3
"""Pull RO Guard + RecallPulse tables via curl and save local JARVIS snapshot."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jarvis.cloud_snapshot import save_snapshot
from jarvis.config import (
    DECLINED_SERVICE_LIMIT,
    RECALLPULSE_LIMIT,
    RECALLPULSE_SUPABASE_KEY,
    RECALLPULSE_SUPABASE_URL,
    REVIEW_LIMIT,
    SUPABASE_KEY,
    SUPABASE_URL,
)
from jarvis.recall_pulse_snapshot import (
    compute_declined_metrics,
    compute_recall_metrics,
    load_activity_log,
    load_call_logs,
    load_declined_service,
    load_recalls,
    normalize_call_logs_dataframe,
    normalize_declined_dataframe,
    normalize_recalls_dataframe,
)
from jarvis.review_snapshot import load_reviews, normalize_reviews_dataframe
from jarvis.supabase_rest import SupabaseRestClient


def main() -> int:
    errors: list[str] = []
    payload: dict = {}

    if SUPABASE_URL and SUPABASE_KEY:
        ro = SupabaseRestClient(SUPABASE_URL, SUPABASE_KEY)
        try:
            reviews = normalize_reviews_dataframe(load_reviews(ro, limit=REVIEW_LIMIT))
            payload["ro_reviews"] = reviews.to_dict(orient="records")
            print(f"RO Guard reviews: {len(reviews):,}")
        except Exception as exc:
            errors.append(f"RO Guard: {exc}")
            print(f"RO Guard FAILED: {exc}")
    else:
        errors.append("RO Guard not configured")

    if RECALLPULSE_SUPABASE_URL and RECALLPULSE_SUPABASE_KEY:
        rp = SupabaseRestClient(RECALLPULSE_SUPABASE_URL, RECALLPULSE_SUPABASE_KEY)
        try:
            raw_recalls = load_recalls(rp, limit=RECALLPULSE_LIMIT)
            recalls = normalize_recalls_dataframe(raw_recalls)
            calls = normalize_call_logs_dataframe(load_call_logs(rp))
            activity = load_activity_log(rp)
            declined = normalize_declined_dataframe(
                load_declined_service(rp, limit=DECLINED_SERVICE_LIMIT)
            )
            payload["recallpulse_recalls"] = recalls.to_dict(orient="records")
            payload["recallpulse_calls"] = calls.to_dict(orient="records")
            payload["recallpulse_activity"] = activity.to_dict(orient="records")
            payload["recallpulse_declined"] = declined.to_dict(orient="records")
            rm = compute_recall_metrics(recalls, calls, activity, declined) if not recalls.empty else {}
            dm = compute_declined_metrics(declined, calls, activity)
            payload["recallpulse_recall_metrics"] = rm
            payload["recallpulse_declined_metrics"] = dm
            print(f"RecallPulse recalls: {len(recalls):,}  declined: {len(declined):,}")
        except Exception as exc:
            errors.append(f"RecallPulse: {exc}")
            print(f"RecallPulse FAILED: {exc}")
    else:
        errors.append("RecallPulse not configured")

    if not payload:
        print("Nothing synced.")
        return 1

    save_snapshot(payload)
    print(f"Saved snapshot to {ROOT / 'data' / 'cloud_snapshot.json'}")
    if errors:
        print("Partial sync:", "; ".join(errors))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
