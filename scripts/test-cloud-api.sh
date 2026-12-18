#!/usr/bin/env bash
# Test cloud API from your Mac (run after deploy).
set -euo pipefail

CARD="$HOME/Desktop/Ops-Command-Cloud-URL.txt"
JARVIS="$(cd "$(dirname "$0")/.." && pwd)"

if [[ -f "$CARD" ]]; then
  URL="$(grep -E '^  https?://' "$CARD" | head -1 | sed 's/^[[:space:]]*//;s/\/$//')"
  KEY="$(awk '/^API key:/{getline; print}' "$CARD" | sed 's/^[[:space:]]*//')"
else
  echo "No $CARD — enter URL manually."
  read -r -p "Cloud API URL (https://….railway.app): " URL
  URL="${URL%/}"
  URL="${URL%/health}"
  URL="${URL%/v1/snapshot}"
  KEY="$(grep '^MOBILE_API_KEY=' "$JARVIS/.env" | cut -d= -f2-)"
fi

echo "Base URL: $URL"
echo ""
echo "1) Health:"
curl -sS "$URL/health" && echo ""
echo ""
echo "2) Snapshot (with API key):"
curl -sS -w "\nHTTP %{http_code}\n" "$URL/v1/snapshot" -H "X-API-Key: $KEY" | head -c 400
echo ""
echo ""
if curl -sf "$URL/health" >/dev/null; then
  echo "Health OK. On phone use EXACTLY:"
  echo "  API URL: $URL"
  echo "  API key: (from Ops-Command-Cloud-URL.txt)"
else
  echo "Health failed — redeploy or check Railway dashboard."
fi
