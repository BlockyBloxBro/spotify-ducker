"""Simulated-audio tests for the decision logic. Run: python -m pytest tests"""
import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["APPDATA"] = tempfile.mkdtemp()

from ducker.engine import ENGAGED, IDLE, OFF, OVERRIDE, Engine
from ducker.settings import FADE, IGNORE, PAUSE, AppRule, SettingsStore


class FakeSession:
    def __init__(self, name, peak=0.0, volume=1.0, exe_path="", is_system=False):
        self.name, self.level, self.volume = name, peak, volume
        self.exe_path, self.is_system, self.key = exe_path, is_system, name + "#1"

    def peak(self):
        return self.level

    def get_volume(self):
        return self.volume

    def set_volume(self, v):
        self.volume = v
        return True


class FakeBackend:
    def __init__(self, *sessions):
        self.sessions = list(sessions)

    def list_sessions(self):
        return list(self.sessions)


class FakeMedia:
    def __init__(self, works=True):
        self.works, self.calls = works, []

    def pause(self, n):
        self.calls.append(("pause", n))
        return self.works

    def play(self, n):
        self.calls.append(("play", n))
        return self.works


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(mode=FADE, media=None, **kw):
    store = SettingsStore(os.path.join(tempfile.mkdtemp(), "s.json"))
    s = store.copy()
    s.mode = mode
    for k, v in kw.items():
        setattr(s, k, v)
    store.replace(s)
    spotify = FakeSession("Spotify", peak=0.3, volume=0.8)
    chrome = FakeSession("chrome", peak=0.0)
    clock = Clock()
    eng = Engine(store, FakeBackend(spotify, chrome), media or FakeMedia(), clock=clock,
                 wall=lambda: datetime(2026, 12, 4, 12, 0))
    return eng, clock, spotify, chrome, store


def run(eng, clock, seconds):
    end = clock.t + seconds
    while clock.t < end:
        eng.tick()
        clock.t += 0.05


def test_fade_and_restore():
    eng, clock, spotify, chrome, _ = make()
    run(eng, clock, 1)
    assert eng.state == IDLE
    chrome.level = 0.2
    run(eng, clock, 2)
    assert eng.state == ENGAGED
    assert abs(spotify.volume - 0.8 * 0.2) < 0.01
    chrome.level = 0.0
    run(eng, clock, 6)
    assert eng.state == IDLE
    assert abs(spotify.volume - 0.8) < 0.001


def test_short_ding_ignored():
    eng, clock, spotify, chrome, _ = make()
    chrome.level = 0.5
    run(eng, clock, 0.25)
    chrome.level = 0.0
    run(eng, clock, 2)
    assert eng.state == IDLE and spotify.volume == 0.8


def test_pause_mode():
    media = FakeMedia()
    eng, clock, spotify, chrome, _ = make(mode=PAUSE, media=media)
    run(eng, clock, 1)
    chrome.level = 0.2
    run(eng, clock, 1.5)
    spotify.level = 0.0  # Spotify went quiet because we paused it
    run(eng, clock, 1)
    assert ("pause", "Spotify") in media.calls and eng.state == ENGAGED
    assert spotify.volume == 0.8
    chrome.level = 0.0
    run(eng, clock, 5)
    assert media.calls[-1] == ("play", "Spotify") and eng.state == IDLE


def test_pause_falls_back_to_fade():
    eng, clock, spotify, chrome, _ = make(mode=PAUSE, media=FakeMedia(works=False))
    chrome.level = 0.2
    run(eng, clock, 2)
    assert eng.state == ENGAGED and spotify.volume < 0.2


def test_rule_ignore_and_game_level():
    eng, clock, spotify, chrome, store = make()
    store.update(lambda s: s.rules.append(AppRule(app="chrome", action=IGNORE)))
    chrome.level = 0.2
    run(eng, clock, 2)
    assert eng.state == IDLE
    game = FakeSession("eldenring", peak=0.3, exe_path=r"C:\Steam\steamapps\common\ELDEN RING\eldenring.exe")
    eng.backend.sessions.append(game)
    run(eng, clock, 3)
    assert eng.state == ENGAGED and abs(spotify.volume - 0.8 * 0.6) < 0.01


def test_user_volume_change_wins():
    eng, clock, spotify, chrome, _ = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    spotify.volume = 0.5  # user drags Spotify's slider
    run(eng, clock, 1)
    assert eng.state == OVERRIDE and spotify.volume == 0.5
    chrome.level = 0.0
    run(eng, clock, 5)
    assert eng.state == IDLE and spotify.volume == 0.5


def test_turning_off_restores():
    eng, clock, spotify, chrome, store = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    store.update(lambda s: setattr(s, "enabled", False))
    run(eng, clock, 3)
    assert eng.state == OFF and abs(spotify.volume - 0.8) < 0.001


def test_crash_recovery():
    eng, clock, spotify, chrome, store = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    assert store.current.pending_restore == {"|Spotify": 0.8}
    # "crash": new engine, Spotify left at the lowered volume
    chrome.level = 0.0
    eng2 = Engine(store, FakeBackend(spotify, chrome), FakeMedia(), clock=clock,
                  wall=lambda: datetime(2026, 12, 4, 12, 0))
    run(eng2, clock, 1)
    assert abs(spotify.volume - 0.8) < 0.001 and store.current.pending_restore == {}
    assert store.current.owed_volumes == []


