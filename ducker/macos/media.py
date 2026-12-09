"""Pause and resume a music player on macOS through its AppleScript commands (see players.py).
Calls run on the app's media worker thread, so a slow osascript never holds up the engine."""
from __future__ import annotations

import threading

from .. import log
from . import players


class MediaControl:
    def __init__(self):
        self._lock = threading.Lock()

    def status(self, player: str):
        bundle = players.bundle_for(player)
        if bundle is None:
            return None
        with self._lock:
            text = players.run(bundle, "get player state as string")
        return text.lower() if text else None   # 'playing', 'paused' or 'stopped'

    def _do(self, player: str, command: str, need_status: str) -> bool:
        bundle = players.bundle_for(player)
        if bundle is None:
            log.write(f"{player} has no AppleScript controls on macOS; can't {command} it.")
            return False
        with self._lock:
            state = players.run(bundle, "get player state as string")
            if not state or state.lower() != need_status:
                return False
            return players.run(bundle, command) is not None

    def pause(self, player: str) -> bool:
        return self._do(player, "pause", "playing")

    def play(self, player: str) -> bool:
        # Smart resume: only press play if it's still paused where we left it.
        return self._do(player, "play", "paused")
