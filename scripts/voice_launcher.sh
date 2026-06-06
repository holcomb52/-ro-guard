#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

PID_FILE="logs/listen.pid"

notify() {
  /usr/bin/osascript -e "display notification \"$2\" with title \"$1\"" 2>/dev/null || true
}

if [[ -f "$PID_FILE" ]]; then
  old_pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$old_pid" ]] && kill -0 "$old_pid" 2>/dev/null; then
    notify "JARVIS Voice" "Already listening — check Terminal or say Hey Jarvis"
    osascript -e 'tell application "Terminal" to activate' 2>/dev/null || true
    exit 0
  fi
fi

listen_cmd="cd $(printf '%q' "$PROJECT_ROOT") && ./listen.sh"

/usr/bin/osascript <<APPLESCRIPT
tell application "Terminal"
  activate
  do script "${listen_cmd}"
end tell
APPLESCRIPT

notify "JARVIS Voice" "Terminal opened — wait for listening, then say Hey Jarvis"
exit 0
