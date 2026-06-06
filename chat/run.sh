#!/usr/bin/env bash
set -euo pipefail

CHAT_ROOT="$(cd "$(dirname "$0")" && pwd)"
JARVIS_ROOT="$(cd "$CHAT_ROOT/../jarvis" && pwd)"
cd "$JARVIS_ROOT"

if [[ ! -f "$JARVIS_ROOT/.env" ]]; then
  echo "Missing $JARVIS_ROOT/.env — copy .env.example and add Supabase credentials."
  exit 1
fi

"$JARVIS_ROOT/setup.sh"
exec "$JARVIS_ROOT/bin/jarvis-python" -m streamlit run "$CHAT_ROOT/app.py" \
  --server.port "${JARVIS_PORT:-8765}" \
  --server.address 127.0.0.1 \
  --browser.gatherUsageStats false
