"""Pause and resume a music player on Linux through MPRIS, the standard D-Bus media controls
(the same ones your desktop's media keys and panel use). It talks only to the player's own
org.mpris.MediaPlayer2.* service on your session bus. No network, no login."""
from __future__ import annotations

import threading

from .. import log

PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
MPRIS = "org.mpris.MediaPlayer2."


def match_player(player: str, names) -> str | None:
    """The MPRIS bus name for a player: an exact match on the first name segment wins
    (org.mpris.MediaPlayer2.spotify for "Spotify"); a partial match is only a fallback, and
    never for names shorter than 4 letters, which would match almost anything."""
    squash = lambda x: x.lower().replace(" ", "").replace("-", "").replace("_", "")  # noqa: E731
    want = squash(player)
    tails = [(n, squash(n[len(MPRIS):].split(".")[0])) for n in names if n.startswith(MPRIS)]
    for n, tail in tails:
        if tail == want:
            return n
    if len(want) < 4:
        return None
    for n, tail in tails:
        if len(tail) >= 4 and (want in tail or tail in want):
            return n
    return None


class MediaControl:
    def __init__(self):
        self._lock = threading.Lock()
        self._conn = None
        try:
            from jeepney.io.blocking import open_dbus_connection  # noqa: F401
        except Exception as exc:
            log.write(f"Media controls unavailable, pausing will fall back to lowering: {exc!r}")

    def _connection(self):
        from jeepney.io.blocking import open_dbus_connection
        if self._conn is None:
            self._conn = open_dbus_connection(bus="SESSION")
        return self._conn

    def _call(self, msg):
        from jeepney import DBusErrorResponse
        conn = self._connection()
        reply = conn.send_and_get_reply(msg, timeout=3)
        if isinstance(reply, DBusErrorResponse):
            raise RuntimeError(reply)
        return reply.body

    def _find(self, player: str):
        from jeepney import DBusAddress, new_method_call
        bus = DBusAddress("/org/freedesktop/DBus", bus_name="org.freedesktop.DBus",
                          interface="org.freedesktop.DBus")
        names = self._call(new_method_call(bus, "ListNames"))[0]
        return match_player(player, names)

    def _status(self, name):
        from jeepney import DBusAddress, new_method_call
        props = DBusAddress(PATH, bus_name=name, interface="org.freedesktop.DBus.Properties")
        body = self._call(new_method_call(props, "Get", "ss", (PLAYER, "PlaybackStatus")))
        return str(body[0][1]).lower()   # 'playing', 'paused' or 'stopped'

    def _do(self, player, method, need_status):
        from jeepney import DBusAddress, new_method_call
        with self._lock:
            try:
                name = self._find(player)
                if name is None:
                    log.write(f"{player} has no MPRIS media controls; can't {method.lower()} it.")
                    return False
                if need_status and self._status(name) != need_status:
                    return False
                self._call(new_method_call(DBusAddress(PATH, bus_name=name, interface=PLAYER), method))
                return True
            except Exception as exc:
                log.write(f"Media control call for {player} failed: {exc!r}")
                self._conn = None
                return False

    def pause(self, player: str) -> bool:
        return self._do(player, "Pause", "playing")

    def play(self, player: str) -> bool:
        # Smart resume: only press play if it's still paused where we left it.
        return self._do(player, "Play", "paused")

    def status(self, player: str):
        with self._lock:
            try:
                name = self._find(player)
                return self._status(name) if name else None
            except Exception as exc:
                log.write(f"Media status check for {player} failed: {exc!r}")
                self._conn = None
                return None
