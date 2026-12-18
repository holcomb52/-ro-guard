# Ops Command Cloud API

Host the mobile API on Railway so your phone gets RO Guard / POPPS / Recall data when your Mac is off.

## Quick deploy (Mac)

1. Double-click **Ops Command Deploy Cloud** on your Desktop.
2. Log in to Railway in the browser when prompted.
3. Open **Ops-Command-Cloud-URL.txt** on your Desktop for the public URL and API key.
4. In the Ops Command app → **Connect to Mac**, paste the cloud URL and key (or run `scripts/set-cloud-api.sh` and rebuild).

## What runs in the cloud

- `GET /health` — liveness
- `GET /v1/snapshot` — full metrics JSON (requires `X-API-Key` header). When diagnostic pods are configured, the JSON also includes `pods.counts` only. If that read fails or the pods env vars are unset, `pods` is omitted and the rest of the snapshot still returns.
- `GET /v1/pods` — read-only diagnostic pod board (requires `X-API-Key`, same as snapshot; not payroll-gated). Reads Fixed Ops Hub tables `diagnostic_pods`, `diagnostic_pod_techs`, and `diagnostic_pod_assignments`. Never writes.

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
| `FIXED_OPS_SUPABASE_URL` | Required for `/v1/pods` |
| `FIXED_OPS_SUPABASE_SERVICE_KEY` | Required for `/v1/pods` |

`/v1/pods` uses only `FIXED_OPS_SUPABASE_URL` and `FIXED_OPS_SUPABASE_SERVICE_KEY`. The URL must be the Fixed Ops Hub project (`qpgvqntjmuyfundbojbu`). The key must be that project's service_role secret. Pods do not read `FIXED_OPS_SUPABASE_KEY` and do not fall back to the RO Guard `SUPABASE_URL` / `SUPABASE_KEY`. If either pods variable is missing, `GET /v1/pods` returns HTTP 503 `{"error": "fixed_ops_not_configured"}`.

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
