"""The decision logic: when to lower or pause the music, and when to bring it back.

This file has no Windows code in it, so it can be tested with fake audio sessions
(see tests/test_engine.py). The Windows parts live in audio.py and media.py.

A "session" (from audio.py) must provide:
    key, name, exe_path, is_system, peak(), get_volume(), set_volume(v)
    (optional) raw_peak(): loudness before the app's own volume, if the system reports that
    (optional) device: which output device it plays on, if the system keeps a volume per device
A "media" object must provide:
    pause(player_name) -> bool, play(player_name) -> bool
    (optional) status(player_name) -> "playing" / "paused" / None
    (optional) submit(kind, player_name) -> concurrent.futures.Future, to run those calls off the
               engine thread (see media_worker.py). Without it the calls are made directly.
"""
from __future__ import annotations

import concurrent.futures
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from . import log
from .settings import DEFAULT, FADE, IGNORE, PAUSE, Settings, SettingsStore

IDLE, ENGAGED, OVERRIDE, OFF = "idle", "engaged", "override", "off"


@dataclass
class _Activity:
    first: float              # start of the current burst of sound
    last: float               # last time this app was above the threshold
    action: str
    level: int
    qualified: bool = False   # played long enough to count (not a short ding)


@dataclass
class _MediaCall:
    kind: str                 # "pause", "play" or "status"
    player: str
    ctx: str                  # why: "engage", "upgrade", "release", "undo" or "status"
    fut: concurrent.futures.Future
    t0: float
    late: bool = False        # gave up waiting; still watched in case a pause lands late
    retry: bool = False       # a play sent again because the first one never ran


@dataclass
class _Owed:
    original: float           # the player's own volume
    lowered: float | None     # what we had turned it down to; None after a crash (could be mid-fade)

    def fits(self, v: float, same: float) -> bool:
        """Is v the volume we left it at (so not one you chose)?"""
        if self.lowered is None:
            return v < self.original - 0.01
        return self.original - self.lowered > 0.01 and abs(v - self.lowered) <= same


@dataclass
class SnapshotRow:
    name: str
    peak: float
    role: str                 # "Music player", "Game", "Rule: ...", "Other app", "Ignored"
    exe_path: str


