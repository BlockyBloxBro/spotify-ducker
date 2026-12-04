"""Pause and resume a music player through Windows' own media controls.

These are the same controls the volume flyout and lock screen use (System Media
Transport Controls). It targets the music player's media session only, so it can't pause
your video or call by accident, and it needs no Spotify login, API key or network.
If a player doesn't support these controls pausing fails and
the app lowers that player's volume instead.
"""
from __future__ import annotations

import asyncio
import concurrent.futures

from . import log

# Media-session ids differ from process names for some apps.
AUMID_HINTS = {
    "applemusic": ["AppleMusic", "AppleInc.AppleMusic"],
    "itunes": ["iTunes", "AppleInc.iTunes"],
    "youtube music": ["youtube-music", "YouTubeMusic", "YouTube Music"],
}


class MediaControl:
    """All Windows Runtime calls run on one private worker thread, kept apart from COM audio code."""

    TIMEOUT_S = 3.0

    def __init__(self):
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="media")
        self._available = True
        try:
            from winrt.windows.media.control import (  # noqa: F401
                GlobalSystemMediaTransportControlsSessionManager)
        except Exception as exc:
            self._available = False
            log.write(f"Media controls unavailable, pausing will fall back to lowering: {exc!r}")

    def _run(self, coro_fn, player: str) -> bool:
        if not self._available:
            return False
        try:
            fut = self._pool.submit(lambda: asyncio.run(coro_fn(player)))
            return bool(fut.result(timeout=self.TIMEOUT_S))
        except Exception as exc:
            log.write(f"Media control call for {player} failed: {exc!r}")
            return False

    def pause(self, player: str) -> bool:
        return self._run(_pause, player)

    def play(self, player: str) -> bool:
        return self._run(_play, player)

    def status(self, player: str):
        """'playing', 'paused', other text, or None if unknown."""
        if not self._available:
            return None
        try:
            fut = self._pool.submit(lambda: asyncio.run(_status(player)))
            return fut.result(timeout=self.TIMEOUT_S)
        except Exception:
            return None


async def _find(player: str):
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
    mgr = await M.request_async()
    hints = AUMID_HINTS.get(player.lower(), []) + [player]
    for session in mgr.get_sessions():
        aumid = (session.source_app_user_model_id or "").lower()
        if any(h.lower() in aumid for h in hints):
            return session
    return None


async def _pause(player: str) -> bool:
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as S
    session = await _find(player)
    if session is None:
        log.write(f"{player} has no Windows media session; can't pause it.")
        return False
    info = session.get_playback_info()
    if info is not None and info.playback_status != S.PLAYING:
        return False
    return bool(await session.try_pause_async())


async def _play(player: str) -> bool:
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as S
    session = await _find(player)
    if session is None:
        return False
    info = session.get_playback_info()
    # Smart resume: only press play if the player is still sitting paused where we left it.
    if info is not None and info.playback_status != S.PAUSED:
        log.write(f"Not resuming {player}: it's {info.playback_status.name.lower()} now.")
        return False
    return bool(await session.try_play_async())


async def _status(player: str):
    session = await _find(player)
    if session is None:
        return None
    info = session.get_playback_info()
    return info.playback_status.name.lower() if info is not None else None
