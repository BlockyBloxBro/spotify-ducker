"""One or more tests for each bug fixed after the 0.6.0 code review."""
import importlib
import os
import queue
import sys
import threading
import types
import urllib.request
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_engine import FakeBackend, FakeMedia, FakeSession, make, run

from ducker import log, uninstall, updater
from ducker.engine import ENGAGED, IDLE, OVERRIDE, Engine
from ducker.settings import PAUSE, AppRule, Settings, SettingsStore


# ------------------------------------------------------------- you change the volume while it's lowered
def _take_over():
    eng, clock, spotify, chrome, store = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    spotify.volume = 0.5          # you drag Spotify's slider
    run(eng, clock, 1)
    assert eng.state == OVERRIDE
    return eng, clock, spotify, chrome, store


def test_next_sound_lowers_again_after_you_changed_the_volume():
    eng, clock, spotify, chrome, _ = _take_over()
    for _ in range(2):
        chrome.level = 0.0
        run(eng, clock, 6)
        assert eng.state == IDLE and abs(spotify.volume - 0.5) < 0.001
        chrome.level = 0.2
        run(eng, clock, 2)
        assert eng.state == ENGAGED and abs(spotify.volume - 0.5 * 0.2) < 0.01


def test_turning_off_and_on_also_ends_the_take_over():
    eng, clock, spotify, chrome, store = _take_over()
    store.update(lambda s: setattr(s, "enabled", False))
    run(eng, clock, 1)
    chrome.level = 0.0
    run(eng, clock, 5)
    store.update(lambda s: setattr(s, "enabled", True))
    chrome.level = 0.2
    run(eng, clock, 2)
    assert eng.state == ENGAGED and abs(spotify.volume - 0.5 * 0.2) < 0.01


# ------------------------------------------------------------- the player goes away while it's lowered
def _reopened(volume, device=""):
    """The player's new session. The system remembers the volume it last had."""
    s = FakeSession("Spotify", peak=0.3, volume=volume)
    s.key, s.device = f"Spotify#2{device}", device
    return s


def _close_while_lowered():
    eng, clock, spotify, chrome, store = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    assert abs(spotify.volume - 0.16) < 0.01
    eng.backend.sessions = [chrome]
    run(eng, clock, 2)
    return eng, clock, spotify, chrome, store


def test_player_reopened_later_gets_its_volume_back():
    eng, clock, spotify, chrome, store = _close_while_lowered()
    chrome.level = 0.0
    run(eng, clock, 6)
    back = _reopened(spotify.volume)
    eng.backend.sessions = [back, chrome]
    run(eng, clock, 2)
    assert abs(back.volume - 0.8) < 0.001 and store.current.owed_volumes == []


def test_player_reopened_during_the_same_sound_is_not_lowered_twice():
    eng, clock, spotify, chrome, _ = _close_while_lowered()
    back = _reopened(spotify.volume)
    eng.backend.sessions = [back, chrome]
    run(eng, clock, 3)
    assert eng.state == ENGAGED and abs(back.volume - 0.16) < 0.01
    chrome.level = 0.0
    run(eng, clock, 6)
    assert abs(back.volume - 0.8) < 0.001


def test_owed_volume_survives_a_restart_of_the_app():
    _, clock, spotify, _, store = _close_while_lowered()
    back = _reopened(spotify.volume)
    again = Engine(SettingsStore(store.path), FakeBackend(back), FakeMedia(), clock=clock,
                   wall=lambda: datetime(2026, 12, 4, 12, 0))
    run(again, clock, 2)
    assert abs(back.volume - 0.8) < 0.001


def test_reopened_player_you_already_fixed_is_left_alone():
    eng, clock, _, chrome, store = _close_while_lowered()
    chrome.level = 0.0
    run(eng, clock, 6)
    back = _reopened(0.5)
    eng.backend.sessions = [back, chrome]
    run(eng, clock, 2)
    assert back.volume == 0.5 and store.current.owed_volumes == []


def test_unplugged_headphones_get_their_volume_back_when_plugged_in_again():
    eng, clock, spotify, chrome, _ = make()
    spotify.device = "headphones"
    chrome.level = 0.2
    run(eng, clock, 2)
    speakers = _reopened(1.0, "speakers")       # unplugged: Spotify moves to the speakers
    eng.backend.sessions = [speakers, chrome]
    run(eng, clock, 2)
    chrome.level = 0.0
    run(eng, clock, 6)
    assert abs(speakers.volume - 1.0) < 0.001
    phones = _reopened(spotify.volume, "headphones")
    eng.backend.sessions = [speakers, phones, chrome]
    run(eng, clock, 2)
    assert abs(phones.volume - 0.8) < 0.001 and abs(speakers.volume - 1.0) < 0.001


# ------------------------------------------------------------- other engine fixes
def test_volume_the_system_caps_is_not_mistaken_for_yours():
    class Capped(FakeSession):
        def set_volume(self, v):
            self.volume = min(1.0, v)
            return True

    eng, clock, _, chrome, _ = make()
    spotify = Capped("Spotify", peak=0.3, volume=1.2)
    eng.backend.sessions[0] = spotify
    run(eng, clock, 1)
    chrome.level = 0.2
    run(eng, clock, 2)
    assert eng.state == ENGAGED and abs(spotify.volume - 1.2 * 0.2) < 0.01


