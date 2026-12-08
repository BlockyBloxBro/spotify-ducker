"""Regression tests for the findings of the 0.6.3 static analysis report."""
import importlib
import os
import ssl
import sys
import types
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_062_fixes import windows  # noqa: F401  (pytest fixture)
from test_engine import FakeMedia, FakeSession, make, run
from test_media_async import ManualMedia

from ducker import uninstall, updater
from ducker.engine import ENGAGED, IDLE, OFF
from ducker.settings import PAUSE


# ------------------------------------------------------------- 1. removing a lowered player doesn't flap
def test_removed_player_is_not_lowered_again(monkeypatch):
    eng, clock, spotify, chrome, store = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    assert spotify.volume < 0.2
    sets = []
    real = spotify.set_volume
    monkeypatch.setattr(spotify, "set_volume", lambda v: (sets.append(v), real(v))[1])
    store.update(lambda s: setattr(s, "music_players", ["iTunes"]))
    run(eng, clock, 3)                          # Spotify keeps playing (it's no longer "ours")
    assert abs(spotify.volume - 0.8) < 0.001
    assert all(abs(v - 0.8) < 0.001 for v in sets)   # set back once, never lowered again


def test_removed_only_player_does_not_restart_lowering():
    eng, clock, spotify, chrome, store = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    store.update(lambda s: setattr(s, "music_players", ["iTunes"]))
    run(eng, clock, 3)
    assert "Spotify" not in eng._ducked and abs(spotify.volume - 0.8) < 0.001


# ------------------------------------------------------------- 2. a failed pause never lowers less than a call should
def test_unpausable_player_during_call_and_game_goes_to_the_main_level():
    eng, clock, spotify, chrome, store = make(mode=PAUSE, media=FakeMedia(works=False))
    game = FakeSession("game", peak=0.2, exe_path=r"C:\Steam\steamapps\common\Game\game.exe")
    eng.backend.sessions.append(game)
    run(eng, clock, 2)                          # the game alone: lowered to 60%
    assert abs(spotify.volume - 0.48) < 0.01
    chrome.level = 0.2                          # a call (pause) starts; pausing fails
    run(eng, clock, 2)
    assert abs(spotify.volume - 0.16) < 0.01    # 20%, not the game's 60%


# ------------------------------------------------------------- 3. a returning lowered player is saved at once
def test_returning_player_is_saved_for_crash_recovery():
    eng, clock, spotify, chrome, store = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    eng.backend.sessions.remove(spotify)        # headphones unplugged
    run(eng, clock, 1)
    assert store.current.pending_restore == {}
    back = FakeSession("Spotify", peak=0.3, volume=0.9)
    back.key = "Spotify#2"
    eng.backend.sessions.append(back)           # back, at a volume of its own
    run(eng, clock, 1)
    assert store.current.pending_restore == {"|Spotify": 0.9}


# ------------------------------------------------------------- 4. single-file .exe leaves "_internal" alone
def _single_file(tmp_path, monkeypatch, name="SpotifyDucker.exe"):
    exe = tmp_path / name
    exe.write_text("")
    (tmp_path / "_internal").mkdir()            # another app's
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path.parent / "_MEI1234"), raising=False)
    return exe


def test_uninstall_of_single_file_keeps_another_apps_internal(tmp_path, monkeypatch):
    exe = _single_file(tmp_path, monkeypatch)
    assert uninstall.program_items(str(tmp_path)) == [str(exe)]


def test_update_of_single_file_next_to_internal_is_saved_not_installed(tmp_path, monkeypatch):
    _single_file(tmp_path, monkeypatch)
    assert updater.install_dir() is None


def test_onedir_still_updates_in_place(tmp_path, monkeypatch):
    exe = tmp_path / "SpotifyDucker.exe"
    exe.write_text("")
    (tmp_path / "_internal").mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_internal"), raising=False)
    assert updater.install_dir() == str(tmp_path)


