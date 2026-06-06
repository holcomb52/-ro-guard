#!/usr/bin/env bash
# One-time setup: JARVIS starts at login and restarts if it crashes.
# After this, your browser bookmark to http://127.0.0.1:8765 just works.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CHAT_ROOT="$(cd "$ROOT/../chat" && pwd)"
PLIST_LABEL="com.roguard.jarvis.server"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_LABEL}.plist"
SERVER_SCRIPT="$ROOT/scripts/jarvis-background.sh"
BROWSER_APP="$ROOT/apps/JARVIS Browser.app"
BACKGROUND_APP="$ROOT/apps/JARVIS Background.app"

chmod +x "$ROOT/bin/jarvis-python" "$ROOT/scripts/"*.sh
"$ROOT/build_apps.sh" >/dev/null

mkdir -p "$CHAT_ROOT/logs" "$HOME/Library/LaunchAgents"

cat >"$PLIST_PATH" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${PLIST_LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>${SERVER_SCRIPT}</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${ROOT}</string>
  <key>RunAtLoad</key>
  <true/>
  <key>StartInterval</key>
  <integer>300</integer>
  <key>StandardOutPath</key>
  <string>${CHAT_ROOT}/logs/jarvis-autostart.log</string>
  <key>StandardErrorPath</key>
  <string>${CHAT_ROOT}/logs/jarvis-autostart.log</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key>
    <string>${HOME}</string>
  </dict>
</dict>
</plist>
PLIST

UID_NUM="$(id -u)"
DOMAIN="gui/${UID_NUM}"
launchctl bootout "${DOMAIN}/${PLIST_LABEL}" 2>/dev/null || true
launchctl unload "$PLIST_PATH" 2>/dev/null || true
launchctl load -w "$PLIST_PATH" 2>/dev/null || launchctl bootstrap "$DOMAIN" "$PLIST_PATH" 2>/dev/null || true
"$ROOT/scripts/jarvis-background.sh" || true

# Wait for Streamlit health.
URL="http://127.0.0.1:8765"
for _ in $(seq 1 40); do
  if curl -sf "$URL/_stcore/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

# Desktop shortcuts. Use jarvis://open as the browser bookmark — starts the server if needed.
DESKTOP="$HOME/Desktop"
WEBLOC="$DESKTOP/JARVIS.webloc"
JARVIS_URL="jarvis://open"
cat >"$WEBLOC" <<WEBLOC
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>URL</key>
  <string>${JARVIS_URL}</string>
</dict>
</plist>
WEBLOC

if [[ -d "$BROWSER_APP" ]]; then
  ln -sf "$BROWSER_APP" "$DESKTOP/JARVIS Browser.app" 2>/dev/null || true
fi

# Login Item fallback (starts server silently at sign-in).
if [[ -d "$BACKGROUND_APP" ]]; then
  osascript <<APPLESCRIPT >/dev/null 2>&1 || true
tell application "System Events"
  set bgApp to POSIX file "${BACKGROUND_APP}"
  set loginItems to login items
  repeat with li in loginItems
    if path of li is equal to bgApp then
      return
    end if
  end repeat
  make login item at end with properties {path:bgApp, hidden:true}
end tell
APPLESCRIPT
fi

# Start server now so the bookmark works immediately.
"$ROOT/scripts/jarvis-background.sh" || true

echo ""
echo "JARVIS is running."
echo "  Bookmark (use this): ${JARVIS_URL}"
echo "  Direct URL:          ${URL}"
echo "  Desktop shortcut:    ${WEBLOC}"
echo "  Server log:          ${CHAT_ROOT}/logs/jarvis-server.log"
echo ""
echo "Update your browser bookmark to: ${JARVIS_URL}"
echo "That link starts JARVIS automatically if the server is not running."
echo ""
echo "Also add Login Item (one-time): System Settings → General → Login Items"
echo "  → Open at Login → + → choose JARVIS Background.app in:"
echo "  ${BACKGROUND_APP}"
open "$URL" 2>/dev/null || true
