"""Linux versions of the small system helpers: single instance, start at login, open a folder,
and play the test sound. Start at login writes one file, ~/.config/autostart/spotify-ducker.desktop,
only if you turn it on."""
from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
import sys
import tempfile

from .. import log

AUTOSTART = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                         "autostart", "spotify-ducker.desktop")

_lock_file = None


def already_running() -> bool:
    global _lock_file
    run_dir = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    _lock_file = open(os.path.join(run_dir, "spotify-ducker.lock"), "w")
    try:
        fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True


def _launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return f'"{sys.executable}" -m ducker'


def get_start_with_windows() -> bool:   # same name as on Windows: "start at login"
    return os.path.exists(AUTOSTART)


def set_start_with_windows(on: bool) -> None:
    try:
        if on:
            os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
            with open(AUTOSTART, "w", encoding="utf-8") as f:
                f.write("[Desktop Entry]\nType=Application\nName=Spotify Ducker\n"
                        f"Exec={_launch_command()}\nX-GNOME-Autostart-enabled=true\n"
                        "Comment=Lowers or pauses your music when other apps play sound\n")
        elif os.path.exists(AUTOSTART):
            os.remove(AUTOSTART)
    except OSError as exc:
        log.write(f"Couldn't change start at login: {exc!r}")


def open_path(path: str) -> None:
    try:
        subprocess.Popen(["xdg-open", path])
    except Exception as exc:
        log.write(f"Couldn't open {path}: {exc!r}")


def play_wav_bytes(data: bytes) -> None:
    """Plays through the normal desktop sound server, like any app's sound."""
    fd, path = tempfile.mkstemp(suffix=".wav", prefix="spotify-ducker-test-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        for player in ("pw-play", "paplay", "aplay"):
            if shutil.which(player):
                subprocess.run([player, path], check=False)
                return
        log.write("No sound player (pw-play, paplay or aplay) was found for the test sound.")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def wait_for_pid(pid: int, timeout_s: float = 15) -> None:
    import time
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except OSError:
            return
        time.sleep(0.2)


class Hotkey:
    """Global hotkeys need a keyboard grab on Linux (and aren't allowed on Wayland), so the
    on/off hotkey is Windows-only. Use the tray menu instead."""

    def __init__(self, text, callback):
        self.ok = False

    def start(self):
        log.write("The on/off hotkey is Windows-only; use the tray menu on Linux.")

    def stop(self):
        pass
