"""Settings, stored as one small JSON file in the current user's AppData folder.

Nothing else is written to disk, apart from a small log file next to it, and (only if
you turn on "Start with Windows") one value under the current user's Run key.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import threading
import time
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from datetime import time as dtime

APP_NAME = "SpotifyDucker"

MAX_VOLUME = 1.53    # Linux mixers go up to about 153%; Windows stops at 1.0

# What to do to the music when some other app makes sound.
DEFAULT = "default"   # use the main setting (fade or pause)
FADE = "fade"
PAUSE = "pause"
IGNORE = "ignore"
ACTIONS = (DEFAULT, FADE, PAUSE, IGNORE)
ACTION_LABELS = {
    DEFAULT: "Use main setting",
    FADE: "Lower music",
    PAUSE: "Pause music",
    IGNORE: "Ignore (never affects music)",
}

# Folder names that mean "this program is a game", matched against the game's .exe path.
DEFAULT_GAME_FOLDERS = [
    r"\steamapps\common",
    r"\Epic Games",
    r"\GOG Galaxy\Games",
    r"\GOG Games",
    r"\XboxGames",
    r"\EA Games",
    r"\Electronic Arts",
    r"\Ubisoft Game Launcher\games",
    r"\Riot Games",
    r"\Battle.net",
    r"\Blizzard Entertainment",
    r"\itch\apps",
    r"\Amazon Games\Library",
]


def app_folder() -> str:
    """Windows: %APPDATA%\\SpotifyDucker. Linux: ~/.config/SpotifyDucker.
    macOS: ~/Library/Application Support/SpotifyDucker."""
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~/Library/Application Support"), APP_NAME)
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, APP_NAME)


def settings_path() -> str:
    return os.path.join(app_folder(), "settings.json")


def normalize_name(name: str) -> str:
    """'C:\\Games\\foo.EXE' -> 'foo'. Apps are matched by process name, case-insensitively."""
    name = (name or "").strip().strip('"')
    name = os.path.basename(name.replace("/", "\\").split("\\")[-1])
    if name.lower().endswith(".exe") or (sys.platform == "darwin" and name.lower().endswith(".app")):
        name = name[:-4]
    return name.strip()


def parse_hhmm(text: str) -> dtime | None:
    try:
        return datetime.strptime(text.strip(), "%H:%M").time()
    except (ValueError, AttributeError):
        return None


@dataclass
class AppRule:
    app: str                      # process name without .exe, e.g. "chrome"
    action: str = DEFAULT         # one of ACTIONS
    level: int | None = None   # music volume % while this app plays (fade only); None = main setting
    path: str = ""                # the .exe you picked, if any (display only)


@dataclass
class Settings:
    enabled: bool = True
    mode: str = FADE                    # main setting: FADE or PAUSE
    duck_level: int = 20                # music volume (% of normal) while lowered
    fade_out_ms: int = 600
    fade_in_ms: int = 1500
    restore_delay_s: float = 3.0        # other audio must be quiet this long before music returns
    min_sound_ms: int = 500             # sounds shorter than this are ignored (dings, clicks)
    threshold_pct: float = 1.0          # level (% of full scale) that counts as "making sound"
    ignore_system_sounds: bool = True

    music_players: list = field(default_factory=lambda: [
        "Spotify", "AppleMusic", "iTunes", "YouTube Music"])
    rules: list = field(default_factory=list)          # list[AppRule]

    # Games group
    games_action: str = FADE            # guess: games lower the music a little rather than stop it
    games_level: int = 60
    games_auto_detect: bool = True      # treat programs in game library folders as games
    games: list = field(default_factory=list)          # extra games you added by hand
    games_excluded: list = field(default_factory=list) # programs that are never treated as games
    game_folders: list = field(default_factory=lambda: list(DEFAULT_GAME_FOLDERS))

    # Off switches
    snooze_until: str | None = None  # ISO local time
    quiet_hours_enabled: bool = False
    quiet_start: str = "22:00"
    quiet_end: str = "07:00"
    hotkey_enabled: bool = True
    hotkey: str = "ctrl+alt+m"

    setup_done: bool = False            # first-run setup finished
    ui_style: str = "modern"            # "modern" or "classic" windows
    linux_strict_meter: bool = False    # Linux: don't use PulseAudio's peak meter, only stream state

    # Music volumes before a duck, so they can be put back after a crash.
    pending_restore: dict = field(default_factory=dict)
    # Players that closed (or whose headphones were unplugged) while lowered: the system remembers them
    # too quiet, so they get their volume back when they return. {"device", "player", "original", "lowered"}
    owed_volumes: list = field(default_factory=list)

    # ---- helpers -------------------------------------------------------
    def clamp(self) -> Settings:
        """Fix every field on its own. A wrong value (say "20" or null where a number belongs, from a
        hand-edited file) only resets that one field, never the whole file."""
        defaults = Settings()
        for f in fields(self):
            v, dv = getattr(self, f.name), getattr(defaults, f.name)
            if isinstance(dv, bool):
                ok = isinstance(v, bool)
            elif isinstance(dv, (int, float)):
                ok = True   # converted by _num below
            elif dv is None:
                ok = v is None or isinstance(v, str)
            else:
                ok = isinstance(v, type(dv))
            if not ok:
                setattr(self, f.name, dv)
        self.mode = self.mode if self.mode in (FADE, PAUSE) else FADE
        self.duck_level = _num(self.duck_level, defaults.duck_level, 0, 100)
        self.games_level = _num(self.games_level, defaults.games_level, 0, 100)
        self.fade_out_ms = _num(self.fade_out_ms, defaults.fade_out_ms, 0, 10000)
        self.fade_in_ms = _num(self.fade_in_ms, defaults.fade_in_ms, 0, 10000)
        self.restore_delay_s = _num(self.restore_delay_s, defaults.restore_delay_s, 0, 120, float)
        self.min_sound_ms = _num(self.min_sound_ms, defaults.min_sound_ms, 0, 10000)
        self.threshold_pct = _num(self.threshold_pct, defaults.threshold_pct, 0.05, 50, float)
        self.games_action = self.games_action if self.games_action in ACTIONS else FADE
        self.music_players = _clean_names(self.music_players)
        self.games = _clean_names(self.games)
        self.games_excluded = _clean_names(self.games_excluded)
        self.game_folders = [str(f).strip() for f in self.game_folders if f is not None and str(f).strip()]
        rules = {}
        for r in self.rules:
            if isinstance(r, dict):
                try:
                    r = AppRule(**{k: v for k, v in r.items() if k in AppRule.__dataclass_fields__})
                except TypeError:   # e.g. no "app"
                    continue
            if not isinstance(r, AppRule) or not isinstance(r.app, str):
                continue
            r.app = normalize_name(r.app)
            if not r.app:
                continue
            if r.action not in ACTIONS:
                r.action = DEFAULT
            if r.level is not None:
                r.level = _num(r.level, None, 0, 100)
            if not isinstance(r.path, str):
                r.path = ""
            rules[r.app.lower()] = r
        self.rules = list(rules.values())
        if parse_hhmm(self.quiet_start) is None:
            self.quiet_start = "22:00"
        if parse_hhmm(self.quiet_end) is None:
            self.quiet_end = "07:00"
        if self.ui_style not in ("modern", "classic"):
            self.ui_style = "modern"
        self.pending_restore = {str(k): v for k, v in self.pending_restore.items() if _is_volume(v)}
        self.owed_volumes = [
            r for r in self.owed_volumes
            if isinstance(r, dict) and isinstance(r.get("device"), str) and isinstance(r.get("player"), str)
            and _is_volume(r.get("original")) and (r.get("lowered") is None or _is_volume(r.get("lowered")))][-20:]
        return self

    def rule_for(self, app: str) -> AppRule | None:
        low = app.lower()
        for r in self.rules:
            if r.app.lower() == low:
                return r
        return None

    def is_music_player(self, app: str) -> bool:
        squash = lambda x: x.lower().replace(" ", "").replace("-", "").replace("_", "")
        low = squash(app)
        return any(squash(m) == low for m in self.music_players)

    def is_game(self, app: str, exe_path: str = "") -> bool:
        low = app.lower()
        if any(g.lower() == low for g in self.games_excluded):
            return False
        if any(g.lower() == low for g in self.games):
            return True
        if self.games_auto_detect and exe_path:
            p = exe_path.lower().replace("/", "\\")   # Linux paths too, e.g. ~/.steam/.../steamapps/common
            return any(f.lower() in p for f in self.game_folders)
        return False

    def snoozed(self, now: datetime) -> datetime | None:
        if not self.snooze_until:
            return None
        try:
            until = datetime.fromisoformat(self.snooze_until)
            if until.tzinfo is not None:   # from a hand-edited or imported file: ours has no time zone
                until = until.astimezone().replace(tzinfo=None)
        except (ValueError, OverflowError, OSError):
            return None
        return until if until > now else None

    def in_quiet_hours(self, now: datetime) -> bool:
        if not self.quiet_hours_enabled:
            return False
        start, end = parse_hhmm(self.quiet_start), parse_hhmm(self.quiet_end)
        if start is None or end is None or start == end:
            return False
        t = now.time()
        return (start <= t < end) if start < end else (t >= start or t < end)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_dict(cls, data: dict) -> Settings:
        if not isinstance(data, dict):
            raise ValueError("settings file isn't a JSON object")
        known = {f.name for f in fields(cls)}
        s = cls(**{k: v for k, v in data.items() if k in known})
        return s.clamp()


def _num(v, default, lo, hi, kind=int):
    """A number between lo and hi, or the default if v isn't a number at all."""
    try:
        if isinstance(v, bool) or v is None:
            raise TypeError(v)
        x = float(v)
        if x != x:   # NaN
            raise ValueError(v)
    except (TypeError, ValueError, OverflowError):
        return default
    return kind(min(hi, max(lo, x)))


