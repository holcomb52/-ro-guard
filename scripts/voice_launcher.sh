#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

PID_FILE="$PROJECT_ROOT/logs/listen.pid"
LOG_FILE="$PROJECT_ROOT/logs/listen.log"
mkdir -p "$PROJECT_ROOT/logs"

notify() {
  /usr/bin/osascript -e "display notification \"$2\" with title \"$1\"" 2>/dev/null || true
}

if [[ -f "$PID_FILE" ]]; then
  old_pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$old_pid" ]] && kill -0 "$old_pid" 2>/dev/null; then
    notify "JARVIS Voice" "Already listening for Hey Jarvis"
    exit 0
  fi
fi

if [[ ! -f "$PROJECT_ROOT/.env" ]]; then
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) voice: missing .env" >>"$LOG_FILE"
  notify "JARVIS Voice" "Missing .env — check JARVIS folder"
  exit 1
fi

export JARVIS_SKIP_MIC_TEST=1
export JARVIS_MIC_HOST="JARVIS Voice"
export JARVIS_WAKE_DEBUG="${JARVIS_WAKE_DEBUG:-}"
cd "$PROJECT_ROOT"

# Stay attached to JARVIS Voice.app — no nohup/background detach.
# macOS only grants the mic to the app that owns the listener process tree.
notify "JARVIS Voice" "Starting microphone — allow access if macOS asks"
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) voice: exec listen (app-attached)" >>"$LOG_FILE"
exec "$PYTHON" -m jarvis.listen >>"$LOG_FILE" 2>&1
