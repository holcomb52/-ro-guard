#!/usr/bin/env bash
# Start JARVIS server in the background (for Login Items — no Terminal, no browser).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

CHAT_ROOT="${CHAT_ROOT:-$PROJECT_ROOT/../chat}"
PORT="${JARVIS_PORT:-8765}"
URL="http://127.0.0.1:${PORT}"
LOG_FILE="$CHAT_ROOT/logs/jarvis-server.log"
PID_FILE="$CHAT_ROOT/logs/jarvis-server.pid"
RUNNING_BUILD_FILE="$CHAT_ROOT/logs/jarvis-running-build.txt"
BUILD_FILE="$PROJECT_ROOT/BUILD"

mkdir -p "$CHAT_ROOT/logs"

EXPECTED_BUILD=""
if [[ -f "$BUILD_FILE" ]]; then
  EXPECTED_BUILD="$(tr -d '[:space:]' <"$BUILD_FILE")"
fi

_server_healthy() {
  curl -sf "$URL/_stcore/health" >/dev/null 2>&1
}

_build_matches() {
  if [[ -z "$EXPECTED_BUILD" ]]; then
    return 0
  fi
  [[ -f "$RUNNING_BUILD_FILE" ]] || return 1
  grep -qF "$EXPECTED_BUILD" "$RUNNING_BUILD_FILE"
}

if _server_healthy && _build_matches; then
  # Server is up — still ensure hands-free mic listener is running.
  "$SCRIPT_DIR/jarvis-voice-background.sh" || true
  exit 0
fi

if _server_healthy && ! _build_matches; then
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) stale JARVIS build on :$PORT (want $EXPECTED_BUILD) — restarting" >>"$LOG_FILE"
  if command -v lsof >/dev/null 2>&1; then
    lsof -ti tcp:"$PORT" 2>/dev/null | xargs kill -9 2>/dev/null || true
  fi
  sleep 1
fi

if [[ -f "$PID_FILE" ]]; then
  old_pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$old_pid" ]] && kill -0 "$old_pid" 2>/dev/null && _build_matches; then
    "$SCRIPT_DIR/jarvis-voice-background.sh" || true
    exit 0
  fi
fi

nohup "$SCRIPT_DIR/jarvis-server.sh" >>"$LOG_FILE" 2>&1 &
echo $! >"$PID_FILE"

# Hands-free wake word — starts with the server so you only say "Hey Jarvis".
"$SCRIPT_DIR/jarvis-voice-background.sh" || true
exit 0
