#!/usr/bin/env bash
# Shared helpers — is JARVIS current, is the server up?
set -euo pipefail

_jarvis_status_init() {
  if [[ -n "${_JARVIS_STATUS_INIT:-}" ]]; then
    return 0
  fi
  _JARVIS_STATUS_INIT=1
  _JS_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  # shellcheck source=/dev/null
  source "$_JS_SCRIPT_DIR/_env.sh"
  _JS_PORT="${JARVIS_PORT:-8765}"
  _JS_URL="http://127.0.0.1:${_JS_PORT}"
  _JS_CHAT_ROOT="${CHAT_ROOT:-$PROJECT_ROOT/../chat}"
  _JS_BUILD_FILE="$PROJECT_ROOT/BUILD"
  _JS_RUNNING_BUILD_FILE="$_JS_CHAT_ROOT/logs/jarvis-running-build.txt"
  _JS_EXPECTED_BUILD=""
  if [[ -f "$_JS_BUILD_FILE" ]]; then
    _JS_EXPECTED_BUILD="$(tr -d '[:space:]' <"$_JS_BUILD_FILE")"
  fi
}

jarvis_server_healthy() {
  _jarvis_status_init
  curl -sf "$_JS_URL/_stcore/health" >/dev/null 2>&1
}

jarvis_build_matches() {
  _jarvis_status_init
  if [[ -z "$_JS_EXPECTED_BUILD" ]]; then
    return 0
  fi
  [[ -f "$_JS_RUNNING_BUILD_FILE" ]] || return 1
  grep -qF "$_JS_EXPECTED_BUILD" "$_JS_RUNNING_BUILD_FILE"
}

jarvis_expected_build() {
  _jarvis_status_init
  printf '%s' "$_JS_EXPECTED_BUILD"
}

jarvis_running_build() {
  _jarvis_status_init
  if [[ -f "$_JS_RUNNING_BUILD_FILE" ]]; then
    tr -d '[:space:]' <"$_JS_RUNNING_BUILD_FILE"
  fi
}

jarvis_url() {
  _jarvis_status_init
  printf '%s' "$_JS_URL"
}
