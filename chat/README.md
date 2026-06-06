# JARVIS Chat (browser command center)

HUD dashboard + chat + in-browser voice. Runs on your Mac only — **not deployed to dealerships**.

Voice-only hands-free mode lives in **`../jarvis/`** (JARVIS Voice on Desktop).

## Run

**Recommended** (background — survives closing Terminal):

```bash
cd ~/RO_Guard_DEV_WORKING_COPY/chat
bash start.sh
```

Or double-click **JARVIS Browser** on your Desktop.

**Foreground** (must keep Terminal open):

```bash
bash run.sh
```

Open http://127.0.0.1:8765

Or double-click **JARVIS Browser** on your Desktop.

## Setup

Uses the same `.env` as JARVIS (`../jarvis/.env`) — Supabase + Ollama on this Mac.

```bash
cd ../jarvis
./setup.sh
```

## Related

| Folder | Purpose |
|--------|---------|
| `../ro_guard/` | RO Shield product (dealership app) |
| `../jarvis/` | Voice / “Hey Jarvis” listener + shared Python engine |
