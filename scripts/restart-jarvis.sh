#!/usr/bin/env bash
# Full JARVIS restart — required after code changes (browser refresh is not enough).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

PORT="${JARVIS_PORT:-8765}"
URL="http://127.0.0.1:${PORT}"

if command -v lsof >/dev/null 2>&1; then
  lsof -ti tcp:"$PORT" 2>/dev/null | xargs kill -9 2>/dev/null || true
fi
sleep 0.3
if [[ -f "$PROJECT_ROOT/logs/listen.pid" ]]; then
  old_voice="$(cat "$PROJECT_ROOT/logs/listen.pid" 2>/dev/null || true)"
  if [[ -n "$old_voice" ]]; then
    kill "$old_voice" 2>/dev/null || true
    sleep 0.2
    kill -9 "$old_voice" 2>/dev/null || true
  fi
  rm -f "$PROJECT_ROOT/logs/listen.pid"
fi
"$SCRIPT_DIR/jarvis-background.sh"

for _ in $(seq 1 24); do
  if curl -sf "$URL/_stcore/health" >/dev/null 2>&1; then
    echo "JARVIS restarted at $URL"
    exit 0
  fi
  sleep 0.25
done

echo "JARVIS did not become healthy. Check $CHAT_ROOT/logs/jarvis-server.log" >&2
exit 1
