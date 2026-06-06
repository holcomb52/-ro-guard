"""Legacy entry point — chat UI moved to ../../chat/app.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_chat_app = Path(__file__).resolve().parents[2] / "chat" / "app.py"
_spec = importlib.util.spec_from_file_location("jarvis_chat", _chat_app)
if _spec is None or _spec.loader is None:
    raise RuntimeError(f"Cannot load chat app at {_chat_app}")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
