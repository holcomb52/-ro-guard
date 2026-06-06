#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

CHAT_ROOT="${CHAT_ROOT:-$PROJECT_ROOT/../chat}"
mkdir -p "$CHAT_ROOT/logs"

PID_FILE="$CHAT_ROOT/logs/browser.pid"
LOG_FILE="$CHAT_ROOT/logs/browser.log"
LEGACY_PID_FILE="$PROJECT_ROOT/logs/browser.pid"
PORT="${JARVIS_PORT:-8765}"
URL="http://127.0.0.1:${PORT}"

stop_pid() {
  local pid_file="$1"
  [[ -f "$pid_file" ]] || return 0
  local pid
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  rm -f "$pid_file"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    sleep 0.5
    kill -9 "$pid" 2>/dev/null || true
  fi
}

notify() {
  /usr/bin/osascript -e "display notification \"$2\" with title \"$1\"" 2>/dev/null || true
}

# Already healthy (LaunchAgent or prior session).
if curl -sf "$URL/_stcore/health" >/dev/null 2>&1; then
  open "$URL"
  notify "JARVIS Browser" "Opened in your web browser"
  exit 0
fi

# Ask LaunchAgent to start (if install-autostart.sh was run).
if launchctl print "gui/$(id -u)/com.roguard.jarvis.server" >/dev/null 2>&1; then
  launchctl kickstart -k "gui/$(id -u)/com.roguard.jarvis.server" 2>/dev/null || true
  for _ in $(seq 1 40); do
    if curl -sf "$URL/_stcore/health" >/dev/null 2>&1; then
      open "$URL"
      notify "JARVIS Browser" "Opened in your web browser"
      exit 0
    fi
    sleep 0.5
  done
fi

# Fallback: start server directly (no LaunchAgent yet).
stop_pid "$LEGACY_PID_FILE"
stop_pid "$PID_FILE"
if command -v lsof >/dev/null 2>&1; then
  port_pids="$(lsof -ti tcp:"$PORT" 2>/dev/null || true)"
  if [[ -n "$port_pids" ]]; then
    echo "$port_pids" | xargs kill -9 2>/dev/null || true
    sleep 0.5
  fi
fi

nohup "$PROJECT_ROOT/scripts/jarvis-server.sh" >>"$LOG_FILE" 2>&1 &
echo $! >"$PID_FILE"

for _ in $(seq 1 40); do
  if curl -sf "$URL/_stcore/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

open "$URL" 2>/dev/null || true
notify "JARVIS Browser" "Running at ${URL}"
exit 0
