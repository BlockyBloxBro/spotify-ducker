"""Linux mixer access through PulseAudio (also works on PipeWire via pipewire-pulse).

What this touches, and nothing more:
  * the list of app playback streams ("sink inputs"), the same list pavucontrol shows
  * each stream's loudness, through PulseAudio's built-in PEAK meter: the server sends only one
    peak number per stream, 25 times a second (the same meter pavucontrol draws). Audio itself is
    never received, stored or saved, and microphones are never opened.
    In Strict mode (Settings) even the meter is skipped: an app counts as "playing" whenever its
    stream is running, which is less precise but reads no levels at all.
  * the volume of music players' streams, to lower and restore it.
"""
from __future__ import annotations

import os
import time

import pulsectl
from pulsectl import _pulsectl as c

from .. import log
from ..settings import MAX_VOLUME

PEAK_RATE = 25
METER_ID = "io.github.blockybloxbro.SpotifyDucker.meter"   # marks our own meter streams
RECONNECT_S = 5.0        # how often to try again after the sound server goes away
VOLUME_CACHE_S = 0.015   # one PulseAudio volume read per stream per check, not two or three


SYSTEM_ROLES = ("event", "a11y")   # notification and alert sounds, screen reader


def _is_system_sound(proplist) -> bool:
    """Linux has no "system sounds" session like Windows. Desktop event sounds (notifications, the
    bell) are tagged with media.role=event, and screen readers with a11y."""
    return proplist.get("media.role") in SYSTEM_ROLES


def scale_channels(values: list[float], v: float) -> list[float]:
    """New per-channel volumes averaging v, keeping the stream's left/right balance."""
    if not values:
        return [v]
    now = sum(values) / len(values)
    if now <= 1e-6:
        return [v] * len(values)
    return [max(0.0, min(MAX_VOLUME, x * v / now)) for x in values]


class Session:
    def __init__(self, backend, index, key, name, exe_path, corked, is_system=False):
        self._b, self.index, self.key = backend, index, key
        self.name, self.exe_path, self.is_system = name, exe_path, is_system
        self.corked = corked
        self._vol, self._vol_at = None, -1.0

    def peak(self) -> float:
        if self._b.strict:
            return 0.0 if self.corked else 1.0
        return self._b.read_peak(self.index)

    def raw_peak(self) -> float:
        """Loudness before this stream's own volume. PulseAudio's meter already includes the
        volume (on a cubic scale), so undo that; the engine uses this to tell whether a music
        player is still playing while we have lowered it."""
        value = self.peak()
        if self._b.strict or value <= 0.0:
            return value
        v = self.get_volume()
        gain = (v ** 3) if v else 0.0
        return min(1.0, value / gain) if gain > 1e-4 else value

    def debug(self) -> dict:
        return {"stream": self.index, "corked": self.corked, "shown": self.peak(),
                "raw": self.raw_peak(), "volume": self.get_volume()}

    def get_volume(self):
        now = time.monotonic()
        if self._vol is not None and now - self._vol_at < VOLUME_CACHE_S:
            return self._vol
        try:
            si = self._b.pulse.sink_input_info(self.index)
            self._vol, self._vol_at = float(si.volume.value_flat), now
            return self._vol
        except Exception:   # the stream just ended
            self._vol = None
            return None

    def set_volume(self, v: float) -> bool:
        try:
            v = max(0.0, min(MAX_VOLUME, float(v)))   # streams may be set above 100%
            si = self._b.pulse.sink_input_info(self.index)
            values = scale_channels(list(si.volume.values), v)
            self._b.pulse.volume_set(si, pulsectl.PulseVolumeInfo(values))
            self._vol, self._vol_at = sum(values) / len(values), time.monotonic()
            return True
        except Exception:   # the stream just ended; the engine stops on the next refresh
            return False


