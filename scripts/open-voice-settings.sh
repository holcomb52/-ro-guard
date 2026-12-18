#!/usr/bin/env bash
# Open System Settings → Accessibility → Spoken Content (download Premium voices).
set -euo pipefail

/usr/bin/osascript -e 'display notification "Spoken Content → System Voice → Manage Voices" with title "JARVIS"' 2>/dev/null || true

# macOS 13+ deep link (may open directly to Spoken Content).
/usr/bin/open "x-apple.systempreferences:com.apple.Accessibility-Settings.extension?SpokenContent" 2>/dev/null \
  || /usr/bin/open "x-apple.systempreferences:com.apple.preference.universalaccess?SpokenContent" 2>/dev/null \
  || /usr/bin/open "/System/Applications/System Settings.app"

echo ""
echo "In System Settings go to:"
echo "  Accessibility  →  Spoken Content  →  System Voice  →  Manage Voices…"
echo ""
echo "Download a Premium or Enhanced English voice, then tell JARVIS the name"
echo "or set JARVIS_TTS_VOICE= in jarvis/.env and run JARVIS FIX."
echo ""
