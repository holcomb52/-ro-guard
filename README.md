# JARVIS (local owner assistant)

**Not deployed to dealerships.** This is a standalone project that runs on your Mac at home. RO Guard lives separately in `../ro_guard/` and does not import or require JARVIS.

## What it does

- Loads **RO Guard** review data and **POPPS** reports from your RO Shield Supabase project
- Loads **RecallPulse** recall/call data from a **separate** RecallPulse Supabase project
- Builds aggregate snapshots (scores, outcomes, recalls, campaigns, agents)
- Answers questions using **Ollama on your Mac** — no ChatGPT, no external AI API

## Setup (one time)

1. **Configure `.env`:**
   ```bash
   cp .env.example .env
   # Add SUPABASE_URL + SUPABASE_KEY (RO Guard / POPPS)
   # Add RECALLPULSE_SUPABASE_URL + RECALLPULSE_SUPABASE_KEY (RecallPulse cloud — not RO Shield)
   ```

2. **Install Ollama:** https://ollama.com

3. **Pull a model:**
   ```bash
   ollama pull llama3.2
   ```

4. **Install JARVIS:**
   ```bash
   ./setup.sh
   ./build_apps.sh
   brew install ffmpeg
   ```

   JARVIS uses `.venv/` in this project — separate from RO Guard / Streamlit Cloud.

5. **One-click bookmark (run once):**
   ```bash
   ./scripts/install-autostart.sh
   ```
   This starts JARVIS at login and keeps it running. Bookmark **http://127.0.0.1:8765** — no Terminal after that.

## Run without Terminal (double-click apps)

Build once:

```bash
./build_apps.sh
```

Then open **`apps/`** in Finder and double-click:

| App | What it does |
|-----|----------------|
| **JARVIS Voice** | Starts hands-free listening in the background (no Terminal window) |
| **JARVIS Browser** | Opens the chat UI at http://127.0.0.1:8765 |
| **Stop JARVIS** | Stops voice + browser |

First launch: macOS asks for **Microphone** access for **JARVIS Voice** — click **Allow**.

Optional: **System Settings → General → Login Items → +** add **JARVIS Voice** to start at sign-in.

Logs: `logs/listen.log` and `logs/browser.log`

## Run (Terminal)

Browser chat lives in **`../chat/`**:

```bash
cd ../chat
./run.sh
```

Or from this folder (same thing):

```bash
./run.sh
```

## Hands-free — “Hey Jarvis” (recommended)

No buttons. Keeps listening on your Mac until you press Ctrl+C.

```bash
./listen.sh
```

1. macOS may ask for **microphone access** for Terminal — click **Allow**
2. Wait for `JARVIS is listening hands-free`
3. Say: **“Hey Jarvis”** → short pause → your question  
   Example: *“Hey Jarvis… how many claims are pending an OEM outcome?”*
4. JARVIS transcribes locally, answers via Ollama, and **speaks the reply**

Wake word detection uses **openWakeWord** on-device (not cloud). Still not deployed to dealerships.

## Chat vs Voice (browser UI)

| Tab | How it works |
|-----|----------------|
| **Chat** | Type questions or use quick buttons |
| **Voice** | Record → transcribed locally (Whisper) → Ollama answers → optional macOS speech |

No Google/Apple cloud speech APIs. Microphone access is only in your local browser talking to JARVIS on your Mac.

## Policy separation

| | RO Guard (store) | RecallPulse | JARVIS (you) |
|---|------------------|-------------|--------------|
| Project folder | `../ro_guard/` | `~/Projects/recall-pulse` | this folder |
| Supabase | RO Shield project | RecallPulse cloud project | reads both via `.env` |
| Where it runs | Streamlit Cloud | RecallPulse app / cloud | Your Mac |
| AI | None | Per app | Local Ollama only |
| Who uses it | Dealership staff | Call center / outreach | Owner / warranty manager |
| In corporate deploy | Yes | Separate product | **No** |

Optional: copy overrides into `jarvis/.env` to change the Ollama model or port without editing the root `.env`.
