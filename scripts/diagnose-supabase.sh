#!/usr/bin/env bash
# Quick Supabase connectivity check for JARVIS (writes to Desktop).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

OUT="$HOME/Desktop/JARVIS-supabase-diagnosis.txt"
{
  echo "JARVIS Supabase diagnosis — $(date)"
  echo "=================================="
  echo ""
  env | grep -i proxy || echo "(no proxy env vars)"
  echo ""
  "$PYTHON" <<'PY'
from jarvis.config import SUPABASE_URL, RECALLPULSE_SUPABASE_URL
from jarvis.supabase_client import load_review_dataframe, load_recall_pulse_full_bundle

print("RO URL:", SUPABASE_URL)
print("RP URL:", RECALLPULSE_SUPABASE_URL)
print()

df, err = load_review_dataframe()
print("RO Guard reviews:", len(df))
print("RO error:", err or "(none)")
print()

r, c, a, d, rm, dm, e = load_recall_pulse_full_bundle()
print("RecallPulse recalls:", len(r), "declined:", len(d))
print("RP error:", e or "(none)")
if rm:
    print("RP recall_count:", rm.get("recall_count"), "open:", rm.get("open_recalls"))
if dm:
    print("Declined lines:", dm.get("line_count"), "customers:", dm.get("customer_count"))
PY
} >"$OUT" 2>&1

echo "Wrote $OUT"
cat "$OUT"
