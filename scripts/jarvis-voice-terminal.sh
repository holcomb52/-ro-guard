#!/usr/bin/env bash
# Start hands-free listener under Terminal (uses Terminal's microphone permission).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

PID_FILE="$PROJECT_ROOT/logs/listen.pid"
LOG_FILE="$PROJECT_ROOT/logs/listen.log"
WRAPPER="$PROJECT_ROOT/logs/voice-terminal-run.sh"
mkdir -p "$PROJECT_ROOT/logs"

notify() {
  /usr/bin/osascript -e "display notification \"$2\" with title \"$1\"" 2>/dev/null || true
}

if [[ -f "$PID_FILE" ]]; then
  old_pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$old_pid" ]] && kill -0 "$old_pid" 2>/dev/null; then
    if tail -30 "$LOG_FILE" 2>/dev/null | grep -q "mic=0.0000 (peak 0.0000)"; then
      kill "$old_pid" 2>/dev/null || true
      sleep 0.3
      kill -9 "$old_pid" 2>/dev/null || true
      rm -f "$PID_FILE"
    else
      exit 0
    fi
  fi
fi

if [[ ! -f "$PROJECT_ROOT/.env" ]]; then
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) voice: missing .env" >>"$LOG_FILE"
  exit 1
fi

cat >"$WRAPPER" <<EOF
#!/usr/bin/env bash
export JARVIS_SKIP_MIC_TEST=1
export JARVIS_MIC_HOST=Terminal
cd $(printf '%q' "$PROJECT_ROOT")
exec $(printf '%q' "$PYTHON") -m jarvis.listen >> $(printf '%q' "$LOG_FILE") 2>&1
EOF
chmod +x "$WRAPPER"

echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) voice: starting under Terminal via $WRAPPER" >>"$LOG_FILE"

TERMINAL_APP="/System/Applications/Utilities/Terminal.app"
if [[ ! -d "$TERMINAL_APP" ]]; then
  TERMINAL_APP="/Applications/Utilities/Terminal.app"
fi
/usr/bin/open -a "$TERMINAL_APP" "$WRAPPER"

notify "JARVIS Voice" "Listening via Terminal — say Hey Jarvis"
exit 0
