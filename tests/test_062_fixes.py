"""Regression tests for the findings of the 0.6.2 static analysis report."""
import ctypes
import importlib
import json
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_engine import FakeMedia, FakeSession, make, run

from ducker import log, testsound, uninstall, updater
from ducker.engine import ENGAGED, IDLE
from ducker.settings import PAUSE, AppRule, Settings, SettingsStore


# ------------------------------------------------------------- 1. a player removed from the list while lowered
def test_player_removed_from_the_list_is_given_back():
    eng, clock, spotify, chrome, store = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    assert abs(spotify.volume - 0.16) < 0.01
    store.update(lambda s: setattr(s, "music_players", ["iTunes"]))
    run(eng, clock, 1)
    assert abs(spotify.volume - 0.8) < 0.001        # back to its own volume, not stuck low
    assert "Spotify" not in eng._ducked


def test_paused_player_removed_from_the_list_is_resumed():
    media = FakeMedia()
    eng, clock, spotify, chrome, store = make(mode=PAUSE, media=media)
    chrome.level = 0.2
    run(eng, clock, 2)
    assert ("pause", "Spotify") in media.calls
    spotify.level = 0.0
    store.update(lambda s: setattr(s, "music_players", ["iTunes"]))
    run(eng, clock, 1)
    assert media.calls[-1] == ("play", "Spotify") and "Spotify" not in eng._paused


def test_removing_the_only_lowered_player_lets_a_new_one_be_handled():
    eng, clock, spotify, chrome, store = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    store.update(lambda s: setattr(s, "music_players", ["iTunes"]))
    run(eng, clock, 1)
    assert eng.state == IDLE
    itunes = FakeSession("iTunes", peak=0.3, volume=0.7)
    eng.backend.sessions.append(itunes)
    run(eng, clock, 2)
    assert eng.state == ENGAGED and abs(itunes.volume - 0.7 * 0.2) < 0.01


# ------------------------------------------------------------- 2. a second player starting while lowered
def test_second_player_started_while_lowered_is_lowered_too():
    eng, clock, spotify, chrome, store = make()
    store.update(lambda s: s.music_players.append("iTunes"))
    chrome.level = 0.2
    run(eng, clock, 2)
    itunes = FakeSession("iTunes", peak=0.3, volume=0.7)
    eng.backend.sessions.append(itunes)
    run(eng, clock, 3)
    assert eng.state == ENGAGED and abs(itunes.volume - 0.7 * 0.2) < 0.01
    chrome.level = 0.0
    run(eng, clock, 6)
    assert abs(itunes.volume - 0.7) < 0.001 and abs(spotify.volume - 0.8) < 0.001


def test_second_player_started_during_a_call_is_paused_too():
    media = FakeMedia()
    eng, clock, spotify, chrome, store = make(mode=PAUSE, media=media)
    store.update(lambda s: s.music_players.append("iTunes"))
    chrome.level = 0.2
    run(eng, clock, 2)
    spotify.level = 0.0
    eng.backend.sessions.append(FakeSession("iTunes", peak=0.3, volume=0.7))
    run(eng, clock, 3)
    assert ("pause", "iTunes") in media.calls


def test_music_you_restarted_yourself_is_not_paused_again():
    media = FakeMedia()
    eng, clock, spotify, chrome, store = make(mode=PAUSE, media=media)
    chrome.level = 0.2
    run(eng, clock, 2)
    run(eng, clock, 4)              # you press play: we hear it again after the grace period
    assert "Spotify" not in eng._paused
    run(eng, clock, 4)
    assert media.calls.count(("pause", "Spotify")) == 1


# ------------------------------------------------------------- 3 and 7. settings file problems
def test_settings_saved_with_a_bom_still_load(tmp_path):
    path = tmp_path / "s.json"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"duck_level": 35}).encode())
    assert SettingsStore(str(path)).current.duck_level == 35