def _is_volume(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= MAX_VOLUME


def _clean_names(names) -> list:
    out, seen = [], set()
    for n in names or []:
        n = normalize_name(str(n))
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out


# Notes the engine keeps in the settings file. Windows and imports never overwrite them.
ENGINE_FIELDS = ("pending_restore", "owed_volumes")


class SettingsStore:
    """Thread-safe holder. The engine reads `current`; the UI saves a whole new copy."""

    def __init__(self, path: str | None = None):
        self.path = path or settings_path()
        self._lock = threading.Lock()
        self.read_only = False   # set while uninstalling: nothing is written to disk any more
        self.hold_saves = False  # the file exists but couldn't be opened: never overwrite it with defaults
        self.on_error = None     # called with a message when settings can't be saved (the app shows it once)
        self._error_shown = False
        self.current = self._load()

    LOAD_TRIES = 5
    LOAD_RETRY_S = 0.4

    def _load(self) -> Settings:
        for attempt in range(self.LOAD_TRIES):
            try:
                with open(self.path, encoding="utf-8-sig") as f:   # -sig: Notepad may add a BOM
                    text = f.read()
                break
            except FileNotFoundError:
                return Settings()
            except OSError as exc:   # locked for a moment (antivirus, backup, sync): not damaged, try again
                if attempt == self.LOAD_TRIES - 1:
                    from . import log
                    self.hold_saves = True
                    log.write(f"Couldn't open settings, using defaults until the app restarts; your settings "
                              f"file is left untouched: {exc!r}")
                    return Settings()
                time.sleep(self.LOAD_RETRY_S)
        try:
            return Settings.from_dict(json.loads(text))
        except Exception as exc:  # damaged contents: keep a copy, use defaults, don't crash
            from . import log
            bad = self.path + ".bad"
            try:
                shutil.copy2(self.path, bad)
                log.write(f"Could not read settings, using defaults (your old file is saved as {bad}): {exc!r}")
            except OSError as copy_exc:
                log.write(f"Could not read settings, using defaults: {exc!r} (backup failed: {copy_exc!r})")
            return Settings()

    def copy(self) -> Settings:
        with self._lock:
            return copy.deepcopy(self.current)

    def replace(self, new: Settings) -> None:
        new.clamp()
        with self._lock:
            # Never let the settings window wipe out crash-recovery data the engine wrote.
            for name in ENGINE_FIELDS:
                setattr(new, name, copy.deepcopy(getattr(self.current, name)))
            self.current = new
            self._save_locked()

    def save_changes(self, new: Settings, base: Settings, always=()) -> None:
        """Save only what a window changed. `base` is the copy it started from; anything it didn't touch
        keeps its current value, so a change made meanwhile (tray menu, hotkey, Quick levels) isn't undone.
        Fields named in `always` are saved even if they look unchanged."""
        new.clamp()
        with self._lock:
            s = copy.deepcopy(self.current)
            for f in fields(Settings):
                if f.name in ENGINE_FIELDS:
                    continue
                if f.name in always or getattr(new, f.name) != getattr(base, f.name):
                    setattr(s, f.name, copy.deepcopy(getattr(new, f.name)))
            self.current = s.clamp()
            self._save_locked()

    def update(self, fn) -> None:
        """Apply fn(settings) to a copy, then save it."""
        with self._lock:
            s = copy.deepcopy(self.current)
            fn(s)
            s.clamp()
            self.current = s
            self._save_locked()

    SAVE_TRIES = 3
    SAVE_RETRY_S = 0.2

    def _save_locked(self) -> None:
        if self.read_only:
            return
        if self.hold_saves:
            self._report("Spotify Ducker couldn't open its settings file when it started, so it's using the "
                         "default settings and won't save changes until you restart it. Your saved settings "
                         "are untouched.")
            return
        for attempt in range(self.SAVE_TRIES):
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                tmp = self.path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(self.current.to_json())
                    f.flush()
                    os.fsync(f.fileno())   # on disk before it replaces the old file (power cuts)
                os.replace(tmp, self.path)
                self._error_shown = False   # working again: report the next problem too
                return
            except Exception as exc:   # often just locked for a moment (antivirus, backup, sync)
                if isinstance(exc, OSError) and attempt < self.SAVE_TRIES - 1:
                    time.sleep(self.SAVE_RETRY_S)
                    continue
                from . import log
                log.write(f"Could not save settings: {exc!r}")
                self._report(f"Spotify Ducker couldn't save your settings ({getattr(exc, 'strerror', None) or exc}). "
                             f"Your latest changes may be lost when it closes.\n\n{self.path}")

    def _report(self, text: str) -> None:
        """Tell the user once (until a save works again), not on every save."""
        if self._error_shown or self.on_error is None:
            return
        self._error_shown = True
        try:
            self.on_error(text)
        except Exception as exc:
            from . import log
            log.write(f"Couldn't report a settings problem: {exc!r}")
