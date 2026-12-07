"""Runs play/pause/status calls on a background worker so the engine thread never waits on them.

Windows' media controls (and, more rarely, D-Bus on Linux) can hang. The engine used to wait up to
3 seconds per call, which froze fades and could leave the music stuck lowered or paused. Now the
engine submits a call, keeps ticking, and acts on the result once it arrives.

If a call is still running after TIMEOUT_S, the worker that runs it is abandoned and a fresh one
is started, so a single stuck call can't block every later one. Workers are daemon threads, so an
abandoned one never keeps the app running after Quit (or blocks an update waiting for it to exit).
"""
from __future__ import annotations

import concurrent.futures
import queue
import threading
import time

from . import log


class _Worker:
    """One daemon thread working through a queue. Daemon, so a call that never returns can't keep
    the app running after Quit (a ThreadPoolExecutor's threads are joined when Python exits)."""

    def __init__(self, gen: int, run):
        self.queue: queue.Queue = queue.Queue()
        self.thread = threading.Thread(target=self._loop, args=(run,), name=f"media{gen}", daemon=True)
        self.thread.start()

    def _loop(self, run) -> None:
        while True:
            item = self.queue.get()
            if item is None:
                return
            fut, kind, player = item
            if fut.set_running_or_notify_cancel():
                try:
                    fut.set_result(run(kind, player))
                except BaseException as exc:
                    fut.set_exception(exc)

    def abandon(self) -> None:
        """Cancel everything still waiting; the stuck call itself is left to finish (or not) alone."""
        while True:
            try:
                item = self.queue.get_nowait()
            except queue.Empty:
                break
            if item is not None:
                item[0].cancel()
        self.queue.put(None)   # ends the thread if the stuck call ever returns


class BackgroundMedia:
    TIMEOUT_S = 3.0

    def __init__(self, media, clock=time.monotonic):
        self._media = media
        self._clock = clock
        self._lock = threading.Lock()
        self._gen = 0
        self._busy_since: float | None = None   # when the running call started (current worker)
        self._worker = self._new_worker()

    def _new_worker(self) -> _Worker:
        self._gen += 1
        self._busy_since = None
        gen = self._gen
        return _Worker(gen, lambda kind, player: self._call(gen, kind, player))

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
        fut: concurrent.futures.Future = concurrent.futures.Future()
        if kind == "status" and not hasattr(self._media, "status"):
            fut.set_result(None)
            return fut
        with self._lock:
            if self._busy_since is not None and self._clock() - self._busy_since > self.TIMEOUT_S:
                log.write("A media control call got stuck; starting a fresh worker for the next ones.")
                old = self._worker
                self._worker = self._new_worker()
                # Calls queued behind the stuck one are cancelled; the engine treats them as failed.
                old.abandon()
            self._worker.queue.put((fut, kind, player))
        return fut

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
