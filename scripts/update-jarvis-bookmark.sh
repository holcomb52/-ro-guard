#!/usr/bin/env bash
# Refresh Desktop + docs so bookmarks launch the full JARVIS (UI + voice).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
DESKTOP="$HOME/Desktop"
WEBLOC="$DESKTOP/JARVIS.webloc"
BROWSER_APP="$ROOT/apps/JARVIS Browser.app"
BOOKMARK_URL="jarvis://open"
DIRECT_URL="http://127.0.0.1:8765"

cat >"$WEBLOC" <<WEBLOC
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>URL</key>
  <string>${BOOKMARK_URL}</string>
</dict>
</plist>
WEBLOC

if [[ -d "$BROWSER_APP" ]]; then
  ln -sf "$BROWSER_APP" "$DESKTOP/JARVIS Browser.app" 2>/dev/null || true
fi

echo "Updated Desktop bookmark: $WEBLOC → $BOOKMARK_URL"
echo ""
echo "In Chrome, edit your JARVIS bookmark to one of these:"
echo "  Best:  $BOOKMARK_URL"
echo "  Also:  double-click JARVIS Browser.app on your Desktop"
echo ""
echo "Do NOT use only $DIRECT_URL — that skips voice startup."
echo ""
