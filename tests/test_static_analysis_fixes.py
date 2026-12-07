"""Regression tests for the findings of the 0.6.1 static analysis report."""
import importlib
import json
import os
import sys
import types
from datetime import datetime

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_engine import FakeBackend, FakeMedia, FakeSession, make, run

from ducker import settings as settings_mod
from ducker import uninstall
from ducker.engine import ENGAGED, Engine
from ducker.settings import PAUSE, AppRule, Settings, SettingsStore


def _restart(store, clock, *sessions):
    return Engine(SettingsStore(store.path), FakeBackend(*sessions), FakeMedia(), clock=clock,
                  wall=lambda: datetime(2026, 12, 4, 12, 0))


def _crash_while_lowered(**kw):
    eng, clock, spotify, chrome, store = make(**kw)
    chrome.level = 0.2
    run(eng, clock, 2)
    assert spotify.volume < 0.5
    return clock, spotify, store       # the app dies here; Spotify keeps its lowered volume


# ------------------------------------------------------------- 1. crash recovery has no time limit
def test_player_opened_long_after_a_crash_gets_its_volume_back():
    clock, spotify, store = _crash_while_lowered()
    backend = FakeBackend()             # Spotify isn't open when the app starts again
    again = Engine(SettingsStore(store.path), backend, FakeMedia(), clock=clock,
                   wall=lambda: datetime(2026, 12, 4, 12, 0))
    run(again, clock, 120)              # two minutes later...
    backend.sessions = [spotify]        # ...you open Spotify
    run(again, clock, 2)
    assert abs(spotify.volume - 0.8) < 0.001
    assert again.store.current.owed_volumes == [] and again.store.current.pending_restore == {}


def test_crash_mid_fade_is_recovered():
    clock, spotify, store = _crash_while_lowered()
    spotify.volume = 0.5                # somewhere between the lowered and the normal volume
    again = _restart(store, clock, spotify)
    run(again, clock, 2)
    assert abs(spotify.volume - 0.8) < 0.001


def test_every_output_device_is_recovered():
    eng, clock, spotify, chrome, store = make()
    spotify.device, spotify.key = "speakers", "speakers|Spotify"
    phones = FakeSession("Spotify", peak=0.3, volume=0.6)
    phones.device, phones.key = "headphones", "headphones|Spotify"
    eng.backend.sessions.append(phones)
    chrome.level = 0.2
    run(eng, clock, 2)
    assert spotify.volume < 0.5 and phones.volume < 0.5
    again = _restart(store, clock, spotify, phones)
    run(again, clock, 2)
    assert abs(spotify.volume - 0.8) < 0.001 and abs(phones.volume - 0.6) < 0.001


def test_crash_recovery_from_an_older_version_still_works():
    clock, spotify, store = _crash_while_lowered()
    store.update(lambda s: setattr(s, "pending_restore", {"Spotify": 0.8}))   # the 0.6.1 format
    spotify.device = "speakers"
    again = _restart(store, clock, spotify)
    run(again, clock, 2)
    assert abs(spotify.volume - 0.8) < 0.001


def test_volume_you_raised_after_a_crash_is_left_alone():
    clock, spotify, store = _crash_while_lowered()
    spotify.volume = 0.9
    again = _restart(store, clock, spotify)
    run(again, clock, 2)
    assert spotify.volume == 0.9 and again.store.current.owed_volumes == []


def test_crash_then_lowered_again_before_recovery_uses_the_real_volume():
    clock, spotify, store = _crash_while_lowered()
    chrome = FakeSession("chrome", peak=0.2)      # still playing when the app comes back
    again = _restart(store, clock, spotify, chrome)
    run(again, clock, 3)
    assert again.state == ENGAGED and abs(spotify.volume - 0.8 * 0.2) < 0.01
    chrome.level = 0.0
    run(again, clock, 6)
    assert abs(spotify.volume - 0.8) < 0.001


