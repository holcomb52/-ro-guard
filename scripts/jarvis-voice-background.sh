#!/usr/bin/env bash
# Start hands-free "Hey Jarvis" listener.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

START_LOCK="$PROJECT_ROOT/logs/.voice-starting"
mkdir -p "$PROJECT_ROOT/logs"

if ! mkdir "$START_LOCK" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$START_LOCK" 2>/dev/null || true' EXIT

# Terminal is on in System Settings → Microphone for this user — use it.
exec "$SCRIPT_DIR/jarvis-voice-terminal.sh"
