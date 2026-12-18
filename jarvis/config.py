"""JARVIS configuration — standalone local owner tool."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent

load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(PACKAGE_ROOT / ".env")

# VPN/Cursor proxy env breaks Supabase from local JARVIS (connection refused on 127.0.0.1).
for _proxy_var in (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "http_proxy",
    "https_proxy",
    "ALL_PROXY",
    "all_proxy",
    "SOCKS_PROXY",
    "SOCKS5_PROXY",
    "socks_proxy",
    "socks5_proxy",
):
    os.environ.pop(_proxy_var, None)

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()

# Fixed Ops Hub payroll (separate Supabase project from RO Guard)
FIXED_OPS_SUPABASE_URL = (
    os.getenv("FIXED_OPS_SUPABASE_URL", "").strip()
    or os.getenv("PAYROLL_SUPABASE_URL", "").strip()
)
FIXED_OPS_SUPABASE_KEY = (
    os.getenv("FIXED_OPS_SUPABASE_SERVICE_KEY", "").strip()
    or os.getenv("FIXED_OPS_SUPABASE_KEY", "").strip()
    or os.getenv("PAYROLL_SUPABASE_KEY", "").strip()
)

# Specialty Tool Room — dedicated Supabase project (see ~/Projects/specialty-tool-room)
TOOL_ROOM_SUPABASE_URL = (
    os.getenv("TOOL_ROOM_SUPABASE_URL", "").strip()
    or os.getenv("SPECIALTY_TOOLS_SUPABASE_URL", "").strip()
)
TOOL_ROOM_SUPABASE_KEY = (
    os.getenv("TOOL_ROOM_SUPABASE_SERVICE_KEY", "").strip()
    or os.getenv("TOOL_ROOM_SUPABASE_KEY", "").strip()
    or os.getenv("SPECIALTY_TOOLS_SUPABASE_KEY", "").strip()
)

# RecallPulse — separate Supabase project (see ~/Projects/recall-pulse)
RECALLPULSE_SUPABASE_URL = os.getenv("RECALLPULSE_SUPABASE_URL", "").strip()
# JARVIS is server-side local-only: prefer service_role for read access (RecallPulse RLS is authenticated-only).
RECALLPULSE_SUPABASE_KEY = (
    os.getenv("RECALLPULSE_SUPABASE_SERVICE_KEY", "").strip()
    or os.getenv("RECALLPULSE_SUPABASE_KEY", "").strip()
    or os.getenv("RECALLPULSE_SUPABASE_ANON_KEY", "").strip()
)
RECALLPULSE_LIMIT = int(os.getenv("JARVIS_RECALLPULSE_LIMIT", "20000"))
DECLINED_SERVICE_LIMIT = int(os.getenv("JARVIS_DECLINED_LIMIT", "20000"))
# Activity + call logs drive appointment attribution (must cover the selected range).
CALL_LOG_LIMIT = int(os.getenv("JARVIS_CALL_LOG_LIMIT", "15000"))
ACTIVITY_LOG_LIMIT = int(os.getenv("JARVIS_ACTIVITY_LOG_LIMIT", "20000"))

OLLAMA_HOST = os.getenv("JARVIS_OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("JARVIS_OLLAMA_MODEL", "llama3.2").strip()
JARVIS_PORT = int(os.getenv("JARVIS_PORT", "8765"))
REVIEW_LIMIT = int(os.getenv("JARVIS_REVIEW_LIMIT", "2000"))

# Local app URLs — sidebar quick links in JARVIS (override if ports change).

WAKE_WORD_MODEL = os.getenv("JARVIS_WAKE_WORD", "hey_jarvis").strip()
WAKE_THRESHOLD = float(os.getenv("JARVIS_WAKE_THRESHOLD", "0.22"))
# Spoken wake ack off by default — chime only (stops "yes / I'm listening" loops from speaker echo).
WAKE_ACK_PHRASE = os.getenv("JARVIS_WAKE_ACK", "").strip()
POST_SPEECH_COOLDOWN_SEC = float(os.getenv("JARVIS_POST_SPEECH_COOLDOWN", "14"))
WHISPER_SIZE = os.getenv("JARVIS_WHISPER_SIZE", "base").strip()
# Leave blank to auto-pick the best installed voice (Daniel / Reed / Karen).
TTS_VOICE = os.getenv("JARVIS_TTS_VOICE", "").strip()
TTS_RATE = int(os.getenv("JARVIS_TTS_RATE", "146"))
AUDIO_SAMPLE_RATE = 16000
WAKE_CHUNK = 1280  # 80 ms @ 16 kHz for openWakeWord
