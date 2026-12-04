"""A short, gentle test tone, so you can watch the music dip and come back.

It's played with Python's built-in winsound, through this app's own audio session,
exactly like any other app playing a sound. Nothing is recorded.
"""
from __future__ import annotations

import io
import math
import struct
import threading
import wave

from . import log

RATE = 44100


def make_wav(seconds: float = 4.0) -> bytes:
    """Soft two-note chime, repeated, with gentle fades so it isn't harsh."""
    notes = [523.25, 659.25]  # C5, E5
    n = int(RATE * seconds)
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


_busy = threading.Lock()


def play(seconds: float = 4.0) -> bool:
    """Plays in the background. Returns False if a test is already playing."""
    if not _busy.acquire(blocking=False):
        return False

    def run():
        try:
            import winsound
            winsound.PlaySound(make_wav(seconds), winsound.SND_MEMORY)
        except Exception as exc:
            log.write(f"Test sound failed: {exc!r}")
        finally:
            _busy.release()

    log.write("Playing the test sound.")
    threading.Thread(target=run, daemon=True, name="test-sound").start()
    return True