# ------------------------------------------------------------- 5. a renamed program file is updated in place
def test_update_replaces_the_renamed_file(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "IS_WINDOWS", True)
    target = tmp_path / "app"
    target.mkdir()
    (target / "_internal").mkdir()
    (target / "SpotifyDucker (1).exe").write_text("old")
    src = tmp_path / "stage"
    (src / "_internal").mkdir(parents=True)
    (src / "_internal" / "lib").write_text("new lib")
    (src / "SpotifyDucker.exe").write_text("new")
    name = updater.target_exe_name("SpotifyDucker (1).exe")
    updater._swap_in(str(target), str(src / "_internal"), str(src / "SpotifyDucker.exe"), name)
    assert sorted(os.listdir(target)) == ["SpotifyDucker (1).exe", "_internal"]
    assert (target / "SpotifyDucker (1).exe").read_text() == "new"


def test_odd_exe_names_fall_back(monkeypatch):
    monkeypatch.setattr(updater, "IS_WINDOWS", True)
    for bad in (None, "", "..", "../x.exe", "a\\b.exe", "notes.txt", "_internal.exe"):
        assert updater.target_exe_name(bad) == updater.EXE_NAME


# ------------------------------------------------------------- 6. a play that never ran is sent again
def test_play_stuck_behind_a_hung_call_is_sent_again():
    media = ManualMedia()
    eng, clock, spotify, chrome, _ = make(mode=PAUSE, media=media, restore_delay_s=1.0)
    run(eng, clock, 1)
    chrome.level = 0.2
    run(eng, clock, 1)
    media.pending("pause")[0][2].set_result(True)
    spotify.level = 0.0
    run(eng, clock, 1)
    chrome.level = 0.0
    run(eng, clock, 2)                          # released: play sent, but it never runs
    assert len(media.pending("play")) == 1
    run(eng, clock, 4)                          # timed out: asked again
    assert len([c for c in media.calls if c[0] == "play"]) == 2
    run(eng, clock, 5)                          # and only once
    assert len([c for c in media.calls if c[0] == "play"]) == 2


def test_play_cancelled_by_a_worker_replacement_is_sent_again():
    media = ManualMedia()
    eng, clock, spotify, chrome, _ = make(mode=PAUSE, media=media, restore_delay_s=1.0)
    run(eng, clock, 1)
    chrome.level = 0.2
    run(eng, clock, 1)
    media.pending("pause")[0][2].set_result(True)
    spotify.level = 0.0
    run(eng, clock, 1)
    chrome.level = 0.0
    run(eng, clock, 2)
    media.pending("play")[0][2].cancel()
    run(eng, clock, 0.2)
    assert len([c for c in media.calls if c[0] == "play"]) == 2


def test_no_resend_once_the_music_is_paused_again():
    media = ManualMedia()
    eng, clock, spotify, chrome, _ = make(mode=PAUSE, media=media)
    call = type("C", (), {"player": "Spotify", "retry": False, "ctx": "release"})()
    eng._paused["Spotify"] = clock.t
    assert eng._retry_play(call, clock.t) is False
    assert not media.calls


# ------------------------------------------------------------- 7. quiet hours wait for the current sound
def test_quiet_hours_starting_mid_call_wait_for_it_to_end():
    eng, clock, spotify, chrome, store = make(quiet_hours_enabled=True, quiet_start="12:30", quiet_end="13:00")
    now = [datetime(2026, 12, 4, 12, 29)]
    eng.wall = lambda: now[0]
    chrome.level = 0.2
    run(eng, clock, 2)
    assert eng.state == ENGAGED and spotify.volume < 0.2
    now[0] = datetime(2026, 12, 4, 12, 31)      # quiet hours begin during the call
    run(eng, clock, 2)
    assert eng.state == ENGAGED and spotify.volume < 0.2
    chrome.level = 0.0                          # the call ends
    run(eng, clock, 6)
    assert eng.state == OFF and abs(spotify.volume - 0.8) < 0.001
    chrome.level = 0.2                          # a new sound during quiet hours is left alone
    run(eng, clock, 2)
    assert eng.state == OFF and abs(spotify.volume - 0.8) < 0.001