class Engine:
    TICK_S = 1 / 30        # loop and fade rate: 30 times a second
    EVAL_S = 1 / 30        # how often levels are checked: 30 times a second
    REFRESH_S = 1.0        # how often the list of audio sessions is re-read
    GAP_HOLD_S = 0.35      # short gaps (between words) don't count as silence
    MUSIC_HOLD_S = 2.0     # music counts as playing if heard in the last 2 s
    PAUSE_GRACE_S = 2.5    # ignore the music's tail right after pausing it
    MEDIA_TIMEOUT_S = 3.5  # stop waiting for a play/pause answer after this
    MEDIA_LATE_S = 60      # stop watching for a late answer after this
    SAME_VOLUME = 0.02     # volumes this close count as the same

    def __init__(
        self,
        store: SettingsStore,
        backend,
        media,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], datetime] = datetime.now,
        on_change: Callable[[Engine], None] | None = None,
    ):
        self.store = store
        self.backend = backend
        self.media = media
        self.clock = clock
        self.wall = wall
        self.on_change = on_change

        self.state = IDLE
        self.status = "Starting..."
        self.snapshot: list[SnapshotRow] = []

        self._sessions: list = []
        self._last_refresh = -1e9
        self._last_eval = -1e9
        self._apps: dict[str, _Activity] = {}
        self._heard: dict[str, float] = {}
        self._paused: dict[str, float] = {}
        self._tried_pause: set[str] = set()
        self._yours: set[str] = set()          # players you started again yourself while paused (smart resume)
        self._inflight: list[_MediaCall] = []   # media calls running in the background
        self._want_level: float | None = None

        self._ducked: set[str] = set()          # music players whose volume we control
        self._originals: dict[str, float] = {}  # session key -> volume before ducking
        self._last_set: dict[str, float] = {}
        self._released: set[str] = set()        # sessions the user changed by hand
        self._owner: dict[str, tuple[str, str]] = {}   # session key -> (output device, player name)
        self._lost: set[str] = set()            # lowered players whose session went away; may come back
        # Players that went away while lowered, so the system remembers them too quiet.
        self._owed: dict[tuple[str, str], _Owed] = {
            (r["device"], r["player"]): _Owed(r["original"], r["lowered"]) for r in store.current.owed_volumes}
        self._factor = 1.0
        self._target = 1.0
        self._fade: tuple | None = None      # (from, to, t0, duration)
        self._reason: list[str] = []
        self._quiet_hold: set[str] | None = None   # sounds that were already playing when quiet hours began

        self._last_status_check = -1e9
        self._pending_saved: dict = {}
        self._recover_from_crash(store.current.pending_restore)
        self._dbg_request: float | None = None   # set by the settings window ("Copy debug info")
        self._dbg: dict | None = None
        self.debug_result: str | None = None

    # ------------------------------------------------------------------ loop
    def run(self, stop: threading.Event) -> None:
        # Paced against a fixed schedule with time.sleep: on Windows, Event.wait() rounds up to the
        # 15.6 ms system tick (1/30 s became about 47 ms, so only ~21 checks a second), while
        # time.sleep uses a high-resolution timer (Python 3.11+). Time spent working counts too.
        next_at = time.monotonic()
        while not stop.is_set():
            try:
                self.tick()
            except Exception as exc:  # keep running whatever happens
                log.write(f"Engine error: {exc!r}\n{traceback.format_exc(limit=8)}")
                self._last_refresh = -1e9
            next_at += self.TICK_S
            delay = next_at - time.monotonic()
            if delay < -self.TICK_S:      # fell far behind (PC asleep, busy): start fresh
                next_at = time.monotonic()
            elif delay > 0:
                time.sleep(delay)
        self.shutdown()

    def tick(self) -> None:
        now = self.clock()
        pump = getattr(self.backend, "pump", None)
        if pump is not None:
            pump()
        if now - self._last_refresh >= self.REFRESH_S:
            self._sessions = self.backend.list_sessions()
            self._last_refresh = now
            self._note_lost_sessions()
            self._settle_owed()
            for n in [n for n, t in self._heard.items() if now - t > 60]:
                del self._heard[n]
        if now - self._last_eval >= self.EVAL_S - 0.005:
            self._last_eval = now
            self._evaluate(now)
            self._debug_sample(now)
        self._apply_fade(now)

    def _estimate_alone(self, rows: list, thr: float) -> None:
        """Display only. Some players (Spotify) apply their in-app volume slider where the per-app
        meter can't see it. When a music player is the only thing making sound, the speakers'
        overall meter IS that player, so show that instead. Ducking never uses this."""
        out_fn = getattr(self.backend, "output_level", None)
        if out_fn is None:
            return
        loud = [i for i, r in enumerate(rows) if r.peak > thr]
        if len(loud) != 1 or rows[loud[0]].role != "Music player":
            return
        out = out_fn()
        if isinstance(out, float):
            r = rows[loud[0]]
            rows[loud[0]] = SnapshotRow(r.name, min(r.peak, out), r.role, r.exe_path)

    # ------------------------------------------------------------ debug info
    def request_debug(self, seconds: float = 4.0) -> None:
        """Called from the UI thread. The engine thread records raw readings for a few seconds;
        the text then appears in debug_result. Nothing leaves the PC."""
        self.debug_result = None
        self._dbg_request = seconds

    def _debug_sample(self, now: float) -> None:
        if self._dbg_request is not None:
            self._dbg = {"t0": now, "until": now + self._dbg_request, "evals": 0, "rows": {}, "refreshes": 0,
                         "sessions": set()}
            self._dbg_request = None
        d = self._dbg
        if d is None:
            return
        d["evals"] += 1
        out_fn = getattr(self.backend, "debug_output_level", None)
        if out_fn is not None:
            v = out_fn()
            if isinstance(v, float):
                d.setdefault("out", []).append(v)
            else:
                d["out_err"] = v
        # A timeline of the loudest music player, 4 readings a second, to see the slider move.
        if d["evals"] % max(1, int(round(1 / (4 * self.EVAL_S)))) == 0:
            music = [x for x in self._sessions if self.store.current.is_music_player(x.name)]
            if music:
                try:
                    top = max(music, key=lambda x: getattr(x, "raw_peak", x.peak)())
                    raw = getattr(top, "raw_peak", top.peak)()
                    outs = d.get("out", [])
                    d.setdefault("timeline", []).append(
                        f"{now - d['t0']:4.1f}s {top.name} raw={raw:.2f} app={top.peak():.2f} vol={top.get_volume() or 0:.2f}"
                        + "".join(f" shown={r.peak:.2f}" for r in self.snapshot if r.name == top.name)[:12]
                        + (f" speakers={max(outs[-8:]):.2f}" if outs else ""))
                except Exception as exc:
                    d.setdefault("timeline", []).append(f"{now - d['t0']:4.1f}s reading failed: {exc!r}")
        for sess in self._sessions:
            fn = getattr(sess, "debug", None)
            try:
                info = fn() if fn else {"shown": sess.peak(), "volume": sess.get_volume()}
            except Exception as exc:
                info = {"error": repr(exc)}
            d["sessions"].add(sess.key)
            row = d["rows"].setdefault(sess.key, {"name": sess.name, "first": info, "last": info, "max": {}, "min": {}})
            row["last"] = info
            for k in ("raw", "shown", "volume"):
                v = info.get(k)
                if isinstance(v, float):
                    row["max"][k] = max(v, row["max"].get(k, v))
                    row["min"][k] = min(v, row["min"].get(k, v))
        if now >= d["until"]:
            self._dbg = None
            self.debug_result = self._debug_text(d, now)

    def _debug_text(self, d: dict, now: float) -> str:
        import platform
        import sys as _sys

        from .version import __version__
        secs = max(0.001, now - d["t0"])
        s = self.store.current
        lines = [f"Spotify Ducker {__version__} on {platform.platform()} (packaged: {bool(getattr(_sys, 'frozen', False))})",
                 f"Checks per second: {d['evals'] / secs:.1f}   state: {self.state}   mode: {s.mode}",
                 f"Music players: {', '.join(s.music_players)}",
                 f"Audio sessions seen: {len(d['sessions'])}", ""]

        def fmt(v):
            return f"{v:.3f}" if isinstance(v, float) else str(v)
        for _key, r in sorted(d["rows"].items(), key=lambda kv: kv[1]["name"].lower()):
            last = r["last"]
            extra = "  ".join(f"{k}={fmt(v)}" for k, v in last.items() if k not in ("raw", "shown", "volume"))
            rng = "  ".join(f"{k} {fmt(r['min'][k])}..{fmt(r['max'][k])}" for k in ("raw", "shown", "volume")
                            if k in r["max"])
            errs = "  ".join(f"{k}={v}" for k, v in last.items() if isinstance(v, str) and v.startswith("error"))
            lines.append(f"{r['name']}: {rng}  {extra}" + (f"  {errs}" if errs and errs not in extra else ""))
        if d.get("out"):
            lines.append(f"Speakers overall level: {min(d['out']):.3f}..{max(d['out']):.3f}")
        if d.get("out_err"):
            lines.append(f"Speakers overall level: {d['out_err']}")
        if d.get("timeline"):
            lines += ["", "Music player over time:"] + d["timeline"]
        return "\n".join(lines)

    # --------------------------------------------------------------- helpers
    def _classify(self, sess, s: Settings):
        """Returns (role label, action, level %)."""
        name = sess.name
        if s.is_music_player(name):
            return "Music player", None, None
        if sess.is_system and s.ignore_system_sounds:
            return "Ignored (system sounds)", IGNORE, None
        rule = s.rule_for(name)
        if rule is not None:
            action, level, role = rule.action, rule.level, "Rule"
        elif s.is_game(name, sess.exe_path):
            action, level, role = s.games_action, s.games_level, "Game"
        else:
            action, level, role = DEFAULT, None, "Other app"
        if action == DEFAULT:
            action = s.mode
        if level is None:
            level = s.duck_level
        if action == IGNORE:
            role += " (ignored)"
        elif action == PAUSE:
            role += " (pauses music)"
        else:
            role += f" (lowers music to {level}%)"
        return role, action, level

    def is_on(self, s: Settings) -> bool:
        now = self.wall()
        return s.enabled and s.snoozed(now) is None and not s.in_quiet_hours(now)

    def _on_now(self, s: Settings) -> bool:
        """Like is_on, except that quiet hours starting while the music is lowered or paused wait for
        the sounds that were already playing (say a call) to stop first, so the music doesn't come
        back at full volume in the middle of them. Turning it off or snoozing still acts at once."""
        if self.is_on(s):
            self._quiet_hold = None
            return True
        now = self.wall()
        quiet_only = s.enabled and s.snoozed(now) is None and s.in_quiet_hours(now)
        if not quiet_only or self.state != ENGAGED:
            self._quiet_hold = None
            return False
        if self._quiet_hold is None:
            self._quiet_hold = set(self._reason)
            if self._quiet_hold:
                log.write("Quiet hours started; the music comes back once the current sound stops.")
        self._quiet_hold &= set(self._reason)
        return bool(self._quiet_hold)

    def _player_sessions(self, name: str):
        low = name.lower()
        return [x for x in self._sessions if x.name.lower() == low]

    # -------------------------------------------------------------- decide
    def _evaluate(self, now: float) -> None:
        s = self.store.current
        thr = s.threshold_pct / 100.0
        rows: list[SnapshotRow] = []
        sounding: dict[str, tuple] = {}

        for sess in self._sessions:
            role, action, level = self._classify(sess, s)
            peak = sess.peak()   # how loud it really is (after the app's own volume)
            rows.append(SnapshotRow(sess.name, peak, role, sess.exe_path))
            if action is None:  # music player: "is it playing?" ignores how far we lowered it
                raw = getattr(sess, "raw_peak", None)
                if (raw() if raw else peak) > thr:
                    self._heard[sess.name] = now
                continue
            if action == IGNORE or peak <= thr:
                continue
            prev = sounding.get(sess.name)
            if prev is None or (action == PAUSE and prev[0] != PAUSE):
                sounding[sess.name] = (action, level)
        self._estimate_alone(rows, thr)
        self.snapshot = rows

        min_s = s.min_sound_ms / 1000.0
        for name, (action, level) in sounding.items():
            act = self._apps.get(name)
            if act is None or (not act.qualified and now - act.last > self.GAP_HOLD_S):
                act = _Activity(first=now, last=now, action=action, level=level)
                self._apps[name] = act
            act.last, act.action, act.level = now, action, level
            if not act.qualified and now - act.first >= min_s:
                act.qualified = True
                log.write(f"{name} is playing sound ({action}).")
        for name in list(self._apps):
            act = self._apps[name]
            # Even "bring music back after 0 s" waits out the gaps between words, or the music pumps.
            limit = max(s.restore_delay_s, self.GAP_HOLD_S) if act.qualified else self.GAP_HOLD_S
            if now - act.last > limit:
                del self._apps[name]

        qualified = [(n, a) for n, a in self._apps.items() if a.qualified]
        want_pause = any(a.action == PAUSE for _, a in qualified)
        fade_levels = [a.level for _, a in qualified if a.action == FADE]
        if want_pause:   # a player that can't be paused is lowered instead, never less than for a call
            fade_levels.append(s.duck_level)
        want_level = (min(fade_levels) / 100.0) if fade_levels else None
        self._reason = sorted(n for n, _ in qualified)

        self._want_level = want_level
        self._poll_media(now)

        if not self._on_now(s):
            if self.state == ENGAGED:
                self._release(now, s)
            elif self.state == OVERRIDE:
                self._end_override()
            self.state = OFF
            self._set_status(s)
            return
        if self.state == OFF:
            self.state = IDLE

        playing = [n for n, t in self._heard.items()
                   if now - t <= self.MUSIC_HOLD_S and n not in self._paused
                   and s.is_music_player(n)]   # one you just removed from the list isn't ours any more

        if self.state == IDLE:
            if qualified and playing:
                self._engage(now, s, playing, want_pause, want_level)
        elif self.state == ENGAGED:
            self._check_user_resumed(now)
            if self._drop_unlisted(now, s):
                self.state = IDLE              # nothing of ours left: start fresh next check
            elif not qualified:
                self._release(now, s)
                self.state = IDLE
            else:
                if want_pause:
                    self._upgrade_to_pause(now, s)
                elif self._paused and want_level is not None:
                    self._downgrade_to_lower(now)
                self._handle_new_players(now, playing, want_pause)
                if self._ducked and want_level is not None and abs(want_level - self._target) > 1e-6:
                    self._start_fade(now, want_level, s.fade_out_ms if want_level < self._target else s.fade_in_ms)
                if (not self._paused and not self._originals and not self._pending_pauses()
                        and not (self._lost & self._ducked)):   # a closed player isn't you taking over
                    self._ducked.clear()
                    self._fade = None
                    self._save_pending()
                    self.state = OVERRIDE
                    log.write("You took over the music; waiting for the other audio to stop.")
        elif self.state == OVERRIDE:
            if not qualified:
                self._end_override()
                self.state = IDLE

        self._set_status(s)

    def _check_user_resumed(self, now) -> None:
        """Smart resume: if you start (or stop and start) the music yourself, we never touch play/pause again."""
        check_media = now - self._last_status_check >= 1.0
        if check_media:
            self._last_status_check = now
        asking = {c.player for c in self._inflight if c.kind == "status"}
        for n, t0 in list(self._paused.items()):
            by_ear = now - t0 > self.PAUSE_GRACE_S and self._heard.get(n, -1e9) > t0 + self.PAUSE_GRACE_S
            if by_ear:
                self._user_resumed(n)
            elif check_media and now - t0 > 0.5 and n not in asking:
                self._media("status", n, "status", now)   # answer arrives in a later tick

    def _user_resumed(self, n: str) -> None:
        if self._paused.pop(n, None) is not None:
            self._yours.add(n)
            log.write(f"You started {n} yourself; it won't be paused or resumed again until the other audio stops.")

    def _drop_unlisted(self, now, s) -> bool:
        """You removed a music player from the list while we had it lowered or paused: give it back
        (otherwise its own sound would count as other audio and keep it lowered). Returns True when
        nothing of ours is left."""
        gone = [n for n in self._ducked | set(self._paused) if not s.is_music_player(n)]
        if not gone:
            return False
        for n in gone:
            for sess in self._player_sessions(n):
                orig = self._originals.pop(sess.key, None)
                self._last_set.pop(sess.key, None)
                self._owner.pop(sess.key, None)
                self._released.discard(sess.key)
                if orig is not None:
                    sess.set_volume(orig)
            self._ducked.discard(n)
            self._lost.discard(n)
            if self._paused.pop(n, None) is not None:
                self._media("play", n, "release", now)
            log.write(f"{n} is no longer a music player; put it back as it was.")
        self._save_pending()
        return not (self._ducked or self._paused or self._pending_pauses())

    def _handle_new_players(self, now, playing, want_pause) -> None:
        """A music player that starts while the music is already lowered or paused gets the same."""
        busy = self._ducked | self._tried_pause | self._yours | self._pending_pauses()
        new = [n for n in playing if n not in busy]
        if not new:
            return
        if want_pause:
            for n in new:
                self._tried_pause.add(n)
                self._media("pause", n, "engage", now)   # falls back to lowering if it fails
        else:
            self._duck(new, now)

    def _engage(self, now, s, playing, want_pause, want_level) -> None:
        self._tried_pause = set()
        self._yours = set()
        self._want_level = want_level
        self.state = ENGAGED
        if want_pause:
            for n in playing:
                self._tried_pause.add(n)
                self._media("pause", n, "engage", now)   # falls back to lowering if it fails
        else:
            self._duck(list(playing), now)
        if not (self._paused or self._ducked or self._pending_pauses()):
            self.state = IDLE

    def _duck(self, names, now) -> None:
        s = self.store.current
        level = self._want_level if self._want_level is not None else s.duck_level / 100.0
        if not self._ducked:        # nothing is lowered yet, so fade down from full volume
            self._factor, self._fade = 1.0, None
        self._ducked.update(names)
        self._capture_originals()
        self._save_pending()
        self._start_fade(now, level, s.fade_out_ms)
        log.write(f"Lowering {', '.join(names)} to {round(level * 100)}% for {', '.join(self._reason)}.")

    def _upgrade_to_pause(self, now, s) -> None:
        for n in list(self._ducked):
            if n in self._tried_pause:
                continue
            if now - self._heard.get(n, -1e9) > self.MUSIC_HOLD_S:
                continue
            self._tried_pause.add(n)
            self._media("pause", n, "upgrade", now)

    def _downgrade_to_lower(self, now) -> None:
        """Whatever paused the music (say a call) has stopped, but something that only lowers it (say a
        game) is still going: bring the music back, lowered."""
        names = list(self._paused)
        self._paused.clear()
        self._tried_pause.difference_update(names)   # another call may pause it again
        if not self._ducked:                         # already low when it starts again, not a fade from full
            self._factor = self._target = self._want_level if self._want_level is not None else 1.0
            self._fade = None
        self._ducked.update(names)
        self._capture_originals()
        captured = {name for _, name in self._owner.values()}
        self._lost.update(n for n in names if n not in captured)   # no session until it plays again
        self._apply_fade(now)                        # turn it down before pressing play
        self._save_pending()
        for n in names:
            self._media("play", n, "downgrade", now)

    def _release(self, now, s) -> None:
        for n in list(self._paused):
            self._media("play", n, "release", now)
        self._paused.clear()
        self._tried_pause.clear()
        self._yours.clear()
        if self._ducked:
            self._start_fade(now, 1.0, s.fade_in_ms)
            log.write("Other audio stopped; bringing the music back up.")

    def _end_override(self) -> None:
        """You took over the music, and that sound is done: start clean, so the next one is handled."""
        self._released.clear()
        self._originals.clear()
        self._last_set.clear()
        self._owner.clear()
        self._lost.clear()
        self._fade = None
        self._factor = self._target = 1.0

    # ------------------------------------------------- media (play/pause)
    def _media(self, kind: str, player: str, ctx: str, now: float, retry: bool = False) -> None:
        """Start a play/pause/status call. With a background media worker the engine keeps
        ticking (fades included) and handles the answer in _poll_media."""
        submit = getattr(self.media, "submit", None)
        fut: concurrent.futures.Future
        if submit is not None:
            try:
                fut = submit(kind, player)
            except Exception as exc:
                fut = concurrent.futures.Future()
                fut.set_exception(exc)
        else:   # a plain, synchronous media object
            fut = concurrent.futures.Future()
            try:
                fn = getattr(self.media, kind, None)
                fut.set_result(fn(player) if fn else None)
            except Exception as exc:
                fut.set_exception(exc)
        call = _MediaCall(kind, player, ctx, fut, now, retry=retry)
        if fut.done():
            self._media_done(call, now)
        else:
            self._inflight.append(call)

    def _pending_pauses(self) -> set:
        return {c.player for c in self._inflight if c.kind == "pause" and not c.late}

    def _poll_media(self, now: float) -> None:
        calls, self._inflight = self._inflight, []
        for call in calls:
            if call.fut.done():
                self._media_done(call, now)
            elif call.late:
                if now - call.t0 < self.MEDIA_LATE_S:
                    self._inflight.append(call)
            elif now - call.t0 > self.MEDIA_TIMEOUT_S:
                log.write(f"{call.player} didn't answer a {call.kind} request in time; carrying on without it.")
                call.late = True
                self._inflight.append(call)
                if call.kind == "pause":
                    self._pause_failed(call, now)
                elif call.kind == "play":
                    self._retry_play(call, now)
            else:
                self._inflight.append(call)

    def _media_done(self, call: _MediaCall, now: float) -> None:
        n = call.player
        try:
            result = call.fut.result(timeout=0)
        except BaseException as exc:   # failed, or cancelled after a stuck worker was replaced
            if call.kind != "status":
                log.write(f"Media control call ({call.kind} {n}) failed: {exc!r}")
            result = None
        if (call.kind == "play" and not call.late and call.fut.cancelled()
                and self._retry_play(call, now)):   # dropped when a stuck worker was replaced
            return
        if call.late:
            if call.kind == "pause" and result:
                log.write(f"{n} paused late, after it had been lowered instead; resuming it.")
                self._media("play", n, "undo", now)
            return
        if call.kind == "status":
            if result == "playing" and n in self._paused and call.t0 - self._paused[n] > 0.5:
                self._user_resumed(n)
        elif call.kind == "play":
            if call.ctx in ("release", "downgrade"):
                log.write(f"Resumed {n}." if result else f"Couldn't resume {n}.")
        elif not result:
            self._pause_failed(call, now)
        elif self.state != ENGAGED:
            # The other audio stopped (or you turned the app off) before the pause went through.
            log.write(f"{n} paused after the other audio had already stopped; resuming it.")
            self._media("play", n, "undo", now)
        else:
            self._paused[n] = now
            if call.ctx == "upgrade":
                for sess in self._player_sessions(n):
                    orig = self._originals.pop(sess.key, None)
                    self._last_set.pop(sess.key, None)
                    self._owner.pop(sess.key, None)
                    if orig is not None:
                        sess.set_volume(orig)
                self._ducked.discard(n)
                self._lost.discard(n)
                self._save_pending()
                log.write(f"Paused {n} (a call or other pause-app started).")
            else:
                log.write(f"Paused {n} for {', '.join(self._reason)}.")

    def _retry_play(self, call: _MediaCall, now: float) -> bool:
        """A play that hung, or was queued behind a call that hung, never reached the player, so the
        music would stay paused. Send it once more (a stuck worker is replaced first), unless the music
        has since been paused again or is about to be."""
        n = call.player
        if call.retry or n in self._paused or n in self._pending_pauses():
            return False
        log.write(f"Asking {n} to play again.")
        self._media("play", n, call.ctx, now, retry=True)
        return True

    def _pause_failed(self, call: _MediaCall, now: float) -> None:
        # Also when it is still listed as lowered because it was fading back up: _duck turns it down again.
        if call.ctx == "engage" and self.state == ENGAGED:
            log.write(f"Couldn't pause {call.player}; lowering it instead.")
            self._duck([call.player], now)
        # A failed upgrade simply leaves the music lowered.

    # ---------------------------------------------------------------- fade
    def _start_fade(self, now, to, ms) -> None:
        self._target = to
        if ms <= 0:
            self._factor, self._fade = to, None
        else:
            self._fade = (self._factor, to, now, ms / 1000.0)

    def _capture_originals(self) -> None:
        for sess in self._sessions:
            if sess.name in self._ducked and sess.key not in self._originals and sess.key not in self._released:
                v = sess.get_volume()
                if v is not None:
                    self._remember_original(sess, v)

    @staticmethod
    def _owner_of(sess) -> tuple[str, str]:
        return getattr(sess, "device", ""), sess.name

    def _remember_original(self, sess, v: float) -> None:
        """Note the volume to go back to. Normally that's the volume it has now. But the system remembers
        an app's volume, so a session that comes back at the level WE set goes back to its real volume
        instead (otherwise it would be lowered again and again)."""
        owner = self._owner_of(sess)
        owed = self._take_owed(owner)
        known = [owed] if owed is not None else []
        known += [o for (_, name), o in self._owed.items() if name == sess.name]   # moved from another device
        known += [_Owed(self._originals[k], self._last_set[k]) for k, (_, name) in self._owner.items()
                  if name == sess.name and k in self._originals and k in self._last_set]
        original = v
        for o in known:
            if o.fits(v, self.SAME_VOLUME):
                original = o.original
                self._last_set[sess.key] = v
                break
        self._originals[sess.key] = original
        self._owner[sess.key] = owner
        self._lost.discard(sess.name)
        if owed is not None:
            self._save_owed()

    def _apply_fade(self, now) -> None:
        if self._fade is not None:
            f0, f1, t0, dur = self._fade
            t = min(1.0, (now - t0) / dur) if dur > 0 else 1.0
            eased = t * t * (3 - 2 * t)
            self._factor = f0 + (f1 - f0) * eased
            if t >= 1.0:
                self._factor, self._fade = f1, None
        if not self._ducked:
            return

        for sess in self._sessions:
            if sess.name not in self._ducked or sess.key in self._released:
                continue
            v = sess.get_volume()
            if v is None:
                continue
            if sess.key not in self._originals:
                self._remember_original(sess, v)
                self._save_pending()   # it came back while lowered: keep crash recovery up to date
            last = self._last_set.get(sess.key)
            if last is not None and abs(v - last) > self.SAME_VOLUME:
                log.write(f"You changed {sess.name}'s volume; leaving it where you put it.")
                self._released.add(sess.key)
                self._originals.pop(sess.key, None)
                self._last_set.pop(sess.key, None)
                self._owner.pop(sess.key, None)
                continue
            want = self._originals[sess.key] * self._factor
            if last is None or abs(want - last) > 0.0005:
                if sess.set_volume(want):
                    got = sess.get_volume()   # the system may have rounded or capped it; that's not you
                    self._last_set[sess.key] = want if got is None else got

        if self._fade is None and self._factor >= 0.9999 and self.state != ENGAGED:
            self._finish_restore()

    def _finish_restore(self) -> None:
        live = {x.key: x for x in self._sessions}
        owed_before = dict(self._owed)
        for key, orig in list(self._originals.items()):
            sess = live.get(key)
            if sess is None or not sess.set_volume(orig):
                self._owe(key)       # it just went away: put it back when it returns
        self._ducked.clear()
        self._originals.clear()
        self._last_set.clear()
        self._released.clear()
        self._owner.clear()
        self._lost.clear()
        self._factor = self._target = 1.0
        self._save_pending()
        if self._owed != owed_before:
            self._save_owed()

    # --------------------------------------- players that went away lowered
    def _note_lost_sessions(self) -> None:
        """A music player closed, or its headphones were unplugged, while we had it lowered. The system
        remembers an app's volume, so it would come back quiet. Remember what we owe it."""
        live = {x.key for x in self._sessions}
        lost = [k for k in self._originals if k not in live]
        for key in lost:
            name = self._owner.get(key, ("", ""))[1]
            if name in self._ducked:
                self._lost.add(name)
            self._owe(key)
        if lost:
            self._save_pending()
            self._save_owed()

    def _owe(self, key: str) -> None:
        original, lowered = self._originals.pop(key), self._last_set.pop(key, None)
        owner = self._owner.pop(key, None)
        if owner is not None and lowered is not None and original - lowered > 0.01:
            self._owed[owner] = _Owed(original, lowered)

    def _settle_owed(self) -> None:
        """A player we owe is back. If it's still at the level we left it, give it its volume back; if
        not, someone has already changed it, so leave it alone. (While it should be lowered,
        _remember_original handles it instead.)"""
        settled = False
        for sess in self._sessions if self._owed else ():
            key = self._owed_key(self._owner_of(sess))
            if key is None or sess.name in self._ducked:
                continue
            owed = self._owed[key]
            v = sess.get_volume()
            if v is None:
                continue
            if owed.fits(v, self.SAME_VOLUME):
                if not sess.set_volume(owed.original):
                    continue
                log.write(f"{sess.name} is back; put its volume back to {round(owed.original * 100)}%.")
            del self._owed[key]
            settled = True
        if settled:
            self._save_owed()

    def _owed_key(self, owner: tuple[str, str]) -> tuple[str, str] | None:
        """The entry owed to this player on this device. One saved without a device (older versions)
        applies to the player on any device."""
        if owner in self._owed:
            return owner
        anywhere = ("", owner[1])
        return anywhere if anywhere in self._owed else None

    def _take_owed(self, owner: tuple[str, str]) -> _Owed | None:
        key = self._owed_key(owner)
        return self._owed.pop(key) if key is not None else None

    def _save_owed(self) -> None:
        rows = [{"device": device, "player": name, "original": round(o.original, 4),
                 "lowered": None if o.lowered is None else round(o.lowered, 4)}
                for (device, name), o in self._owed.items()]
        self.store.update(lambda st: setattr(st, "owed_volumes", rows))

    # ---------------------------------------------------- crash recovery
    # While music is lowered, its own volume is saved in pending_restore ("device|player" -> volume).
    # A clean exit empties it; if the app crashed (or Windows shut down) it is still there at the next
    # start. Those players are then owed their volume, however long they take to come back.
    def _save_pending(self) -> None:
        pending = {}
        for sess in self._sessions:
            orig = self._originals.get(sess.key)
            if orig is not None:
                device, name = self._owner.get(sess.key, self._owner_of(sess))
                pending.setdefault(f"{device}|{name}", round(orig, 4))
        if pending != self._pending_saved:
            self._pending_saved = pending
            self.store.update(lambda st: setattr(st, "pending_restore", dict(pending)))

    def _recover_from_crash(self, pending: dict) -> None:
        if not pending:
            return
        for key, original in pending.items():
            device, _, name = key.rpartition("|")   # older versions saved just the player's name
            # Lowered to an unknown level (it may have crashed mid-fade): anything below its own volume.
            self._owed.setdefault((device, name), _Owed(original, None))
        log.write("The app didn't close normally while music was lowered; it will be put back when it plays.")
        self.store.update(lambda st: setattr(st, "pending_restore", {}))
        self._save_owed()

    # -------------------------------------------------------------- status
    def _set_status(self, s: Settings) -> None:
        now = self.wall()
        reason = ", ".join(self._reason) or "other audio"
        if self.state == OFF:
            until = s.snoozed(now)
            if not s.enabled:
                text = "Off"
            elif until is not None:
                text = f"Snoozed until {until:%I:%M %p}".replace(" 0", " ")
            else:
                text = f"Quiet hours until {s.quiet_end}"
        elif self.state == ENGAGED:
            parts = []
            if self._paused:
                parts.append("Paused " + ", ".join(sorted(self._paused)))
            if self._ducked:
                parts.append(f"Lowered {', '.join(sorted(self._ducked))} to {round(self._target * 100)}%")
            pausing = sorted(self._pending_pauses() - set(self._paused) - self._ducked)
            if pausing:
                parts.append("Pausing " + ", ".join(pausing))
            text = " and ".join(parts) + f" for {reason}"
        elif self.state == OVERRIDE:
            text = f"You took over; waiting for {reason} to stop"
        else:
            playing = [n for n, t in self._heard.items() if self.clock() - t <= self.MUSIC_HOLD_S]
            text = "Watching" + (f" ({', '.join(sorted(playing))} playing)" if playing else "")
        if text != self.status:
            self.status = text
            if self.on_change:
                try:
                    self.on_change(self)
                except Exception as exc:
                    log.write(f"Status update failed: {exc!r}")

    # ------------------------------------------------------------ shutdown
    def shutdown(self) -> None:
        """Put everything back right away (used when quitting)."""
        try:
            if self._ducked:   # instant, so before the play calls below, which can take seconds
                self._finish_restore()
            for call in self._inflight:   # a pause that is still on its way: wait briefly, then undo it
                if call.kind == "pause":
                    try:
                        if call.fut.result(timeout=1.0):
                            self._paused[call.player] = 0.0
                    except Exception as exc:
                        log.write(f"Pending pause of {call.player} didn't finish: {exc!r}")
            self._inflight.clear()
            for n in list(self._paused):
                self.media.play(n)
            self._paused.clear()
        except Exception as exc:
            log.write(f"Shutdown restore failed: {exc!r}")