# ------------------------------------------------------------- 2. a failed pause during the fade back up
def test_failed_pause_while_fading_back_up_still_lowers_the_music():
    class NoPause(FakeMedia):
        def pause(self, name):
            self.calls.append(("pause", name))
            return False

    media = NoPause()
    eng, clock, spotify, chrome, store = make(media=media)
    store.update(lambda s: s.rules.append(AppRule(app="ms-teams", action=PAUSE)))
    teams = FakeSession("ms-teams")
    eng.backend.sessions.append(teams)
    chrome.level = 0.2
    run(eng, clock, 2)
    chrome.level = 0.0
    run(eng, clock, 3.3)                # the video stopped; music is fading back up
    assert "Spotify" in eng._ducked
    teams.level = 0.3                   # a call starts during the fade
    run(eng, clock, 4)
    assert ("pause", "Spotify") in media.calls
    assert eng.state == ENGAGED and abs(spotify.volume - 0.8 * 0.2) < 0.01


def test_status_says_pausing_while_a_pause_is_on_its_way():
    import concurrent.futures

    class SlowMedia(FakeMedia):
        def submit(self, kind, name):
            return concurrent.futures.Future()     # never answers

    eng, clock, _, chrome, _ = make(mode=PAUSE, media=SlowMedia())
    chrome.level = 0.2
    run(eng, clock, 1)
    assert eng.status.startswith("Pausing Spotify for chrome")


# ------------------------------------------------------------- 3. settings file locked for a moment
def _store_with_file(tmp_path, data):
    path = tmp_path / "s.json"
    path.write_text(json.dumps(data))
    return path


def test_locked_settings_file_is_never_overwritten(tmp_path, monkeypatch):
    path = _store_with_file(tmp_path, {"duck_level": 35})
    real_open = open

    def locked(file, *a, **k):
        if os.fspath(file) == str(path):
            raise PermissionError(13, "locked by antivirus")
        return real_open(file, *a, **k)

    monkeypatch.setattr("builtins.open", locked)
    monkeypatch.setattr(SettingsStore, "LOAD_RETRY_S", 0)
    store = SettingsStore(str(path))
    store.update(lambda s: setattr(s, "enabled", False))
    monkeypatch.undo()
    assert json.loads(path.read_text()) == {"duck_level": 35}
    assert not os.path.exists(str(path) + ".bad")


def test_briefly_locked_settings_file_is_read_on_retry(tmp_path, monkeypatch):
    path = _store_with_file(tmp_path, {"duck_level": 35})
    real_open, fails = open, [2]

    def flaky(file, *a, **k):
        if os.fspath(file) == str(path) and fails[0]:
            fails[0] -= 1
            raise PermissionError(13, "locked")
        return real_open(file, *a, **k)

    monkeypatch.setattr("builtins.open", flaky)
    monkeypatch.setattr(SettingsStore, "LOAD_RETRY_S", 0)
    store = SettingsStore(str(path))
    assert store.current.duck_level == 35 and not store.hold_saves


