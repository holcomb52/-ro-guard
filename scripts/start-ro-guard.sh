#!/usr/bin/env bash
# Start RO Guard (RO Shield) Streamlit app in the background on port 8531.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

RO_GUARD_ROOT="${RO_GUARD_ROOT:-$PROJECT_ROOT/../ro_guard}"
PORT="${RO_GUARD_PORT:-8531}"
URL="http://127.0.0.1:${PORT}"
LOG_DIR="$RO_GUARD_ROOT/logs"
LOG_FILE="$LOG_DIR/ro-guard-server.log"
PID_FILE="$LOG_DIR/ro-guard-server.pid"

mkdir -p "$LOG_DIR"

if curl -sf "$URL/_stcore/health" >/dev/null 2>&1; then
  echo "RO Guard already running at $URL"
  exit 0
fi

if [[ ! -f "$RO_GUARD_ROOT/app.py" ]]; then
  echo "RO Guard not found at $RO_GUARD_ROOT" >&2
  exit 1
fi

cd "$RO_GUARD_ROOT"
nohup python3 -m streamlit run app.py \
  --server.port "$PORT" \
  --server.address 127.0.0.1 \
  --server.headless true \
  --browser.gatherUsageStats false \
  >>"$LOG_FILE" 2>&1 &
echo $! >"$PID_FILE"
echo "Starting RO Guard at $URL (log: $LOG_FILE)"
