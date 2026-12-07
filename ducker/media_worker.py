"""Runs play/pause/status calls on a background worker so the engine thread never waits on them.

Windows' media controls (and, more rarely, D-Bus on Linux) can hang. The engine used to wait up to
3 seconds per call, which froze fades and could leave the music stuck lowered or paused. Now the
engine submits a call, keeps ticking, and acts on the result once it arrives.

If a call is still running after TIMEOUT_S, the worker that runs it is abandoned and a fresh one
is started, so a single stuck call can't block every later one.
"""
from __future__ import annotations

import concurrent.futures
import threading
import time

from . import log


class BackgroundMedia:
    TIMEOUT_S = 3.0

    def __init__(self, media, clock=time.monotonic):
        self._media = media
        self._clock = clock
        self._lock = threading.Lock()
        self._gen = 0
        self._busy_since: float | None = None   # when the running call started (current worker)
        self._pool = self._new_pool()

    def _new_pool(self):
        self._gen += 1
        self._busy_since = None
        return concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"media{self._gen}")

    def _call(self, gen: int, kind: str, player: str):
        with self._lock:
            if gen == self._gen:
                self._busy_since = self._clock()
        try:
            return getattr(self._media, kind)(player)
        finally:
            with self._lock:
                if gen == self._gen:
                    self._busy_since = None

    def submit(self, kind: str, player: str) -> concurrent.futures.Future:
        """kind is "pause", "play" or "status". Returns a Future; never blocks."""
        if kind == "status" and not hasattr(self._media, "status"):
            fut: concurrent.futures.Future = concurrent.futures.Future()
            fut.set_result(None)
            return fut
        with self._lock:
            if self._busy_since is not None and self._clock() - self._busy_since > self.TIMEOUT_S:
                log.write("A media control call got stuck; starting a fresh worker for the next ones.")
                old = self._pool
                self._pool = self._new_pool()
                # Calls queued behind the stuck one are cancelled; the engine treats them as failed.
                old.shutdown(wait=False, cancel_futures=True)
            gen = self._gen
            return self._pool.submit(self._call, gen, kind, player)

    # Blocking versions, used only when quitting (the engine thread is about to end anyway).
    def _wait(self, kind: str, player: str):
        try:
            return self.submit(kind, player).result(timeout=self.TIMEOUT_S)
        except Exception as exc:
            log.write(f"Media control call ({kind} {player}) failed: {exc!r}")
            return None

    def pause(self, player: str) -> bool:
        return bool(self._wait("pause", player))

    def play(self, player: str) -> bool:
        return bool(self._wait("play", player))

    def status(self, player: str):
        return self._wait("status", player)
