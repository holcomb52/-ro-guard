#!/usr/bin/env bash
# Open macOS Microphone privacy settings for JARVIS Voice.
set -euo pipefail

osascript -e 'display notification "Turn ON Terminal (and JARVIS Voice if listed), then run JARVIS FIX" with title "JARVIS Microphone"' 2>/dev/null || true

if open "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone" 2>/dev/null; then
  echo "Opened System Settings → Privacy & Security → Microphone"
else
  open "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension" 2>/dev/null || \
    open "/System/Applications/System Settings.app" 2>/dev/null || true
  echo "Open System Settings → Privacy & Security → Microphone manually."
fi

echo ""
echo "Turn ON:  Terminal  (required — JARVIS listens through Terminal)"
echo "Optional: JARVIS Voice (if it appears in the list)"
echo "Then double-click:  JARVIS FIX  on your Desktop"
echo ""
