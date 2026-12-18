#!/usr/bin/env bash
# Quick voice / microphone diagnosis for JARVIS hands-free.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

PID_FILE="$PROJECT_ROOT/logs/listen.pid"
LOG_FILE="$PROJECT_ROOT/logs/listen.log"

echo "=== JARVIS Voice diagnosis ==="
echo "Build: $(tr -d '[:space:]' <"$PROJECT_ROOT/BUILD" 2>/dev/null || echo unknown)"
echo ""

if [[ -f "$PID_FILE" ]]; then
  pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    echo "Listener: RUNNING (pid $pid)"
  else
    echo "Listener: STOPPED (stale pid file)"
  fi
else
  echo "Listener: STOPPED (no pid file)"
fi

echo ""
echo "Microphone probe (speak now — 1 second per device):"
cd "$PROJECT_ROOT"
"$PYTHON" -m jarvis.scan_mics || true

echo ""
echo "Recent listener log:"
if [[ -f "$LOG_FILE" ]]; then
  tail -20 "$LOG_FILE"
else
  echo "(no listen.log yet)"
fi

echo ""
echo "If mic levels stay near 0.000:"
echo "  System Settings → Privacy & Security → Microphone → ON for JARVIS Voice"
echo "  System Settings → Sound → Input → MacBook Air Microphone, bars move when you talk"
echo "Then double-click JARVIS FIX on your Desktop."
echo ""
