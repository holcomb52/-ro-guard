#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
APPS="$ROOT/apps"

mkdir -p "$APPS" "$ROOT/logs"

echo "Setting up isolated JARVIS Python environment…"
"$ROOT/setup.sh"

PYTHON="$ROOT/bin/jarvis-python"

cat >"$ROOT/scripts/config.env" <<EOF
PROJECT_ROOT=$ROOT
CHAT_ROOT=$ROOT/../chat
PYTHON=$PYTHON
JARVIS_PORT=8765
EOF

chmod +x "$ROOT/bin/jarvis-python"
chmod +x "$ROOT/scripts/"*.sh

build_app() {
  local name="$1"
  local launcher="$2"
  local bundle_id="$3"
  local extra_plist="${4:-}"
  local hide_dock="${5:-true}"
  local app_dir="$APPS/${name}.app"

  rm -rf "$app_dir"
  mkdir -p "$app_dir/Contents/MacOS" "$app_dir/Contents/Resources"

  cp "$ROOT/scripts/config.env" "$app_dir/Contents/Resources/config.env"

  cat >"$app_dir/Contents/MacOS/launcher" <<LAUNCHER
#!/usr/bin/env bash
set -euo pipefail
RESOURCES="\$(cd "\$(dirname "\$0")/../Resources" && pwd)"
# shellcheck source=/dev/null
source "\$RESOURCES/config.env"
exec "$ROOT/scripts/${launcher}"
LAUNCHER
  chmod +x "$app_dir/Contents/MacOS/launcher"

  local lsui=""
  if [[ "$hide_dock" == "true" ]]; then
    lsui='  <key>LSUIElement</key>
  <true/>'
  fi

  cat >"$app_dir/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key>
  <string>launcher</string>
  <key>CFBundleIdentifier</key>
  <string>${bundle_id}</string>
  <key>CFBundleName</key>
  <string>${name}</string>
  <key>CFBundleDisplayName</key>
  <string>${name}</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0</string>
  <key>LSMinimumSystemVersion</key>
  <string>11.0</string>
${lsui}
${extra_plist}
</dict>
</plist>
PLIST

  echo "Built $app_dir"
}

MIC_PLIST='  <key>NSMicrophoneUsageDescription</key>
  <string>JARVIS listens for Hey Jarvis on this Mac only — hands-free, no cloud.</string>'

JARVIS_URL_PLIST='  <key>CFBundleURLTypes</key>
  <array>
    <dict>
      <key>CFBundleURLName</key>
      <string>com.roguard.jarvis.open</string>
      <key>CFBundleURLSchemes</key>
      <array>
        <string>jarvis</string>
      </array>
    </dict>
  </array>'

build_app "JARVIS Voice" "voice_launcher.sh" "com.roguard.jarvis.voice" "$MIC_PLIST" "false"
build_app "JARVIS Browser" "browser_launcher.sh" "com.roguard.jarvis.browser" "$JARVIS_URL_PLIST" "true"
build_app "JARVIS Background" "jarvis-background.sh" "com.roguard.jarvis.background" "$MIC_PLIST" "true"
build_app "Stop JARVIS" "stop_launcher.sh" "com.roguard.jarvis.stop" "" "true"

echo ""
echo "Done. Double-click apps in:"
echo "  $APPS"
echo ""
echo "JARVIS Voice.app starts hands-free listening in the background."
echo "Say Hey Jarvis — no clicks. Allow Microphone on first run if macOS asks."