def test_music_comes_back_lowered_when_a_call_ends_during_a_game():
    media = FakeMedia()
    eng, clock, spotify, _, store = make(media=media)
    store.update(lambda s: s.rules.append(AppRule(app="ms-teams", action=PAUSE)))
    teams = FakeSession("ms-teams")
    game = FakeSession("game", peak=0.3, exe_path=r"C:\Steam\steamapps\common\Game\game.exe")
    eng.backend.sessions += [teams, game]
    run(eng, clock, 2)
    assert abs(spotify.volume - 0.8 * 0.6) < 0.01
    teams.level = 0.3
    run(eng, clock, 1)
    assert media.calls[-1] == ("pause", "Spotify")
    spotify.level = teams.level = 0.0
    run(eng, clock, 5)
    assert media.calls[-1] == ("play", "Spotify")
    assert eng.state == ENGAGED and abs(spotify.volume - 0.8 * 0.6) < 0.01
    spotify.level, game.level = 0.3, 0.0
    run(eng, clock, 6)
    assert eng.state == IDLE and abs(spotify.volume - 0.8) < 0.001


# ------------------------------------------------------------- settings
def test_saving_a_window_keeps_changes_made_meanwhile(tmp_path):
    store = SettingsStore(str(tmp_path / "s.json"))
    s, base = store.copy(), store.copy()                        # the settings window opens...
    store.update(lambda st: setattr(st, "enabled", False))      # ...you press the hotkey...
    s.duck_level = 35
    store.save_changes(s, base)                                 # ...then Save
    assert store.current.duck_level == 35 and store.current.enabled is False


def test_turn_back_on_in_a_window_beats_a_newer_snooze(tmp_path):
    store = SettingsStore(str(tmp_path / "s.json"))
    s, base = store.copy(), store.copy()
    store.update(lambda st: setattr(st, "snooze_until", "2099-01-01T00:00:00"))
    store.save_changes(s, base, {"snooze_until"})
    assert store.current.snooze_until is None


def test_engine_notes_survive_a_settings_save(tmp_path):
    owed = [{"device": "", "player": "Spotify", "original": 0.8, "lowered": 0.16}]
    store = SettingsStore(str(tmp_path / "s.json"))
    store.update(lambda st: setattr(st, "owed_volumes", list(owed)))
    store.replace(Settings())
    assert store.current.owed_volumes == owed
    store.save_changes(Settings(), store.copy())
    assert store.current.owed_volumes == owed


def test_bad_engine_notes_are_dropped():
    good = {"device": "", "player": "Spotify", "original": 0.8, "lowered": 0.16}
    s = Settings.from_dict({"owed_volumes": [good, 5, {"player": 1}, {**good, "original": "x"}],
                            "pending_restore": {"Spotify": float("inf"), "iTunes": 0.4}})
    assert s.owed_volumes == [good] and s.pending_restore == {"iTunes": 0.4}


def test_snooze_with_a_time_zone_does_not_crash():
    now = datetime(2026, 12, 7, 12, 0)
    assert Settings(snooze_until="2026-12-01T00:00:00+00:00").snoozed(now) is None
    until = Settings(snooze_until="2026-12-20T00:00:00+00:00").snoozed(now)
    assert until is not None and until.tzinfo is None