def test_turning_off_mid_call_still_acts_at_once():
    eng, clock, spotify, chrome, store = make()
    chrome.level = 0.2
    run(eng, clock, 2)
    store.update(lambda s: setattr(s, "enabled", False))
    run(eng, clock, 2)
    assert eng.state == OFF and abs(spotify.volume - 0.8) < 0.001


# ------------------------------------------------------------- 11. a restore delay of 0 doesn't pump
def test_zero_restore_delay_rides_out_gaps_between_words():
    eng, clock, spotify, chrome, store = make(restore_delay_s=0.0)
    chrome.level = 0.2
    run(eng, clock, 2)
    for _ in range(10):                          # speech: 0.2 s pauses between words
        chrome.level = 0.0
        run(eng, clock, 0.2)
        assert eng.state == ENGAGED
        chrome.level = 0.2
        run(eng, clock, 0.5)
    chrome.level = 0.0
    run(eng, clock, 2)
    assert eng.state == IDLE


# ------------------------------------------------------------- 10. classic setup: a non-number level
class _Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        if isinstance(self.value, str):
            raise ValueError("expected floating-point number")
        return self.value


def test_setup_level_is_checked_and_clamped(windows, monkeypatch):  # noqa: F811
    popups = windows("ducker.popups")
    shown, steps = [], []
    import tkinter.messagebox
    monkeypatch.setattr(tkinter.messagebox, "showerror", lambda *a, **k: shown.append(a))
    w = type("W", (), {})()
    w.win, w.go = None, steps.append
    w.level = _Var("abc")
    assert popups._setup_level(w) is None and shown and steps == [0]
    w.level = _Var(250)
    assert popups._setup_level(w) == 100
    w.level = _Var(37.6)
    assert popups._setup_level(w) == 38


# ------------------------------------------------------------- 15. Linux keeps the left/right balance
def test_lowering_keeps_balance(monkeypatch):
    fake, inner = types.ModuleType("pulsectl"), types.ModuleType("pulsectl._pulsectl")
    fake._pulsectl = inner
    monkeypatch.setitem(sys.modules, "pulsectl", fake)       # not installed on Windows
    monkeypatch.setitem(sys.modules, "pulsectl._pulsectl", inner)
    monkeypatch.delitem(sys.modules, "ducker.linux.audio", raising=False)
    try:
        scale_channels = importlib.import_module("ducker.linux.audio").scale_channels
    finally:
        sys.modules.pop("ducker.linux.audio", None)
    assert scale_channels([1.0, 0.5], 0.375) == [0.5, 0.25]
    assert scale_channels([0.5, 0.25], 0.75) == [1.0, 0.5]
    assert scale_channels([0.0, 0.0], 0.4) == [0.4, 0.4]


# ------------------------------------------------------------- 16. Linux finds the system's certificates
def test_system_certificates_are_used_when_the_default_place_is_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "IS_WINDOWS", False)
    empty = ssl.DefaultVerifyPaths(None, None, "SSL_CERT_FILE", "/nope/cert.pem", "SSL_CERT_DIR", "/nope/certs")
    monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: empty)
    loaded = []
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations",
                        lambda self, cafile=None, capath=None, cadata=None: loaded.append(cafile))
    bundle = tmp_path / "ca-bundle.crt"
    bundle.write_text("")
    updater._ssl_context((str(tmp_path / "missing.pem"), str(bundle)))
    assert loaded[-1] == str(bundle)


def test_default_certificates_are_kept_when_present(monkeypatch):
    monkeypatch.setattr(updater, "IS_WINDOWS", False)
    loaded = []
    real = ssl.SSLContext.load_verify_locations
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations",
                        lambda self, *a, **k: (loaded.append(k.get("cafile")), real(self, *a, **k))[1])
    if ssl.get_default_verify_paths().cafile:
        updater._ssl_context(("/should/not/be/used.pem",))
        assert "/should/not/be/used.pem" not in loaded

