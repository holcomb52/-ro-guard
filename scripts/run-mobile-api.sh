#!/usr/bin/env bash
# Ops Command mobile API — run locally for phone testing (use ngrok for TestFlight dev).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/_env.sh"

PORT="${MOBILE_API_PORT:-8780}"
if [[ -f "$ROOT/.env" ]]; then
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%%#*}"
    line="$(echo "$line" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
    [[ -z "$line" ]] && continue
    key="${line%%=*}"
    val="${line#*=}"
    if [[ "$key" == "MOBILE_API_KEY" ]]; then
      val="${val%\"}"
      val="${val#\"}"
      export MOBILE_API_KEY="$val"
    fi
  done <"$ROOT/.env"
fi
export MOBILE_API_KEY="${MOBILE_API_KEY:-}"

if [[ -z "$MOBILE_API_KEY" ]]; then
  echo "Warning: MOBILE_API_KEY not set — API is open on this machine."
fi

cd "$ROOT"
export MOBILE_API_PORT="$PORT"
exec "$PYTHON" -m mobile_api