# ------------------------------------------------------------- tray, setup and uninstall
@pytest.fixture
def ui(monkeypatch):
    """Load the UI modules without a display: stand-ins for the window and tray libraries."""
    pytest.importorskip("tkinter")
    for name in ("customtkinter", "pystray", "PIL.ImageTk"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    ours = ("ducker.app", "ducker.popups", "ducker.ui_theme")
    for name in ours:
        monkeypatch.delitem(sys.modules, name, raising=False)
    yield types.SimpleNamespace(load=importlib.import_module)
    for name in ours:
        sys.modules.pop(name, None)


def test_one_broken_menu_action_does_not_kill_the_tray(ui):
    App = ui.load("ducker.app").App
    app, scheduled, toggled = App.__new__(App), [], []

    def broken():
        raise RuntimeError("broken")

    app.ui = queue.Queue()
    app.root = types.SimpleNamespace(after=lambda ms, fn: scheduled.append(fn))
    app._open_settings = broken
    app.toggle = lambda: toggled.append(True)
    app.ui.put("settings")
    app.ui.put("toggle")
    app._pump()
    assert toggled == [True] and len(scheduled) == 1


def test_on_switch_ignores_a_snooze_that_ran_out(ui):
    App = ui.load("ducker.app").App
    now = datetime.now()
    assert App._switched_on(Settings(snooze_until=(now - timedelta(minutes=1)).isoformat()))
    assert not App._switched_on(Settings(snooze_until=(now + timedelta(minutes=5)).isoformat()))
    assert not App._switched_on(Settings(enabled=False))


def test_keeps_trying_until_the_sound_system_is_up(ui, tmp_path):
    App = ui.load("ducker.app").App
    app, tries = App.__new__(App), []

    def make_backend(store):
        tries.append(True)
        if len(tries) < 3:
            raise OSError("not up yet")
        app.stop.set()             # it's up; let the engine stop straight away
        return FakeBackend()

    app.MIXER_RETRY_S = 0.01
    app.stop, app.engine_ready, app.engine = threading.Event(), threading.Event(), None
    app.store = SettingsStore(str(tmp_path / "s.json"))
    app.win = types.SimpleNamespace(make_audio_backend=make_backend, make_media=FakeMedia)
    app._engine_thread()
    assert len(tries) == 3 and app.engine is not None


def test_closing_first_run_setup_does_not_turn_on_autostart(ui, tmp_path):
    popups = ui.load("ducker.popups")
    store, startup, done = SettingsStore(str(tmp_path / "s.json")), [], []
    popups._dismiss_setup(types.SimpleNamespace(
        store=store, set_startup=startup.append, on_done=lambda: done.append(True),
        win=types.SimpleNamespace(destroy=lambda: None)))
    assert startup == [] and done == [True] and store.current.setup_done


def test_windows_uninstall_starts_cleanup_after_the_message_is_closed(ui, monkeypatch):
    App = ui.load("ducker.app").App
    app, order = App.__new__(App), []
    monkeypatch.setattr("tkinter.messagebox.showinfo", lambda title, text: order.append("message"))
    monkeypatch.setattr(log, "disable", lambda: None)
    monkeypatch.setattr(uninstall, "remove_user_data", lambda set_startup: [])
    monkeypatch.setattr(uninstall, "program_folder", lambda: r"C:\SpotifyDucker")
    monkeypatch.setattr(uninstall, "remove_program_files", lambda folder: order.append("cleanup") or [])
    app.win = types.SimpleNamespace(IS_WINDOWS=True, set_start_with_windows=None)
    app.store = types.SimpleNamespace(read_only=False)
    app.root = types.SimpleNamespace(quit=lambda: order.append("quit"))
    app._close_windows = app._shutdown = lambda: None
    app.uninstall()
    assert order == ["message", "cleanup", "quit"]


def test_uninstall_message_fits_how_it_was_installed():
    say = uninstall.finished_message
    assert "source code" in say([], None, False)
    linux = say([], "/opt/SpotifyDucker", False)
    assert "source code" not in linux and "after this message closes" not in linux
    assert "after this message closes" in say([], r"C:\SpotifyDucker", True)
    assert "stuck.txt" in say(["stuck.txt"], None, False)


# ------------------------------------------------------------- Linux (with stand-in libraries, so on any OS)
def test_reconnects_when_the_sound_server_restarts(monkeypatch):
    made = []

    class Pulse:
        def __init__(self, name):
            self.dead = self.closed = False
            made.append(self)

        def sink_input_list(self):
            if self.dead:
                raise OSError("disconnected")
            return []

        def close(self):
            self.closed = True

    fake, inner = types.ModuleType("pulsectl"), types.ModuleType("pulsectl._pulsectl")
    fake.Pulse, fake._pulsectl = Pulse, inner
    monkeypatch.setitem(sys.modules, "pulsectl", fake)
    monkeypatch.setitem(sys.modules, "pulsectl._pulsectl", inner)
    monkeypatch.delitem(sys.modules, "ducker.linux.audio", raising=False)
    try:
        backend = importlib.import_module("ducker.linux.audio").AudioBackend()
        made[0].dead = True
        assert backend.list_sessions() == []
        assert len(made) == 2 and backend.pulse is made[1] and made[0].closed
        backend.list_sessions()
        assert len(made) == 2          # working again: no more reconnecting
    finally:
        sys.modules.pop("ducker.linux.audio", None)


def test_a_refused_media_request_is_an_error(monkeypatch):
    from ducker.linux.media import MediaControl

    class Refused(Exception):
        pass

    def unwrap_msg(msg):
        raise Refused(msg)

    wrappers = types.ModuleType("jeepney.wrappers")
    wrappers.unwrap_msg = unwrap_msg
    monkeypatch.setitem(sys.modules, "jeepney", types.ModuleType("jeepney"))
    monkeypatch.setitem(sys.modules, "jeepney.wrappers", wrappers)
    media = MediaControl.__new__(MediaControl)
    media._connection = lambda: types.SimpleNamespace(send_and_get_reply=lambda msg, timeout: "error reply")
    with pytest.raises(Refused):
        media._call("Pause")


# ------------------------------------------------------------- updates
@pytest.mark.parametrize("url", ["https://evil.example/x", "http://github.com/x", "https://github.com.evil.example/x"])
def test_redirect_is_refused_before_it_is_followed(url):
    req = urllib.request.Request("https://github.com/a")
    with pytest.raises(updater.UpdateError):
        updater._SafeRedirects().redirect_request(req, None, 302, "Found", {}, url)


def test_redirect_within_github_is_followed():
    req = urllib.request.Request("https://github.com/a")
    url = "https://release-assets.githubusercontent.com/x"
    assert updater._SafeRedirects().redirect_request(req, None, 302, "Found", {}, url).full_url == url
