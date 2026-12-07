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


def _lock_dir() -> str:
    """A folder only this user can write to: $XDG_RUNTIME_DIR, else ~/.cache/SpotifyDucker
    (never the shared /tmp, where another user could own or plant the file)."""
    run_dir = os.environ.get("XDG_RUNTIME_DIR")
    if run_dir and os.path.isdir(run_dir):
        return run_dir
    d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "SpotifyDucker")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def already_running() -> bool:
    global _lock_file
    try:
        fd = os.open(os.path.join(_lock_dir(), "spotify-ducker.lock"),
                     os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except OSError as exc:
        log.write(f"Couldn't create the single-instance lock, starting anyway: {exc!r}")
        return False
    _lock_file = os.fdopen(fd, "r+")
    try:
        fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True


def _desktop_quote(arg: str) -> str:
    """Quote one Exec= argument as the Desktop Entry spec asks: inside double quotes, escape
    " ` $ and \\; then escape every backslash again because the value itself is a string."""
    quoted = '"' + "".join("\\" + c if c in '"`$\\' else c for c in arg) + '"'
    return quoted.replace("\\", "\\\\").replace("%", "%%")


def _launch_command() -> str:
    if getattr(sys, "frozen", False):
        return _desktop_quote(sys.executable)
    # From source, "-m ducker" only works inside the project folder, and autostart runs elsewhere.
    return f"{_desktop_quote(sys.executable)} {_desktop_quote(_run_script())}"


def _run_script() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "run.pyw")


def get_start_with_windows() -> bool:   # same name as on Windows: "start at login"
    return os.path.exists(AUTOSTART)


def set_start_with_windows(on: bool) -> bool:
    """Returns False if it couldn't be changed (already logged)."""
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
        return False
    return True


def _child_env() -> dict:
    """The environment for programs we start (xdg-open, the sound player). The packaged app points
    LD_LIBRARY_PATH at its own bundled libraries; other programs must get the system's back, or they
    can load the wrong library versions and fail. PyInstaller keeps the original in *_ORIG."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        orig = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if orig is not None:
            env["LD_LIBRARY_PATH"] = orig
        else:
            env.pop("LD_LIBRARY_PATH", None)
    return env


def open_path(path: str) -> None:
    try:
        subprocess.Popen(["xdg-open", path], env=_child_env())
    except Exception as exc:
        log.write(f"Couldn't open {path}: {exc!r}")


PLAYER_TIMEOUT_S = 15.0   # the test tone is at most 10 s; a player that hangs is stopped


def play_wav_bytes(data: bytes, timeout_s: float = PLAYER_TIMEOUT_S) -> None:
    """Plays through the normal desktop sound server, like any app's sound."""
    fd, path = tempfile.mkstemp(suffix=".wav", prefix="spotify-ducker-test-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        for player in ("pw-play", "paplay", "aplay"):
            if shutil.which(player):
                try:
                    subprocess.run([player, path], check=False, timeout=timeout_s, env=_child_env())   # kills it on timeout
                except subprocess.TimeoutExpired:
                    log.write(f"{player} got stuck playing the test sound; stopped it.")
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