class AudioBackend:
    """Use on one thread only (the engine thread)."""

    def __init__(self, strict_getter=lambda: False):
        self._strict_getter = strict_getter
        self.pulse = pulsectl.Pulse("spotify-ducker")
        self._streams: dict[int, object] = {}   # sink input index -> pa_stream (peak meter)
        self._peaks: dict[int, float] = {}
        self._callbacks = {}                     # keep ctypes callbacks alive
        self._meter_sink: dict[int, int] = {}    # sink input index -> the sink its meter listens to
        self._down = False                       # the sound server went away; trying to reconnect
        self._retry_at = 0.0
        # The peak meter needs two private pulsectl internals (pinned in requirements.txt). If a
        # pulsectl upgrade removes them, fall back to Strict mode (stream state only) instead of crashing.
        self._meters_ok = hasattr(self.pulse, "_ctx") and hasattr(self.pulse, "_pulse_poll")
        if not self._meters_ok:
            log.write("This pulsectl version has no peak-meter support; using Strict mode (stream state only).")

    @property
    def strict(self) -> bool:
        return bool(self._strict_getter()) or not self._meters_ok

    # ---------------------------------------------------------- meters
    def _open_meter(self, si) -> None:
        try:
            monitor = self.pulse.sink_info(si.sink).monitor_source
        except Exception:
            return
        idx = si.index
        ss = c.PA_SAMPLE_SPEC(format=c.PA_SAMPLE_FLOAT32NE, rate=PEAK_RATE, channels=1)
        props = c.pa.proplist_from_string(f"application.id={METER_ID}")
        s = c.pa.stream_new_with_proplist(self.pulse._ctx, "peak meter", c.byref(ss), None, props)
        c.pa.proplist_free(props)

        @c.PA_STREAM_REQUEST_CB_T
        def read_cb(stream, nbytes, userdata):
            buff, bs = c.c_void_p(), c.c_int(nbytes)
            c.pa.stream_peek(stream, buff, c.byref(bs))
            try:
                if buff and bs.value >= 4:
                    n = bs.value // 4
                    vals = c.cast(buff, c.POINTER(c.c_float))
                    self._peaks[idx] = (max(vals[i] for i in range(n)), time.monotonic())
            finally:
                if bs.value:
                    c.pa.stream_drop(stream)

        c.pa.stream_set_monitor_stream(s, idx)
        c.pa.stream_set_read_callback(s, read_cb, None)
        try:
            c.pa.stream_connect_record(
                s, str(monitor).encode("utf-8"), c.PA_BUFFER_ATTR(fragsize=4, maxlength=2 ** 32 - 1),
                c.PA_STREAM_DONT_MOVE | c.PA_STREAM_PEAK_DETECT | c.PA_STREAM_ADJUST_LATENCY
                | c.PA_STREAM_DONT_INHIBIT_AUTO_SUSPEND)
        except c.pa.CallError:
            c.pa.stream_unref(s)
            return
        self._streams[idx] = s
        self._callbacks[idx] = read_cb
        self._meter_sink[idx] = si.sink

    def _close_meter(self, idx) -> None:
        s = self._streams.pop(idx, None)
        self._peaks.pop(idx, None)
        self._meter_sink.pop(idx, None)
        if s is not None:
            try:
                c.pa.stream_disconnect(s)
            except Exception as exc:
                log.write(f"Closing a peak meter failed: {exc!r}")
            c.pa.stream_unref(s)
        self._callbacks.pop(idx, None)   # only now: the stream must never call a freed callback

    def pump(self) -> None:
        """Let PulseAudio deliver queued meter readings (called every engine tick)."""
        if self._streams:
            try:
                self.pulse._pulse_poll(0.005)
            except Exception:
                pass

    def read_peak(self, idx) -> float:
        # Readings arrive 25 times a second; hold each one briefly so 30 checks a second never see gaps.
        value, at = self._peaks.get(idx, (0.0, 0.0))
        return min(1.0, value) if time.monotonic() - at < 0.12 else 0.0

    # -------------------------------------------------------- sessions
    def list_sessions(self) -> list:
        out = []
        try:
            inputs = self.pulse.sink_input_list()
        except Exception as exc:
            if not self._down:       # say it once, not every second
                self._down = True
                log.write(f"Couldn't read PulseAudio streams, reconnecting: {exc!r}")
            self._reconnect()
            return out
        if self._down:
            self._down = False
            log.write("Connected to the sound server again.")
        live = set()
        for si in inputs:
            p = si.proplist
            if p.get("application.id") in (METER_ID, "org.PulseAudio.pavucontrol"):
                continue
            name = p.get("application.process.binary") or p.get("application.name") or f"stream {si.index}"
            exe = ""
            pid = p.get("application.process.id")
            if pid and pid.isdigit():
                try:
                    exe = os.readlink(f"/proc/{pid}/exe")   # only for apps already playing; used for game detection
                except OSError:
                    exe = ""
            live.add(si.index)
            if si.index in self._streams and self._meter_sink.get(si.index) != si.sink:
                # Moved to other speakers or headphones: the meter listened to the old ones and went quiet.
                self._close_meter(si.index)
            if not self.strict and si.index not in self._streams:
                self._open_meter(si)
            out.append(Session(self, si.index, f"pa|{si.index}", name, exe, bool(si.corked), _is_system_sound(p)))
        for idx in [i for i in self._streams if i not in live or self.strict]:
            self._close_meter(idx)
        return out

    def _reconnect(self) -> None:
        """PulseAudio or PipeWire restarted: a pulsectl connection doesn't come back by itself, so open a
        new one. The streams are read on the next refresh."""
        now = time.monotonic()
        if now < self._retry_at:
            return
        self._retry_at = now + RECONNECT_S
        try:
            new = pulsectl.Pulse("spotify-ducker")
        except Exception:            # still down; list_sessions already logged it
            return
        for idx in list(self._streams):   # they belong to the old connection
            self._close_meter(idx)
        old, self.pulse = self.pulse, new
        try:
            old.close()
        except Exception as exc:
            log.write(f"Closing the old sound server connection failed: {exc!r}")

    def close(self) -> None:
        for idx in list(self._streams):
            self._close_meter(idx)
        self.pulse.close()
