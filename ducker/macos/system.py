"""macOS versions of the small system helpers. Everything stays inside the user's own account:
start at login is one LaunchAgent file in ~/Library/LaunchAgents, written only if you turn it on."""
from __future__ import annotations

import fcntl
import os
import plistlib
import subprocess
import sys
import tempfile
import time

from .. import log

LABEL = "io.github.blockybloxbro.SpotifyDucker"
LAUNCH_AGENT = os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist")

_lock_file = None


def _lock_dir() -> str:
    # $TMPDIR on macOS is a per-user folder under /var/folders, readable only by this user.
    return tempfile.gettempdir()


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


def _launch_args() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable]
    run = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "run.pyw")
    return [sys.executable, run]


def get_start_with_windows() -> bool:   # same name as on Windows: "start at login"
    return os.path.exists(LAUNCH_AGENT)


def _not_installed() -> bool:
    """A packaged app still running from the .dmg (or from macOS's temporary "translocated" copy of a
    freshly downloaded app) would point the login item at a path that's gone after a restart."""
    if not getattr(sys, "frozen", False):
        return False
    exe = os.path.realpath(sys.executable)
    return exe.startswith("/Volumes/") or "/AppTranslocation/" in exe


def set_start_with_windows(on: bool) -> bool:
    if on and _not_installed():
        log.write("Start at login needs the app in Applications: drag Spotify Ducker from the .dmg to "
                  "Applications, open it from there, then turn this on.")
        return False
    try:
        if on:
            os.makedirs(os.path.dirname(LAUNCH_AGENT), exist_ok=True)
            with open(LAUNCH_AGENT, "wb") as f:
                # A list of arguments, not a shell string, so paths with spaces need no quoting.
                plistlib.dump({"Label": LABEL, "ProgramArguments": _launch_args(),
                               "RunAtLoad": True, "ProcessType": "Interactive"}, f)
        elif os.path.exists(LAUNCH_AGENT):
            os.remove(LAUNCH_AGENT)
    except OSError as exc:
        log.write(f"Couldn't change start at login: {exc!r}")
        return False
    return True


def open_path(path: str) -> None:
    try:
        subprocess.Popen(["/usr/bin/open", path])
    except Exception as exc:
        log.write(f"Couldn't open {path}: {exc!r}")


PLAYER_TIMEOUT_S = 15.0


def play_wav_bytes(data: bytes, timeout_s: float = PLAYER_TIMEOUT_S) -> None:
    fd, path = tempfile.mkstemp(suffix=".wav", prefix="spotify-ducker-test-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        try:
            subprocess.run(["/usr/bin/afplay", path], check=False, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            log.write("afplay got stuck playing the test sound; stopped it.")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def wait_for_pid(pid: int, timeout_s: float = 15) -> None:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except OSError:
            return
        time.sleep(0.2)


class Hotkey:
    """Not ported yet. (Carbon's RegisterEventHotKey would work without Accessibility permission,
    unlike a keyboard event tap, if you want to add it later.)"""

    def __init__(self, text, callback):
        self.ok = False

    def start(self):
        log.write("The on/off hotkey isn't available on macOS yet; use the menu bar icon.")

    def stop(self):
        pass
