#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ ! -f "$ROOT/.env" ]]; then
  echo "Missing $ROOT/.env — copy .env.example and add Supabase credentials."
  exit 1
fi

"$ROOT/setup.sh"

echo ""
echo "Starting hands-free JARVIS (say: Hey Jarvis)…"
echo "Tip: omit --device to auto-use MacBook mic"
echo ""
exec "$ROOT/bin/jarvis-python" -m jarvis.listen "$@"
