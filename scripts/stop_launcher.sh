#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

notify() {
  /usr/bin/osascript -e "display notification \"$2\" with title \"$1\"" 2>/dev/null || true
}

stop_pid_file() {
  local label="$1"
  local pid_file="$2"
  if [[ ! -f "$pid_file" ]]; then
    return 0
  fi
  local pid
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  rm -f "$pid_file"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    sleep 0.5
    kill -9 "$pid" 2>/dev/null || true
    echo "Stopped $label (pid $pid)"
    return 0
  fi
  return 1
}

stopped=0
stop_pid_file "JARVIS Voice" "logs/listen.pid" && stopped=1
stop_pid_file "JARVIS Browser" "$CHAT_ROOT/logs/browser.pid" && stopped=1
stop_pid_file "JARVIS Browser" "logs/browser.pid" && stopped=1
stop_pid_file "JARVIS Server" "$CHAT_ROOT/logs/jarvis-server.pid" && stopped=1

if command -v lsof >/dev/null 2>&1; then
  port_pids="$(lsof -ti tcp:8765 2>/dev/null || true)"
  if [[ -n "$port_pids" ]]; then
    echo "$port_pids" | xargs kill -9 2>/dev/null || true
    echo "Stopped process on port 8765"
    stopped=1
  fi
fi

if launchctl print "gui/$(id -u)/com.roguard.jarvis.server" >/dev/null 2>&1; then
  launchctl bootout "gui/$(id -u)/com.roguard.jarvis.server" 2>/dev/null && stopped=1 || true
fi

if [[ "$stopped" -eq 1 ]]; then
  notify "JARVIS" "JARVIS stopped"
else
  notify "JARVIS" "Nothing was running"
fi
exit 0
