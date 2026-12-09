"""The macOS pieces, tested with fakes so they run on any OS (CI also runs them on a real Mac).
Nothing here calls Core Audio or osascript for real."""
import os
import plistlib
import sys
import time

import pytest

pytest.importorskip("fcntl")   # macos/system.py uses fcntl, which Windows doesn't have

from ducker import settings as settings_mod
from ducker import uninstall, updater
from ducker.macos import audio as mac_audio
from ducker.macos import media as mac_media
from ducker.macos import players
from ducker.macos import system as mac_system


# ------------------------------------------------------------------ players.py (AppleScript)
@pytest.mark.parametrize("name,bundle", [
    ("Spotify", "com.spotify.client"), ("spotify", "com.spotify.client"),
    ("Apple Music", "com.apple.Music"), ("AppleMusic", "com.apple.Music"), ("Music", "com.apple.Music"),
    ("iTunes", "com.apple.Music"), ("YouTube Music", None), ("chrome", None), ("", None),
])
def test_bundle_for(name, bundle):
    assert players.bundle_for(name) == bundle


def test_run_refuses_unknown_apps(monkeypatch):
    monkeypatch.setattr(players.subprocess, "run", lambda *a, **k: pytest.fail("must not run"))
    with pytest.raises(AssertionError):
        players.run("com.evil.app", "get sound volume")


class _Done:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


def test_run_never_launches_the_player_and_passes_no_shell(monkeypatch):
    seen = {}

    def fake_run(argv, **kw):
        seen["argv"], seen["kw"] = argv, kw
        return _Done(out="42\n")

    monkeypatch.setattr(players.subprocess, "run", fake_run)
    assert players.run("com.spotify.client", "get sound volume") == "42"
    argv = seen["argv"]
    assert argv[:2] == ["/usr/bin/osascript", "-e"] and len(argv) == 3
    assert argv[2].startswith('if application id "com.spotify.client" is running then')
    assert "shell" not in seen["kw"] and seen["kw"]["timeout"] == players.OSASCRIPT_TIMEOUT_S


def test_run_reports_errors_as_none(monkeypatch):
    monkeypatch.setattr(players.subprocess, "run", lambda *a, **k: _Done(rc=1, err="execution error (-1743)"))
    assert players.run("com.spotify.client", "pause") is None

    def boom(*a, **k):
        raise players.subprocess.TimeoutExpired("osascript", 4)

    monkeypatch.setattr(players.subprocess, "run", boom)
    assert players.run("com.spotify.client", "pause") is None


