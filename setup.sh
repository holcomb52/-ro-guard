#!/usr/bin/env bash
# JARVIS Python environment — standalone project, separate from RO Guard.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
VENV="$ROOT/.venv"
REQ="$ROOT/requirements.txt"

run_py() {
  if [[ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" == "1" ]]; then
    arch -arm64 "$@"
  else
    "$@"
  fi
}

SYSTEM_PYTHON="/usr/bin/python3"
if [[ ! -x "$SYSTEM_PYTHON" ]]; then
  SYSTEM_PYTHON="$(command -v python3)"
fi

if [[ -d "$VENV" ]] && [[ "${JARVIS_REBUILD_VENV:-}" != "1" ]]; then
  echo "Installing/updating JARVIS dependencies…"
  run_py "$VENV/bin/python" -m pip install --upgrade pip -q
  run_py "$VENV/bin/python" -m pip install -r "$REQ" -q
  echo ""
  echo "JARVIS environment ready:"
  echo "  $ROOT/bin/jarvis-python"
  exit 0
fi

if [[ -d "$VENV" ]]; then
  echo "Recreating JARVIS virtual environment…"
  rm -rf "$VENV"
fi

echo "Creating JARVIS virtual environment…"
run_py "$SYSTEM_PYTHON" -m venv "$VENV"

echo "Installing JARVIS dependencies…"
run_py "$VENV/bin/python" -m pip install --upgrade pip -q
run_py "$VENV/bin/python" -m pip install -r "$REQ" -q

echo ""
echo "JARVIS environment ready:"
echo "  $ROOT/bin/jarvis-python"
echo ""
echo "Next: ./build_apps.sh  (or double-click apps in apps/)"
