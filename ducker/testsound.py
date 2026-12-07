"""A short, gentle test tone, so you can watch the music dip and come back.

The tone is made and played by a second, short-lived copy of this app (started with
--play-test-sound), exactly like any other app playing a sound. Nothing is recorded.

Why a separate copy: building and playing the sound inside the main app could freeze the whole app
on Windows when nothing else was playing (reported on 0.4.3). Building the tone is heavy pure-Python
work that competes with the engine and window for Python's interpreter lock, and the sound then
opened an audio stream inside the same process that reads the mixer. A separate process shares
neither, and if it ever hangs it is simply stopped, so the app stays responsive whatever happens.
"""
from __future__ import annotations

import io
import math
import os
import signal
import struct
import subprocess
import sys
import threading
import wave

from . import log
from .childenv import system_library_path

RATE = 44100


MAX_SECONDS = 10.0
FLAG = "--play-test-sound"


def make_wav(seconds: float = 4.0) -> bytes:
    """Soft two-note chime, repeated, with gentle fades so it isn't harsh."""
    notes = [523.25, 659.25]  # C5, E5
    n = int(RATE * max(0.0, min(MAX_SECONDS, seconds)))
    seconds = n / RATE
    frames = bytearray()
    for i in range(n):
        t = i / RATE
        f = notes[int(t * 2) % 2]
        beat = (t * 2) % 1.0
        env = min(1.0, beat * 20) * math.exp(-beat * 2.2)            # pluck per note
        fade = min(1.0, t * 4, (seconds - t) * 4)                     # whole-clip fade in/out
        s = 0.22 * env * fade * (math.sin(2 * math.pi * f * t) + 0.3 * math.sin(4 * math.pi * f * t))
        frames += struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(frames))
    return buf.getvalue()


def child_command(seconds: float) -> list[str]:
    """How to start a copy of this app that only plays the test sound and exits."""
    if getattr(sys, "frozen", False):          # packaged app: run our own .exe / binary
        return [sys.executable, FLAG, f"{seconds:g}"]
    exe = sys.executable
    if os.name == "nt" and exe.lower().endswith("pythonw.exe"):
        exe = exe[:-len("pythonw.exe")] + "python.exe"   # pythonw drops the exit code; no window either way
    return [exe, "-m", "ducker", FLAG, f"{seconds:g}"]


def _child_env() -> dict:
    """Same idea as the updater's: a packaged copy must unpack and use its own files."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    system_library_path(env)   # Linux: not our bundled libraries
    if not getattr(sys, "frozen", False):        # running from source: find the ducker package
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


def child_main(arg: str) -> int:
    """Runs in the short-lived copy: build the tone, play it, exit. No window, tray or engine."""
    try:
        seconds = max(0.0, min(MAX_SECONDS, float(arg)))
    except (TypeError, ValueError):
        seconds = 4.0
    try:
        from .osal import IS_WINDOWS, play_wav_bytes
        if IS_WINDOWS:
            play_wav_bytes(make_wav(seconds))
        else:   # stop the player (and delete its temp file) before the parent's own limit
            play_wav_bytes(make_wav(seconds), timeout_s=seconds + 5.0)
        return 0
    except Exception as exc:
        log.write(f"Test sound failed: {exc!r}")
        return 1


_busy = threading.Lock()


def _remove_stale_wavs() -> None:
    """A copy that had to be killed can't delete its temp file (Linux), so do it here."""
    import glob
    import tempfile
    for path in glob.glob(os.path.join(tempfile.gettempdir(), "spotify-ducker-test-*.wav")):
        try:
            os.remove(path)
        except OSError:
            pass


def play(seconds: float = 4.0, *, command=None, timeout_s: float | None = None) -> bool:
    """Plays in the background and returns at once. Returns False if a test is already playing.

    The sound comes from a separate process; this only starts it and waits for it on a worker
    thread, so the window, tray and engine never wait on it. A stuck player is stopped."""
    if not _busy.acquire(blocking=False):
        return False
    cmd = command or child_command(seconds)
    limit = timeout_s if timeout_s is not None else seconds + 8.0   # startup + play + slack

    def run():
        proc = None
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            # On Linux the copy gets its own process group, so a stuck copy is stopped together
            # with the pw-play/paplay it started.
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, close_fds=True, env=_child_env(),
                                    creationflags=flags, start_new_session=(os.name != "nt"))
            code = proc.wait(timeout=limit)
            if code != 0:
                log.write(f"Test sound player exited with code {code}.")
        except subprocess.TimeoutExpired:
            log.write("The test sound player got stuck; stopped it.")
            try:
                if os.name != "nt":
                    os.killpg(proc.pid, signal.SIGKILL)   # the copy and any player it started
                else:
                    proc.kill()
                proc.wait(timeout=5)
            except Exception as exc:
                log.write(f"Stopping the test sound player failed: {exc!r}")
            _remove_stale_wavs()
        except Exception as exc:
            log.write(f"Test sound failed: {exc!r}")
        finally:
            _busy.release()

    log.write("Playing the test sound.")
    threading.Thread(target=run, daemon=True, name="test-sound").start()
    return True
