#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
if [[ -f "$ROOT/chat/start.sh" ]]; then
  CHAT_START="$ROOT/chat/start.sh"
else
  CHAT_START="$(cd "$ROOT/../chat" && pwd)/start.sh"
fi
exec bash "$CHAT_START"
