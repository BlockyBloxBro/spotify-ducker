"""Settings, stored as one small JSON file in the current user's AppData folder.

Nothing else is written to disk, apart from a small log file next to it, and (only if
you turn on "Start with Windows") one value under the current user's Run key.
"""
from __future__ import annotations

import copy
import json
import os
import threading
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, time as dtime
from typing import Optional

APP_NAME = "SpotifyDucker"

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
    """Windows: %APPDATA%\\SpotifyDucker. Linux: ~/.config/SpotifyDucker."""
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, APP_NAME)


def settings_path() -> str:
    return os.path.join(app_folder(), "settings.json")


def normalize_name(name: str) -> str:
    """'C:\\Games\\foo.EXE' -> 'foo'. Apps are matched by process name, case-insensitively."""
    name = (name or "").strip().strip('"')
    name = os.path.basename(name.replace("/", "\\").split("\\")[-1])
    if name.lower().endswith(".exe"):
        name = name[:-4]
    return name.strip()


def parse_hhmm(text: str) -> Optional[dtime]:
    try:
        return datetime.strptime(text.strip(), "%H:%M").time()
    except (ValueError, AttributeError):
        return None


@dataclass
class AppRule:
    app: str                      # process name without .exe, e.g. "chrome"
    action: str = DEFAULT         # one of ACTIONS
    level: Optional[int] = None   # music volume % while this app plays (fade only); None = main setting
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
    snooze_until: Optional[str] = None  # ISO local time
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

    # ---- helpers -------------------------------------------------------
    def clamp(self) -> "Settings":
        self.mode = self.mode if self.mode in (FADE, PAUSE) else FADE
        self.duck_level = int(min(100, max(0, self.duck_level)))
        self.games_level = int(min(100, max(0, self.games_level)))
        self.fade_out_ms = int(min(10000, max(0, self.fade_out_ms)))
        self.fade_in_ms = int(min(10000, max(0, self.fade_in_ms)))
        self.restore_delay_s = float(min(120, max(0, self.restore_delay_s)))
        self.min_sound_ms = int(min(10000, max(0, self.min_sound_ms)))
        self.threshold_pct = float(min(50, max(0.05, self.threshold_pct)))
        self.games_action = self.games_action if self.games_action in ACTIONS else FADE
        self.music_players = _clean_names(self.music_players)
        self.games = _clean_names(self.games)
        self.games_excluded = _clean_names(self.games_excluded)
        self.game_folders = [f.strip() for f in self.game_folders if str(f).strip()]
        rules = {}
        for r in self.rules:
            if isinstance(r, dict):
                r = AppRule(**{k: v for k, v in r.items() if k in AppRule.__dataclass_fields__})
            r.app = normalize_name(r.app)
            if not r.app:
                continue
            if r.action not in ACTIONS:
                r.action = DEFAULT
            if r.level is not None:
                r.level = int(min(100, max(0, r.level)))
            rules[r.app.lower()] = r
        self.rules = list(rules.values())
        if parse_hhmm(self.quiet_start) is None:
            self.quiet_start = "22:00"
        if parse_hhmm(self.quiet_end) is None:
            self.quiet_end = "07:00"
        if self.ui_style not in ("modern", "classic"):
            self.ui_style = "modern"
        if not isinstance(self.pending_restore, dict):
            self.pending_restore = {}
        return self

    def rule_for(self, app: str) -> Optional[AppRule]:
        low = app.lower()
        for r in self.rules:
            if r.app.lower() == low:
                return r
        return None

    def is_music_player(self, app: str) -> bool:
        squash = lambda x: x.lower().replace(" ", "").replace("-", "").replace("_", "")  # noqa: E731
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

    def snoozed(self, now: datetime) -> Optional[datetime]:
        if not self.snooze_until:
            return None
        try:
            until = datetime.fromisoformat(self.snooze_until)
        except ValueError:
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
    def from_dict(cls, data: dict) -> "Settings":
        known = {f.name for f in fields(cls)}
        s = cls(**{k: v for k, v in data.items() if k in known})
        return s.clamp()


def _clean_names(names) -> list:
    out, seen = [], set()
    for n in names or []:
        n = normalize_name(str(n))
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out


class SettingsStore:
    """Thread-safe holder. The engine reads `current`; the UI saves a whole new copy."""

    def __init__(self, path: Optional[str] = None):
        self.path = path or settings_path()
        self._lock = threading.Lock()
        self.current = self._load()

    def _load(self) -> Settings:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return Settings.from_dict(json.load(f))
        except FileNotFoundError:
            return Settings()
        except Exception as exc:  # corrupt file: keep defaults, don't crash
            from . import log
            log.write(f"Could not read settings, using defaults: {exc}")
            return Settings()

    def copy(self) -> Settings:
        with self._lock:
            return copy.deepcopy(self.current)

    def replace(self, new: Settings) -> None:
        new.clamp()
        with self._lock:
            # Never let the settings window wipe out crash-recovery data the engine wrote.
            new.pending_restore = dict(self.current.pending_restore)
            self.current = new
            self._save_locked()

    def update(self, fn) -> None:
        """Apply fn(settings) to a copy, then save it."""
        with self._lock:
            s = copy.deepcopy(self.current)
            fn(s)
            s.clamp()
            self.current = s
            self._save_locked()

    def _save_locked(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(self.current.to_json())
            os.replace(tmp, self.path)
        except Exception as exc:
            from . import log
            log.write(f"Could not save settings: {exc}")
