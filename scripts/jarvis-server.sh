#!/usr/bin/env bash
# JARVIS Streamlit server — used by LaunchAgent (auto-start) and browser launcher.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

CHAT_ROOT="${CHAT_ROOT:-$PROJECT_ROOT/../chat}"
PORT="${JARVIS_PORT:-8765}"
LOG_DIR="$CHAT_ROOT/logs"
LOG_FILE="$LOG_DIR/jarvis-server.log"
PID_FILE="$LOG_DIR/jarvis-server.pid"

mkdir -p "$LOG_DIR"
echo "$$" >"$PID_FILE"

BUILD_FILE="$PROJECT_ROOT/BUILD"
if [[ -f "$BUILD_FILE" ]]; then
  cp "$BUILD_FILE" "$LOG_DIR/jarvis-running-build.txt"
else
  date -u +%Y-%m-%dT%H:%M:%SZ >"$LOG_DIR/jarvis-running-build.txt"
fi

"$PROJECT_ROOT/setup.sh" >>"$LOG_FILE" 2>&1 || true

# When launched from .app, keep running in foreground for LaunchAgent KeepAlive.
exec "$PYTHON" -m streamlit run "$CHAT_ROOT/app.py" \
  --server.port "$PORT" \
  --server.address 127.0.0.1 \
  --server.headless true \
  --browser.gatherUsageStats false