def test_a_failed_save_is_retried_then_reported_once(tmp_path, monkeypatch):
    store = SettingsStore(str(tmp_path / "s.json"))
    store.SAVE_RETRY_S = 0
    told, tries = [], []

    def locked(src, dst):
        tries.append(1)
        raise PermissionError(13, "locked")

    store.on_error = told.append
    monkeypatch.setattr(os, "replace", locked)
    store.update(lambda s: setattr(s, "duck_level", 30))
    store.update(lambda s: setattr(s, "duck_level", 31))
    assert len(tries) == 2 * store.SAVE_TRIES and len(told) == 1
    monkeypatch.undo()
    store.update(lambda s: setattr(s, "duck_level", 32))   # works again...
    monkeypatch.setattr(os, "replace", locked)
    store.update(lambda s: setattr(s, "duck_level", 33))   # ...so the next problem is reported too
    assert len(told) == 2


def test_a_save_that_works_on_retry_is_not_reported(tmp_path, monkeypatch):
    store = SettingsStore(str(tmp_path / "s.json"))
    store.SAVE_RETRY_S = 0
    told, real, fails = [], os.replace, [1]

    def flaky(src, dst):
        if fails[0]:
            fails[0] -= 1
            raise PermissionError(13, "locked")
        real(src, dst)

    store.on_error = told.append
    monkeypatch.setattr(os, "replace", flaky)
    store.update(lambda s: setattr(s, "duck_level", 30))
    monkeypatch.undo()
    assert told == [] and json.loads((tmp_path / "s.json").read_text())["duck_level"] == 30


def test_unreadable_settings_at_startup_are_reported_when_you_save(tmp_path, monkeypatch):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"duck_level": 35}))
    real_open = open

    def locked(file, *a, **k):
        if os.fspath(file) == str(path):
            raise PermissionError(13, "locked")
        return real_open(file, *a, **k)

    monkeypatch.setattr("builtins.open", locked)
    monkeypatch.setattr(SettingsStore, "LOAD_RETRY_S", 0)
    store = SettingsStore(str(path))
    monkeypatch.undo()
    told = []
    store.on_error = told.append
    store.update(lambda s: setattr(s, "duck_level", 20))
    assert len(told) == 1 and "restart" in told[0]
    assert json.loads(path.read_text()) == {"duck_level": 35}


# ------------------------------------------------------------- 4. hotkey already taken
def test_hotkey_taken_by_another_app_never_messages_a_dead_thread(monkeypatch):
    from ducker import winextras
    posted = []
    user32 = types.SimpleNamespace(RegisterHotKey=lambda *a: 0,
                                   PostThreadMessageW=lambda *a: posted.append(a))
    kernel32 = types.SimpleNamespace(GetCurrentThreadId=lambda: 4242)
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(user32=user32, kernel32=kernel32), raising=False)
    hk = winextras.Hotkey("ctrl+alt+m", lambda: None)
    hk.start()
    hk.stop()
    assert not hk.ok and posted == []


# ------------------------------------------------------------- 5. library path for copies of the app
@pytest.mark.parametrize("make_env", [testsound._child_env, updater._clean_env])
def test_copies_of_the_app_get_the_system_library_path(monkeypatch, make_env):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/opt/SpotifyDucker/_internal")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/usr/lib/custom")
    env = make_env()
    assert env["LD_LIBRARY_PATH"] == "/usr/lib/custom" and "LD_LIBRARY_PATH_ORIG" not in env