def test_call_during_video_upgrades_to_pause():
    media = FakeMedia()
    eng, clock, spotify, chrome, store = make(media=media)
    store.update(lambda s: s.rules.append(AppRule(app="ms-teams", action=PAUSE)))
    chrome.level = 0.2
    run(eng, clock, 2)
    assert spotify.volume < 0.2
    teams = FakeSession("ms-teams", peak=0.3)
    eng.backend.sessions.append(teams)
    run(eng, clock, 2)
    assert ("pause", "Spotify") in media.calls
    assert abs(spotify.volume - 0.8) < 0.001  # volume put back while paused
    chrome.level = teams.level = 0.0
    spotify.level = 0.0
    run(eng, clock, 5)
    assert media.calls[-1] == ("play", "Spotify") and eng.state == IDLE


def test_game_then_video_uses_lowest_level_then_back_to_game_level():
    eng, clock, spotify, chrome, _ = make()
    game = FakeSession("game", peak=0.3, exe_path=r"D:\SteamLibrary\steamapps\common\Game\game.exe")
    eng.backend.sessions.append(game)
    run(eng, clock, 2)
    assert abs(spotify.volume - 0.8 * 0.6) < 0.01
    chrome.level = 0.2
    run(eng, clock, 2)
    assert abs(spotify.volume - 0.8 * 0.2) < 0.01
    chrome.level = 0.0
    run(eng, clock, 6)
    assert eng.state == ENGAGED and abs(spotify.volume - 0.8 * 0.6) < 0.01
    game.level = 0.0
    run(eng, clock, 6)
    assert eng.state == IDLE and abs(spotify.volume - 0.8) < 0.001


def test_games_ignored_when_chosen():
    eng, clock, spotify, chrome, store = make()
    store.update(lambda s: setattr(s, "games_action", IGNORE))
    eng.backend.sessions.append(FakeSession("game", peak=0.3, exe_path=r"C:\XboxGames\Game\game.exe"))
    run(eng, clock, 3)
    assert eng.state == IDLE and spotify.volume == 0.8


def test_quiet_hours_keep_it_off():
    eng, clock, spotify, chrome, store = make(quiet_hours_enabled=True, quiet_start="11:00", quiet_end="13:00")
    chrome.level = 0.2
    run(eng, clock, 3)
    assert eng.state == OFF and spotify.volume == 0.8


def test_smart_resume_user_played_then_paused():
    class StatusMedia(FakeMedia):
        def __init__(self):
            super().__init__()
            self.st = "paused"

        def status(self, n):
            return self.st

    media = StatusMedia()
    eng, clock, spotify, chrome, _ = make(mode=PAUSE, media=media)
    run(eng, clock, 1)
    chrome.level = 0.2
    run(eng, clock, 1.5)
    spotify.level = 0.0
    run(eng, clock, 1)
    media.st = "playing"   # user pressed play during the video...
    run(eng, clock, 1.5)
    media.st = "paused"    # ...then paused it again themselves
    chrome.level = 0.0
    run(eng, clock, 5)
    assert ("play", "Spotify") not in media.calls


def run30(eng, clock, seconds):
    end = clock.t + seconds
    while clock.t < end:
        eng.tick()
        clock.t += 1 / 30


def test_thirty_per_second_short_sounds_still_ignored():
    eng, clock, spotify, chrome, _ = make()
    chrome.level = 0.5
    run30(eng, clock, 0.4)      # shorter than the 0.5 s filter
    chrome.level = 0.0
    run30(eng, clock, 2)
    assert eng.state == IDLE and spotify.volume == 0.8
    chrome.level = 0.5
    run30(eng, clock, 0.7)      # longer than the filter
    assert eng.state == ENGAGED


class VolumeAwareSession(FakeSession):
    """Like Windows: peak() is after the app's volume, raw_peak() before it."""

    def raw_peak(self):
        return self.level

    def peak(self):
        return self.level * self.volume


def test_lowered_music_still_counts_as_playing_and_meter_follows_volume():
    eng, clock, _, chrome, _ = make(mode=FADE, duck_level=1)
    spotify = VolumeAwareSession("Spotify", peak=0.5, volume=1.0)
    eng.backend.sessions[0] = spotify
    run(eng, clock, 1)
    chrome.level = 0.5
    run(eng, clock, 2)
    assert eng.state == ENGAGED and spotify.volume <= 0.02
    row = [r for r in eng.snapshot if r.name == "Spotify"][0]
    assert row.peak < 0.02                      # the meter shows how quiet it now is
    assert "Spotify" in [n for n, t in eng._heard.items() if clock.t - t < 0.5]  # still "playing"


def test_meter_uses_speaker_level_when_music_plays_alone():
    eng, clock, spotify, chrome, _ = make(mode=FADE)
    eng.backend.output_level = lambda: 0.05        # in-app slider turned down: speakers are quiet
    run(eng, clock, 1)
    row = [r for r in eng.snapshot if r.name == "Spotify"][0]
    assert abs(row.peak - 0.05) < 1e-9
    chrome.level = 0.5                             # something else plays: can't tell apart, use app meter
    run(eng, clock, 0.2)
    row = [r for r in eng.snapshot if r.name == "Spotify"][0]
    assert abs(row.peak - 0.3) < 1e-9
