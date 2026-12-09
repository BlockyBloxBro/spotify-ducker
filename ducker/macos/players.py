"""Talks to music players on macOS through their own AppleScript commands (Apple events).

macOS has no per-app volume mixer like Windows or PulseAudio, but Spotify and Apple Music both
expose "sound volume", "player state", "play" and "pause" to AppleScript. That needs no admin
rights: the first time, macOS asks the user once "Spotify Ducker wants to control Spotify"
(System Settings > Privacy & Security > Automation), and that's all.

Safety: scripts are built only from the fixed table below and integers, never from app names or
other text that came from outside, so nothing can be injected into the AppleScript.
"""
from __future__ import annotations

import subprocess
import threading
import time

from .. import log

# Display name the engine matches against settings.music_players -> bundle id.
# "Apple Music" squashes to "applemusic", which matches the default "AppleMusic" entry.
PLAYERS = {
    "Spotify": "com.spotify.client",
    "Apple Music": "com.apple.Music",
}
_ALIASES = {"applemusic": "Apple Music", "music": "Apple Music", "itunes": "Apple Music", "spotify": "Spotify"}

OSASCRIPT_TIMEOUT_S = 4.0


def bundle_for(player: str) -> str | None:
    squashed = player.lower().replace(" ", "").replace("-", "").replace("_", "")
    name = _ALIASES.get(squashed)
    return PLAYERS.get(name) if name else None


def _guarded(bundle: str, body: str) -> str:
    # "is running" never launches the app; a bare "tell application" would start Spotify.
    return (f'if application id "{bundle}" is running then\n'
            f'  tell application id "{bundle}" to {body}\n'
            f'end if')


def run(bundle: str, body: str) -> str | None:
    """Run one guarded command; returns its text result, '' if the app isn't running, None on error."""
    assert bundle in PLAYERS.values(), "only scripts for known players"
    try:
        out = subprocess.run(["/usr/bin/osascript", "-e", _guarded(bundle, body)],
                             capture_output=True, text=True, timeout=OSASCRIPT_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.write(f"AppleScript call to {bundle} failed: {exc!r}")
        return None
    if out.returncode != 0:
        err = out.stderr.strip()
        if "-1743" in err:   # errAEEventNotPermitted: the user said no in the Automation prompt
            log.write(f"macOS isn't allowing control of {bundle}. Turn it on in System Settings > "
                      "Privacy & Security > Automation.")
        else:
            log.write(f"AppleScript call to {bundle} failed: {err}")
        return None
    return out.stdout.strip()


class VolumeCache:
    """Reads and writes player volumes on one background thread.

    The engine fades 30 times a second, but each osascript call takes tens of milliseconds, so the
    engine must never wait on one. set() records the wanted level and returns at once; the worker
    sends only the newest level. get() answers from the cache, which the worker refreshes about
    once a second so a volume change you make yourself is still noticed.

    Players store whole percents, so set() rounds first: the engine then reads back exactly what
    the player will report, and doesn't mistake our own rounding for you moving the slider.
    """

    REFRESH_S = 1.0
    QUIET_AFTER_WRITE_S = 1.5   # don't re-read mid-fade; a stale read would look like a user change

    def __init__(self):
        self._lock = threading.Condition()
        self._value: dict[str, float | None] = {}
        self._pending: dict[str, int] = {}
        self._gen: dict[str, int] = {}
        self._read_at: dict[str, float] = {}
        self._wrote_at: dict[str, float] = {}
        self._wanted: set[str] = set()     # bundles the engine has asked about
        self._stop = False
        threading.Thread(target=self._loop, name="player-volume", daemon=True).start()

    def watch(self, bundle: str) -> None:
        """Start keeping this player's volume fresh (called as soon as the player is seen), so the
        cache is already warm when other audio starts and the engine needs the volume at once."""
        with self._lock:
            if bundle not in self._wanted:
                self._wanted.add(bundle)
                self._lock.notify()

    def get(self, bundle: str) -> float | None:
        self.watch(bundle)
        with self._lock:
            if bundle in self._value:
                return self._value[bundle]
            gen = self._gen.get(bundle, 0)
        # Cold cache: an empty answer would look like "you took over", so read once right now.
        text = run(bundle, "get sound volume")
        value = int(text) / 100 if text and text.isdigit() else None
        with self._lock:
            if self._gen.get(bundle, 0) == gen:
                self._value[bundle] = value
                self._read_at[bundle] = time.monotonic()
            return self._value.get(bundle)

    def set(self, bundle: str, v: float) -> float:
        pct = max(0, min(100, round(v * 100)))
        with self._lock:
            self._pending[bundle] = pct
            self._gen[bundle] = self._gen.get(bundle, 0) + 1
            self._value[bundle] = pct / 100
            self._wrote_at[bundle] = time.monotonic()
            self._lock.notify()
        return pct / 100

    def close(self) -> None:
        with self._lock:
            self._stop = True
            self._lock.notify()

    def _loop(self) -> None:
        while True:
            with self._lock:
                self._lock.wait(timeout=0.25)
                if self._stop:
                    return
                writes, self._pending = self._pending, {}
                now = time.monotonic()
                reads = [(b, self._gen.get(b, 0)) for b in self._wanted
                         if b not in writes
                         and now - self._read_at.get(b, -1e9) >= self.REFRESH_S
                         and now - self._wrote_at.get(b, -1e9) >= self.QUIET_AFTER_WRITE_S]
            for bundle, pct in writes.items():
                run(bundle, f"set sound volume to {int(pct)}")
            for bundle, gen in reads:
                text = run(bundle, "get sound volume")
                value = int(text) / 100 if text and text.isdigit() else None
                with self._lock:
                    self._read_at[bundle] = time.monotonic()
                    if self._gen.get(bundle, 0) == gen:   # no write happened while we were reading
                        self._value[bundle] = value