# ------------------------------------------------------------- 6, 11 and 12. settings windows
@pytest.fixture
def windows(monkeypatch):
    pytest.importorskip("tkinter")
    for name in ("customtkinter", "pystray", "PIL.ImageTk"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    ours = ("ducker.settings_window", "ducker.classic_window", "ducker.popups", "ducker.ui_theme")
    for name in ours:
        monkeypatch.delitem(sys.modules, name, raising=False)
    yield importlib.import_module
    for name in ours:
        sys.modules.pop(name, None)


def _snooze_target(store_settings):
    return types.SimpleNamespace(s=store_settings, _touched=set(), _update_snooze=lambda: None,
                                 snooze_var=types.SimpleNamespace(set=lambda text: None))


@pytest.mark.parametrize("module,cls", [("ducker.settings_window", "SettingsWindow"),
                                        ("ducker.classic_window", "ClassicSettingsWindow")])
def test_turn_back_on_also_undoes_switching_off(windows, module, cls):
    win = _snooze_target(Settings(enabled=False, snooze_until="2099-01-01T00:00:00"))
    getattr(windows(module), cls)._snooze(win, 0)
    assert win.s.enabled and win.s.snooze_until is None and {"enabled", "snooze_until"} <= win._touched


def test_classic_make_a_rule_shows_an_existing_rule_instead_of_replacing_it(windows):
    Classic = windows("ducker.classic_window").ClassicSettingsWindow
    picked, applied = [], []
    win = types.SimpleNamespace(
        s=Settings(rules=[AppRule(app="chrome", action=PAUSE)]),
        _live_selected=lambda: "chrome", sub_nb=types.SimpleNamespace(select=lambda i: None),
        rule_app=types.SimpleNamespace(set=lambda v: None),
        rules_tv=types.SimpleNamespace(selection_set=picked.append, see=lambda i: None),
        _apply_rule=lambda: applied.append(True))
    Classic._rule_from_live(win)
    assert picked == ["chrome"] and applied == [] and win.s.rules[0].action == PAUSE


# ------------------------------------------------------------- 8. uninstalling the single-file .exe
def test_single_file_exe_is_found_for_uninstall(tmp_path, monkeypatch):
    exe = tmp_path / "SpotifyDucker (1).exe"
    exe.write_text("")
    (tmp_path / "notes.txt").write_text("keep")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path.parent / "_MEI1234"), raising=False)
    folder = uninstall.program_folder()
    assert folder == str(tmp_path)
    assert uninstall.program_items(folder) == [str(exe)]


def test_unknown_layout_is_still_left_alone(tmp_path, monkeypatch):
    exe = tmp_path / "SpotifyDucker.exe"
    exe.write_text("")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_internal"), raising=False)   # onedir, but no folder
    assert uninstall.program_folder() is None


# ------------------------------------------------------------- 9. Linux system sounds
def test_linux_event_sounds_count_as_system_sounds(monkeypatch):
    class SinkInput:
        def __init__(self, index, role):
            self.index, self.sink, self.corked = index, 1, False
            self.proplist = {"application.process.binary": f"app{index}", "media.role": role}

    class Pulse:
        def __init__(self, name):
            pass

        def sink_input_list(self):
            return [SinkInput(1, "event"), SinkInput(2, "music")]

    fake, inner = types.ModuleType("pulsectl"), types.ModuleType("pulsectl._pulsectl")
    fake.Pulse, fake._pulsectl = Pulse, inner
    monkeypatch.setitem(sys.modules, "pulsectl", fake)
    monkeypatch.setitem(sys.modules, "pulsectl._pulsectl", inner)
    monkeypatch.delitem(sys.modules, "ducker.linux.audio", raising=False)
    try:
        backend = importlib.import_module("ducker.linux.audio").AudioBackend()
        sessions = {x.name: x.is_system for x in backend.list_sessions()}
        assert sessions == {"app1": True, "app2": False}
    finally:
        sys.modules.pop("ducker.linux.audio", None)


# ------------------------------------------------------------- 13. window errors reach the log
def test_window_errors_are_logged(windows, monkeypatch):
    App = windows("ducker.app").App
    lines = []
    monkeypatch.setattr(log, "write", lines.append)
    try:
        raise ValueError("boom")
    except ValueError:
        App._window_error(*sys.exc_info())
    assert "ValueError: boom" in lines[0]
    sys.modules.pop("ducker.app", None)
