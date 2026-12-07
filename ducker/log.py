"""A tiny local log file (%APPDATA%\\SpotifyDucker\\log.txt), capped at about 256 KB."""
import os
import threading
from datetime import datetime

from .settings import app_folder

_lock = threading.Lock()
MAX_BYTES = 256 * 1024
_disabled = False


def disable() -> None:
    """Stop writing (used while uninstalling, so the log folder isn't created again)."""
    global _disabled
    _disabled = True


def path() -> str:
    return os.path.join(app_folder(), "log.txt")


def write(message: str) -> None:
    if _disabled:
        return
    try:
        with _lock:
            os.makedirs(app_folder(), exist_ok=True)
            p = path()
            if os.path.exists(p) and os.path.getsize(p) > MAX_BYTES:
                os.replace(p, p + ".old")
            with open(p, "a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}\n")
    except Exception:
        pass  # logging must never break the app
