# Ops Command Cloud API

Host the mobile API on Railway so your phone gets RO Guard / POPPS / Recall data when your Mac is off.

## Quick deploy (Mac)

1. Double-click **Ops Command Deploy Cloud** on your Desktop.
2. Log in to Railway in the browser when prompted.
3. Open **Ops-Command-Cloud-URL.txt** on your Desktop for the public URL and API key.
4. In the Ops Command app → **Connect to Mac**, paste the cloud URL and key (or run `scripts/set-cloud-api.sh` and rebuild).

## What runs in the cloud

- `GET /health` — liveness
- `GET /v1/snapshot` — full metrics JSON (requires `X-API-Key` header)

Data comes from **Supabase** (same as JARVIS). POPPS uses the **RO Guard POPPS archive** in Supabase — upload reports in RO Guard → POPPS Report. Local Downloads PDFs are skipped (`JARVIS_SKIP_DOWNLOADS_POPPS=1`).

## Railway variables

Set in Railway → Service → Variables (deploy script copies from `jarvis/.env`):

| Variable | Required |
|----------|----------|
| `MOBILE_API_KEY` | Yes |
| `SUPABASE_URL` | Yes |
| `SUPABASE_KEY` | Yes |
| `RECALLPULSE_SUPABASE_URL` | Yes |
| `RECALLPULSE_SUPABASE_SERVICE_KEY` | Yes |
| `JARVIS_SKIP_DOWNLOADS_POPPS` | `1` |

## Manual deploy

```bash
cd ~/RO_Guard_DEV_WORKING_COPY
npm install -g @railway/cli
railway login
railway init --name ops-command-api
# Set variables in dashboard or: railway variables --set KEY=value
railway up
railway domain
```

## Phone app

**Option A** — In-app settings (no rebuild): Connect panel → cloud URL + API key.

**Option B** — Rebuild with cloud URL baked in:

```bash
cd ~/Projects/ops-command-mobile
./scripts/set-cloud-api.sh
eas build --platform ios --profile preview
```