def test_damaged_settings_still_fall_back_to_defaults(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{not json")
    store = SettingsStore(str(path))
    assert store.current.duck_level == Settings().duck_level and not store.hold_saves
    assert os.path.exists(str(path) + ".bad")


def test_save_is_flushed_to_disk(tmp_path, monkeypatch):
    synced = []
    monkeypatch.setattr(settings_mod.os, "fsync", lambda fd: synced.append(fd))
    SettingsStore(str(tmp_path / "s.json")).update(lambda s: setattr(s, "duck_level", 30))
    assert synced


# ------------------------------------------------------------- minor findings
def test_hotkey_with_a_non_ascii_letter_is_refused():
    from ducker.winextras import parse_hotkey
    assert parse_hotkey("ctrl+ß") is None and parse_hotkey("ctrl+é") is None
    assert parse_hotkey("ctrl+alt+m") is not None


def test_importing_unrelated_json_is_refused():
    pytest.importorskip("tkinter")
    from ducker.settings_common import settings_from_import
    with pytest.raises(ValueError):
        settings_from_import({"name": "my-package", "version": "1.0"})
    with pytest.raises(ValueError):
        settings_from_import({"pending_restore": {}})
    assert settings_from_import({"duck_level": 40}).duck_level == 40


def _linux_system(monkeypatch):
    """ducker.linux.system, also on Windows (it only needs fcntl for the single-instance lock)."""
    if "fcntl" not in sys.modules:
        try:
            import fcntl  # noqa: F401
        except ImportError:
            monkeypatch.setitem(sys.modules, "fcntl", types.ModuleType("fcntl"))
    from ducker.linux import system
    return system


def test_start_at_sign_in_from_source_uses_the_full_path(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    from ducker import winextras
    system = _linux_system(monkeypatch)
    for cmd in (winextras._launch_command(), system._launch_command()):
        assert "-m ducker" not in cmd and "run.pyw" in cmd
    assert os.path.isfile(system._run_script())


def test_uninstall_reports_a_startup_entry_it_could_not_remove(monkeypatch, tmp_path):
    monkeypatch.setattr(uninstall, "data_folders", lambda: [])
    monkeypatch.setattr(uninstall, "app_folder", lambda: str(tmp_path / "SpotifyDucker"))
    failed = uninstall.remove_user_data(lambda on: False, include_cache=False)
    assert any("start-at-sign-in" in f for f in failed)


def test_programs_we_start_get_the_system_library_path(monkeypatch):
    system = _linux_system(monkeypatch)
    monkeypatch.setattr(sys, "platform", "linux")   # the CI also runs this on Windows
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/opt/SpotifyDucker/_internal")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/usr/lib/custom")
    env = system._child_env()
    assert env["LD_LIBRARY_PATH"] == "/usr/lib/custom" and "LD_LIBRARY_PATH_ORIG" not in env
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG")
    assert "LD_LIBRARY_PATH" not in system._child_env()


def test_classic_quick_levels_saves_what_it_shows(monkeypatch):
    pytest.importorskip("tkinter")
    for name in ("customtkinter", "pystray", "PIL.ImageTk"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.delitem(sys.modules, "ducker.popups", raising=False)
    monkeypatch.delitem(sys.modules, "ducker.ui_theme", raising=False)
    try:
        popups = importlib.import_module("ducker.popups")
        q = popups.ClassicQuickLevels.__new__(popups.ClassicQuickLevels)
        q.slider = types.SimpleNamespace(get=lambda: 37.4)
        assert q._level() == 35
    finally:
        sys.modules.pop("ducker.popups", None)
        sys.modules.pop("ducker.ui_theme", None)


# ------------------------------------------------------------- 5. Linux: stream moved to other speakers
def test_meter_is_reopened_when_a_stream_moves_to_other_speakers(monkeypatch):
    class SinkInput:
        def __init__(self, sink):
            self.index, self.sink, self.corked = 7, sink, False
            self.proplist = {"application.process.binary": "spotify"}

    class Pulse:
        _ctx = None                     # the meter internals the backend checks for

        def __init__(self, name):
            self.inputs = [SinkInput(1)]

        def _pulse_poll(self, timeout):
            pass

        def sink_input_list(self):
            return self.inputs

    fake, inner = types.ModuleType("pulsectl"), types.ModuleType("pulsectl._pulsectl")
    fake.Pulse, fake._pulsectl = Pulse, inner
    monkeypatch.setitem(sys.modules, "pulsectl", fake)
    monkeypatch.setitem(sys.modules, "pulsectl._pulsectl", inner)
    monkeypatch.delitem(sys.modules, "ducker.linux.audio", raising=False)
    try:
        mod = importlib.import_module("ducker.linux.audio")
        backend = mod.AudioBackend()
        opened, closed = [], []

        def open_meter(si):
            opened.append(si.sink)
            backend._streams[si.index] = object()
            backend._meter_sink[si.index] = si.sink

        def close_meter(idx):
            closed.append(idx)
            backend._streams.pop(idx, None)
            backend._meter_sink.pop(idx, None)

        backend._open_meter, backend._close_meter = open_meter, close_meter
        backend.list_sessions()
        backend.list_sessions()
        assert opened == [1]                  # once, while it stays put
        backend.pulse.inputs[0].sink = 2      # headphones plugged in
        backend.list_sessions()
        assert closed == [7] and opened == [1, 2]
    finally:
        sys.modules.pop("ducker.linux.audio", None)
