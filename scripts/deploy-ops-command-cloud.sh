#!/usr/bin/env bash
# Deploy Ops Command API to Railway (phone works when Mac is off).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
JARVIS="$REPO_ROOT/jarvis"
DESKTOP="$HOME/Desktop/Ops-Command-Cloud-URL.txt"
SERVICE_NAME="ops-command-api"
RAILWAY_PROJECT_ID="6f06a5bb-7bbd-4ba9-8758-cfa76d3f1e93"
RAILWAY_JS="$HOME/.local/node/lib/node_modules/@railway/cli/bin/railway.js"

install_railway_cli() {
  echo "Installing Railway CLI…"
  npm install -g @railway/cli
  if [[ -f "$RAILWAY_JS" ]]; then
    chmod +x "$RAILWAY_JS"
  fi
}

if ! command -v railway >/dev/null 2>&1; then
  install_railway_cli
fi

if [[ -f "$RAILWAY_JS" && ! -x "$RAILWAY_JS" ]]; then
  echo "Fixing Railway CLI permissions…"
  chmod +x "$RAILWAY_JS"
fi

railway() {
  if [[ -x "$RAILWAY_JS" ]]; then
    "$RAILWAY_JS" "$@"
  else
    command railway "$@"
  fi
}

if [[ ! -f "$JARVIS/.env" ]]; then
  echo "Missing $JARVIS/.env — copy .env.example and add Supabase keys first."
  exit 1
fi

echo "Log in to Railway (browser) if prompted…"
railway login

cd "$REPO_ROOT"

if [[ ! -f .railway/config.json ]]; then
  echo "Linking Railway project ops-command-api (no prompts)…"
  railway link -p "$RAILWAY_PROJECT_ID" -s "$SERVICE_NAME" --json
fi

# Empty project from railway init has no service — create one.
services="$(railway service list 2>/dev/null || true)"
if ! echo "$services" | grep -qi "$SERVICE_NAME"; then
  echo "Creating cloud service ${SERVICE_NAME}..."
  railway add --service "$SERVICE_NAME" --json
fi

railway service link "$SERVICE_NAME" 2>/dev/null || true

echo "Uploading environment variables…"
railway variable set JARVIS_CLOUD_API=1 --service "$SERVICE_NAME" --skip-deploys
railway variable set JARVIS_SKIP_DOWNLOADS_POPPS=1 --service "$SERVICE_NAME" --skip-deploys || true

while IFS= read -r line || [[ -n "$line" ]]; do
  line="${line%%#*}"
  line="$(echo "$line" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
  [[ -z "$line" ]] && continue
  key="${line%%=*}"
  val="${line#*=}"
  val="${val%\"}"
  val="${val#\"}"
  case "$key" in
    SUPABASE_URL|SUPABASE_KEY|FIXED_OPS_SUPABASE_URL|FIXED_OPS_SUPABASE_KEY|FIXED_OPS_SUPABASE_SERVICE_KEY|RECALLPULSE_SUPABASE_URL|RECALLPULSE_SUPABASE_SERVICE_KEY|RECALLPULSE_SUPABASE_KEY|MOBILE_API_KEY|MOBILE_PAYROLL_VIEWER_KEY|TOOL_ROOM_SUPABASE_URL|TOOL_ROOM_SUPABASE_KEY|TOOL_ROOM_SUPABASE_SERVICE_KEY|SPECIALTY_TOOLS_SUPABASE_URL|SPECIALTY_TOOLS_SUPABASE_KEY)
      railway variable set "${key}=${val}" --service "$SERVICE_NAME" --skip-deploys || true
      ;;
  esac
done <"$JARVIS/.env"

echo "Deploying code (Docker build ~3–5 min) — do not close this window…"
railway up --service "$SERVICE_NAME" -y --detach

echo "Generating public URL…"
DOMAIN="$(railway domain --service "$SERVICE_NAME" 2>/dev/null | grep -Eo '[a-z0-9.-]+\.up\.railway\.app' | head -1)"
if [[ -z "$DOMAIN" ]]; then
  railway domain --service "$SERVICE_NAME"
  DOMAIN="$(railway domain --service "$SERVICE_NAME" 2>/dev/null | grep -Eo '[a-z0-9.-]+\.up\.railway\.app' | head -1)"
fi

if [[ -z "$DOMAIN" ]]; then
  echo ""
  echo "Deploy started but no public URL yet."
  echo "Open https://railway.com → ops-command-api → your service → Settings → Networking → Generate Domain"
  exit 1
fi

API_URL="https://${DOMAIN}/"
KEY="$(grep '^MOBILE_API_KEY=' "$JARVIS/.env" | cut -d= -f2-)"

cat >"$DESKTOP" <<EOF
Ops Command CLOUD API

URL for your phone app:
  ${API_URL}

API key:
  ${KEY}

In Ops Command mobile app → API connection:
  API URL: ${API_URL}
  API key: (paste key above)

Health check: ${API_URL}health
EOF

echo ""
echo "Waiting for ${API_URL}health to respond (up to 6 min)…"
ok=0
for i in $(seq 1 36); do
  if curl -sf "${API_URL}health" >/dev/null 2>&1; then
    ok=1
    break
  fi
  printf "  building… (%d/36)\n" "$i"
  sleep 10
done

if [[ "$ok" -eq 1 ]]; then
  echo ""
  curl -sS "${API_URL}health"
  echo ""
  echo "SUCCESS — cloud API is LIVE."
  echo "Details saved to: $DESKTOP"
  echo "On your iPhone: Ops Command → API connection → paste URL and key → Save & reload"
else
  echo ""
  echo "Deploy uploaded but /health not ready yet."
  echo "Double-click Ops Command Fix Cloud API on your Desktop, or wait 5 min and refresh:"
  echo "  ${API_URL}health"
fi