def _wait(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_volume_cache_sends_only_whole_percents_and_the_newest_level(monkeypatch):
    calls = []

    def fake_run(bundle, body):
        calls.append(body)
        return "80" if body == "get sound volume" else ""

    monkeypatch.setattr(players, "run", fake_run)
    cache = players.VolumeCache()
    try:
        assert cache.get("com.spotify.client") == 0.8          # cold cache reads once, right away
        assert cache.set("com.spotify.client", 0.333) == 0.33   # rounded, and reported back rounded
        assert cache.set("com.spotify.client", 0.2) == 0.2
        assert cache.get("com.spotify.client") == 0.2           # answers from the cache, no waiting
        assert _wait(lambda: any(c.startswith("set sound volume") for c in calls))
        sets = [c for c in calls if c.startswith("set sound volume")]
        assert sets[-1] == "set sound volume to 20"
        for c in sets:   # only integers ever reach the script
            assert c.rsplit(" ", 1)[1].isdigit()
    finally:
        cache.close()


def test_volume_cache_ignores_garbage_from_the_player(monkeypatch):
    monkeypatch.setattr(players, "run", lambda b, body: "not a number")
    cache = players.VolumeCache()
    try:
        assert cache.get("com.spotify.client") is None
    finally:
        cache.close()


# ------------------------------------------------------------------ media.py (pause / smart resume)
def _fake_player(monkeypatch, state):
    sent = []

    def fake_run(bundle, body):
        if body == "get player state as string":
            return state["now"]
        sent.append(body)
        return ""

    monkeypatch.setattr(players, "run", fake_run)
    return sent


def test_pause_only_when_playing_and_play_only_when_still_paused(monkeypatch):
    state = {"now": "playing"}
    sent = _fake_player(monkeypatch, state)
    m = mac_media.MediaControl()
    assert m.status("Spotify") == "playing"
    assert m.play("Spotify") is False and sent == []   # already playing: leave it
    assert m.pause("Spotify") is True and sent == ["pause"]
    state["now"] = "stopped"                             # you stopped it yourself meanwhile
    assert m.play("Spotify") is False and sent == ["pause"]
    state["now"] = "paused"
    assert m.play("Spotify") is True and sent == ["pause", "play"]


def test_media_ignores_players_without_applescript(monkeypatch):
    sent = _fake_player(monkeypatch, {"now": "playing"})
    m = mac_media.MediaControl()
    assert m.status("YouTube Music") is None
    assert m.pause("YouTube Music") is False and sent == []


# ------------------------------------------------------------------ audio.py (Core Audio process list)
class _FakeProc:
    def __init__(self, exe):
        self._exe, self._name = exe, os.path.basename(exe)

    def exe(self):
        return self._exe

    def name(self):
        return self._name


@pytest.mark.parametrize("exe,bundle,want", [
    ("/Applications/Google Chrome.app/Contents/Frameworks/Google Chrome Framework.framework/Helpers/"
     "Google Chrome Helper (Renderer).app/Contents/MacOS/Google Chrome Helper (Renderer)",
     "com.google.Chrome.helper.renderer", "Google Chrome"),
    ("/System/Library/Frameworks/WebKit.framework/Versions/A/XPCServices/com.apple.WebKit.GPU.xpc/x",
     "com.apple.WebKit.GPU", "Safari"),
    ("/System/Applications/Music.app/Contents/MacOS/Music", "com.apple.Music", "Apple Music"),
    ("/Applications/Spotify.app/Contents/MacOS/Spotify", "com.spotify.client", "Spotify"),
])
def test_app_name(monkeypatch, exe, bundle, want):
    monkeypatch.setattr(mac_audio.psutil, "Process", lambda pid: _FakeProc(exe))
    assert mac_audio.app_name(123, bundle) == (want, exe)


class _FakeCoreAudio:
    """Object id -> (pid, bundle, running)."""

    def __init__(self, objs):
        self.objs = objs

    def processes(self):
        return list(self.objs)

    def pid(self, o):
        return self.objs[o][0]

    def bundle_id(self, o):
        return self.objs[o][1]

    def running_output(self, o):
        return self.objs[o][2]


def _backend(monkeypatch, objs, exes):
    monkeypatch.setattr(mac_audio.psutil, "Process", lambda pid: _FakeProc(exes[pid]))
    b = mac_audio.AudioBackend.__new__(mac_audio.AudioBackend)
    b.ca = _FakeCoreAudio(objs)
    b.volumes = players.VolumeCache.__new__(players.VolumeCache)   # no thread
    b.volumes.watch = lambda bundle: None
    b._me, b._names = os.getpid(), {}
    return b


def test_list_sessions_merges_helpers_hides_silent_apps_and_keeps_paused_players(monkeypatch):
    chrome = "/Applications/Google Chrome.app/Contents/Frameworks/x/Google Chrome Helper.app/Contents/MacOS/h"
    objs = {
        1: (10, "com.google.Chrome.helper", False),
        2: (11, "com.google.Chrome.helper", True),            # one helper playing: Chrome is playing
        3: (20, "com.spotify.client", False),                  # paused player: still listed
        4: (30, "us.zoom.xos", False),                         # silent app: hidden
        5: (os.getpid(), "io.github.blockybloxbro.SpotifyDucker", True),   # ourselves: never listed
        6: (40, "com.apple.systemsoundserverd", True),
    }
    exes = {10: chrome, 11: chrome, 20: "/Applications/Spotify.app/Contents/MacOS/Spotify",
            30: "/Applications/zoom.us.app/Contents/MacOS/zoom.us", 40: "/usr/sbin/systemsoundserverd"}
    b = _backend(monkeypatch, objs, exes)
    sessions = {s.name: s for s in b.list_sessions()}
    assert set(sessions) == {"Google Chrome", "Spotify", "systemsoundserverd"}
    assert sorted(sessions["Google Chrome"]._objects) == [1, 2]
    assert sessions["Google Chrome"].peak() == 1.0 and sessions["Spotify"].peak() == 0.0
    assert sessions["systemsoundserverd"].is_system and not sessions["Spotify"].is_system
    assert sessions["Google Chrome"].get_volume() is None            # no per-app mixer on macOS
    assert sessions["Google Chrome"].set_volume(0.2) is False
    # A process that went away is forgotten, so a reused object id isn't mistaken for it.
    del b.ca.objs[1]
    b.list_sessions()
    assert 1 not in b._names


# ------------------------------------------------------------------ system.py (login item, lock)
def test_launch_agent_is_a_plain_argument_list(monkeypatch, tmp_path):
    agent = tmp_path / "LaunchAgents" / "x.plist"
    monkeypatch.setattr(mac_system, "LAUNCH_AGENT", str(agent))
    monkeypatch.setattr(mac_system, "_launch_args", lambda: ["/Applications/Spotify Ducker.app/Contents/MacOS/x"])
    assert mac_system.set_start_with_windows(True) is True
    assert mac_system.get_start_with_windows() is True
    data = plistlib.loads(agent.read_bytes())
    assert data["ProgramArguments"] == ["/Applications/Spotify Ducker.app/Contents/MacOS/x"]
    assert data["RunAtLoad"] is True and data["Label"] == mac_system.LABEL
    assert mac_system.set_start_with_windows(False) is True
    assert not agent.exists()


@pytest.mark.parametrize("exe", ["/Volumes/Spotify Ducker/Spotify Ducker.app/Contents/MacOS/SpotifyDucker",
                                 "/private/var/folders/x/AppTranslocation/y/d/Spotify Ducker.app/Contents/MacOS/S"])
def test_no_login_item_while_running_from_the_dmg(monkeypatch, tmp_path, exe):
    monkeypatch.setattr(mac_system, "LAUNCH_AGENT", str(tmp_path / "x.plist"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", exe)
    assert mac_system.set_start_with_windows(True) is False
    assert not (tmp_path / "x.plist").exists()


def test_hotkey_is_a_harmless_stub():
    h = mac_system.Hotkey("ctrl+alt+m", lambda: None)
    assert h.ok is False
    h.start()
    h.stop()


# ------------------------------------------------------------------ shared code's macOS branches
def test_app_suffix_is_dropped_only_on_macos(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert settings_mod.normalize_name("/Applications/Spotify.app") == "Spotify"
    monkeypatch.setattr(sys, "platform", "linux")
    assert settings_mod.normalize_name("/opt/thing.app") == "thing.app"


def test_updater_never_rewrites_the_app_bundle(monkeypatch):
    monkeypatch.setattr(updater, "IS_MAC", True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert updater.install_dir() is None


def _make_bundle(root, bundle_id):
    contents = root / "Spotify Ducker.app" / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    exe = contents / "MacOS" / "SpotifyDucker"
    exe.write_bytes(b"")
    with open(contents / "Info.plist", "wb") as f:
        plistlib.dump({"CFBundleIdentifier": bundle_id}, f)
    return exe


def test_uninstall_deletes_only_our_own_bundle(monkeypatch, tmp_path):
    exe = _make_bundle(tmp_path, uninstall.BUNDLE_ID)
    monkeypatch.setattr(sys, "executable", str(exe))
    bundle = uninstall.mac_bundle()
    assert bundle == os.path.realpath(str(tmp_path / "Spotify Ducker.app"))
    monkeypatch.setattr(uninstall, "IS_MAC", True)
    assert uninstall.program_items(bundle) == [bundle]
    assert uninstall.program_items(str(tmp_path)) == []   # never the folder it sits in


def test_uninstall_refuses_someone_elses_bundle(monkeypatch, tmp_path):
    exe = _make_bundle(tmp_path, "com.example.other")
    monkeypatch.setattr(sys, "executable", str(exe))
    assert uninstall.mac_bundle() is None


def test_a_mac_copy_refuses_files_signed_for_other_platforms(monkeypatch):
    from test_safety import _labelled_sig, _serve
    monkeypatch.setattr(updater, "ZIP_ASSET", "SpotifyDucker-macos-arm64.dmg")
    for other in ("SpotifyDucker-win64.zip", "SpotifyDucker-linux-x64.tar.gz"):
        _serve(monkeypatch, _labelled_sig(other))
        with pytest.raises(updater.UpdateError):
            updater._verified("zip", "sha", "sig", "1.2.3")


def test_about_tab_lists_the_mac_access(monkeypatch):
    pytest.importorskip("tkinter")
    import importlib

    from ducker import settings_common
    monkeypatch.setattr(sys, "platform", "darwin")
    try:
        mac = importlib.reload(settings_common)
        access, usage = mac.ABOUT_ACCESS, mac.ABOUT_USAGE
    finally:
        monkeypatch.undo()
        importlib.reload(settings_common)
    assert access.startswith("What it can access: ")   # the Modern window splits on this
    for must in ("Automation", "Spotify", "Apple Music", "Core Audio", "LaunchAgents",
                 "Application Support", "Accessibility", "never records", "without admin rights"):
        assert must in access, must
    assert "loudness" not in usage
