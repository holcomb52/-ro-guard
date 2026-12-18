#!/usr/bin/env bash
# Start JARVIS chat in the background — keeps running after you close Terminal.
set -euo pipefail

CHAT_ROOT="$(cd "$(dirname "$0")" && pwd)"
if [[ -f "$CHAT_ROOT/../.env" ]] && [[ -d "$CHAT_ROOT/../jarvis" ]]; then
  JARVIS_ROOT="$(cd "$CHAT_ROOT/.." && pwd)"
else
  JARVIS_ROOT="$(cd "$CHAT_ROOT/../jarvis" && pwd)"
fi
PID_FILE="$CHAT_ROOT/logs/browser.pid"
LOG_FILE="$CHAT_ROOT/logs/browser.log"
PORT="${JARVIS_PORT:-8765}"
URL="http://127.0.0.1:${PORT}"

mkdir -p "$CHAT_ROOT/logs"

if [[ -f "$PID_FILE" ]]; then
  old_pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$old_pid" ]] && kill -0 "$old_pid" 2>/dev/null; then
    if curl -sf "$URL/_stcore/health" >/dev/null 2>&1; then
      echo "JARVIS chat already running at $URL (pid $old_pid)"
      open "$URL" 2>/dev/null || true
      exit 0
    fi
  fi
fi

if curl -sf "$URL/_stcore/health" >/dev/null 2>&1; then
  echo "JARVIS chat already running at $URL"
  open "$URL" 2>/dev/null || true
  exit 0
fi

if [[ ! -f "$JARVIS_ROOT/.env" ]]; then
  echo "Missing $JARVIS_ROOT/.env — copy .env.example and add Supabase credentials."
  exit 1
fi

"$JARVIS_ROOT/setup.sh"

cd "$JARVIS_ROOT"
nohup "$JARVIS_ROOT/bin/jarvis-python" -m streamlit run "$CHAT_ROOT/app.py" \
  --server.port "$PORT" \
  --server.address 127.0.0.1 \
  --browser.gatherUsageStats false \
  >>"$LOG_FILE" 2>&1 &
echo $! >"$PID_FILE"

for _ in $(seq 1 30); do
  if curl -sf "$URL/_stcore/health" >/dev/null 2>&1; then
    echo "JARVIS chat running at $URL (pid $(cat "$PID_FILE"))"
    open "$URL" 2>/dev/null || true
    exit 0
  fi
  sleep 0.5
done

echo "JARVIS chat failed to start. Check: $LOG_FILE"
tail -20 "$LOG_FILE" 2>/dev/null || true
exit 1
