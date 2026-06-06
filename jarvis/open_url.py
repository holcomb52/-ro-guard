"""Open a URL in the system default browser (bypasses Streamlit / embedded webview links)."""

from __future__ import annotations

import platform
import shutil
import subprocess
import webbrowser


def open_external_url(url: str) -> bool:
    """Return True if a handler was invoked."""
    target = (url or "").strip()
    if not target:
        return False

    system = platform.system()
    if system == "Darwin":
        # osascript is reliable from Streamlit / sandboxed Python; plain `open` can fail.
        escaped = target.replace("\\", "\\\\").replace('"', '\\"')
        subprocess.run(
            ["osascript", "-e", f'open location "{escaped}"'],
            check=False,
        )
        return True
    if system == "Windows":
        subprocess.run(["cmd", "/c", "start", "", target], check=False)
        return True

    for cmd in ("xdg-open", "gio"):
        opener = shutil.which(cmd)
        if opener:
            if cmd == "gio":
                subprocess.run([opener, "open", target], check=False)
            else:
                subprocess.run([opener, target], check=False)
            return True

    webbrowser.open(target)
    return True
