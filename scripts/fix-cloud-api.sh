#!/usr/bin/env bash
# Redeploy cloud API and wait until /health works.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
JARVIS="$REPO_ROOT/jarvis"
DESKTOP="$HOME/Desktop/Ops-Command-Cloud-URL.txt"
SERVICE_NAME="ops-command-api"
RAILWAY_PROJECT_ID="6f06a5bb-7bbd-4ba9-8758-cfa76d3f1e93"
RAILWAY_JS="$HOME/.local/node/lib/node_modules/@railway/cli/bin/railway.js"

railway() {
  if [[ -x "$RAILWAY_JS" ]]; then
    "$RAILWAY_JS" "$@"
  else
    command railway "$@"
  fi
}

retry_railway() {
  local attempt=1
  local max=4
  while [[ "$attempt" -le "$max" ]]; do
    if railway "$@"; then
      return 0
    fi
    echo "  Railway call failed (attempt ${attempt}/${max}) — retrying in 8s…"
    sleep 8
    attempt=$((attempt + 1))
  done
  return 1
}

if [[ -f "$RAILWAY_JS" && ! -x "$RAILWAY_JS" ]]; then
  chmod +x "$RAILWAY_JS"
fi

if [[ ! -f "$JARVIS/.env" ]]; then
  echo "Missing $JARVIS/.env"
  exit 1
fi

if ! railway whoami >/dev/null 2>&1; then
  echo "Log in to Railway in the browser…"
  railway login
fi

cd "$REPO_ROOT"

if [[ ! -f .railway/config.json ]]; then
  echo "Linking to Railway project ops-command-api…"
  retry_railway link -p "$RAILWAY_PROJECT_ID" -s "$SERVICE_NAME" --json
else
  railway service link "$SERVICE_NAME" 2>/dev/null || true
fi

services="$(railway service list 2>/dev/null || true)"
if ! echo "$services" | grep -qi "$SERVICE_NAME"; then
  echo "Creating service ${SERVICE_NAME}..."
  if ! railway add --service "$SERVICE_NAME" --json 2>/dev/null; then
    echo "Service may already exist — linking ${SERVICE_NAME} and continuing…"
    railway service link "$SERVICE_NAME" 2>/dev/null || true
  fi
fi

railway service link "$SERVICE_NAME" 2>/dev/null || true

echo "=== Redeploying ${SERVICE_NAME} ==="
if ! retry_railway up --service "$SERVICE_NAME" -y --detach; then
  echo "Deploy upload failed — check your internet and run this script again."
  exit 1
fi

DOMAIN="$(railway domain --service "$SERVICE_NAME" 2>/dev/null | grep -Eo '[a-z0-9.-]+\.up\.railway\.app' | head -1)"
if [[ -z "$DOMAIN" ]]; then
  echo "Generating public domain…"
  retry_railway domain --service "$SERVICE_NAME" || true
  DOMAIN="$(railway domain --service "$SERVICE_NAME" 2>/dev/null | grep -Eo '[a-z0-9.-]+\.up\.railway\.app' | head -1)"
fi

if [[ -z "$DOMAIN" ]]; then
  echo "No public domain yet. Railway → Settings → Networking → Generate Domain."
  exit 1
fi

API_URL="https://${DOMAIN}"
KEY="$(grep '^MOBILE_API_KEY=' "$JARVIS/.env" | cut -d= -f2- | tr -d '"')"

echo ""
echo "Waiting for ${API_URL}/health (up to 6 min)…"
ok=0
for i in $(seq 1 36); do
  if curl -sf "${API_URL}/health" >/dev/null 2>&1; then
    ok=1
    break
  fi
  printf "  building… (%d/36)\n" "$i"
  sleep 10
done

echo ""
if [[ "$ok" -eq 1 ]]; then
  curl -sS "${API_URL}/health"
  echo ""
  echo "Checking snapshot counts (MTD vs all-time)…"
  SNAP="$(curl -sS -H "X-API-Key: ${KEY}" "${API_URL}/v1/snapshot" 2>/dev/null || true)"
  if [[ -n "$SNAP" ]]; then
    python3 -c "import json,sys; d=json.loads(sys.argv[1]); h=d.get('home',{}); print('  schema_version:', d.get('schema_version','(old — redeploy needed)')); print('  Reviews MTD:', h.get('review_count','?')); print('  Reviews all-time:', h.get('total_review_count','?')); print('  Period:', h.get('report_period_label') or '(missing — old API)'); print('  Updated:', d.get('updated_at',''))" "$SNAP" 2>/dev/null \
      || echo "  (Could not parse snapshot JSON — check API key in jarvis/.env matches Railway MOBILE_API_KEY)"
  else
    echo "  Snapshot request failed — verify MOBILE_API_KEY on Railway matches jarvis/.env"
  fi
  echo ""
  cat >"$DESKTOP" <<EOF
Ops Command CLOUD API

URL for your phone app:
  ${API_URL}

API key:
  ${KEY}

Health check: ${API_URL}/health
EOF
  echo "SUCCESS — cloud API is LIVE."
  echo "Saved: $DESKTOP"
  echo "On iPhone: API URL = ${API_URL}"
else
  echo "Still not healthy. Open Railway → ops-command-api → Deployments → Logs."
  railway service logs --service "$SERVICE_NAME" 2>/dev/null | tail -40 || true
fi
