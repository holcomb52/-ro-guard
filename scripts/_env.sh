#!/usr/bin/env bash
# Shared env for JARVIS launchers — isolated venv.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/config.env"

export PROJECT_ROOT CHAT_ROOT PYTHON JARVIS_PORT
export PYTHONNOUSERSITE=1
unset PYTHONPATH
# Supabase must use direct HTTPS — stale VPN/Cursor proxy env causes "connection refused".
for _proxy_var in HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY all_proxy SOCKS_PROXY SOCKS5_PROXY socks_proxy socks5_proxy; do
  unset "$_proxy_var" 2>/dev/null || true
done
cd "$PROJECT_ROOT"

JARVIS_PY="$PROJECT_ROOT/bin/jarvis-python"
if [[ ! -x "$JARVIS_PY" ]]; then
  "$PROJECT_ROOT/setup.sh"
fi
PYTHON="$JARVIS_PY"
