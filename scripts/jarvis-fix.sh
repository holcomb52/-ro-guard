#!/usr/bin/env bash
# Full JARVIS fix — restart server + hands-free voice + open browser.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
BUILD="$(tr -d '[:space:]' <"$ROOT/BUILD" 2>/dev/null || echo unknown)"
PORT="${JARVIS_PORT:-8765}"
URL="http://127.0.0.1:${PORT}"
DESKTOP="$HOME/Desktop"

notify() {
  /usr/bin/osascript -e "display notification \"$2\" with title \"$1\"" 2>/dev/null || true
}

echo "JARVIS FIX — restarting server and voice listener…"

# Stop broken detached listeners (mic permission requires app-attached process).
if [[ -f "$ROOT/logs/listen.pid" ]]; then
  old_voice="$(cat "$ROOT/logs/listen.pid" 2>/dev/null || true)"
  if [[ -n "$old_voice" ]]; then
    kill "$old_voice" 2>/dev/null || true
    sleep 0.3
    kill -9 "$old_voice" 2>/dev/null || true
  fi
  rm -f "$ROOT/logs/listen.pid"
fi

"$SCRIPT_DIR/restart-jarvis.sh"

# Start voice under Terminal (Terminal already has Microphone permission on this Mac).
"$SCRIPT_DIR/jarvis-voice-terminal.sh" || true

if [[ -d "$ROOT/apps/JARVIS Voice.app" ]]; then
  ln -sf "$ROOT/apps/JARVIS Voice.app" "$DESKTOP/JARVIS Voice.app" 2>/dev/null || true
fi
if [[ -d "$ROOT/apps/JARVIS Browser.app" ]]; then
  ln -sf "$ROOT/apps/JARVIS Browser.app" "$DESKTOP/JARVIS Browser.app" 2>/dev/null || true
fi

"$SCRIPT_DIR/update-jarvis-bookmark.sh" || true
open "$URL" 2>/dev/null || true
notify "JARVIS" "Restarted · build $BUILD · say Hey Jarvis"
echo ""
echo "JARVIS is running at $URL"
echo "Build: $BUILD"
echo "Say: Hey Jarvis — then your question (no clicks)."
echo "Voice log: $ROOT/logs/listen.log"
echo ""
