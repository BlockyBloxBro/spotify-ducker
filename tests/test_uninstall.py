"""Uninstall and reset: removes exactly the app's own files and nothing else."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ducker import log, uninstall
from ducker.settings import Settings, SettingsStore


@pytest.fixture
def home(tmp_path, monkeypatch):
    cfg, cache, run = tmp_path / "cfg", tmp_path / "cache", tmp_path / "run"
    for d in (cfg, cache, run):
        d.mkdir()
    monkeypatch.setenv("APPDATA", str(cfg))
    monkeypatch.setenv("LOCALAPPDATA", str(cache))
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(run))
    app = cfg / "SpotifyDucker"
    if sys.platform == "darwin":   # settings live in ~/Library/Application Support there, not $APPDATA
        monkeypatch.setattr(uninstall, "app_folder", lambda: str(app))
    app.mkdir()
    for n in ("settings.json", "settings.json.bad", "log.txt", "log.txt.old"):
        (app / n).write_text("x")
    (cache / "SpotifyDucker" / "staging").mkdir(parents=True)
    (cache / "other-app.txt").write_text("keep")
    (cfg / "Other").mkdir()
    (run / "spotify-ducker.lock").write_text("")
    return tmp_path


def test_remove_user_data_removes_only_our_folders(home):
    calls = []
    failed = uninstall.remove_user_data(calls.append)
    assert failed == []
    assert calls == [False]                       # startup entry turned off
    assert not (home / "cfg" / "SpotifyDucker").exists()
    assert not (home / "cache" / "SpotifyDucker").exists()
    assert (home / "cache" / "other-app.txt").exists()
    assert (home / "cfg" / "Other").exists()
    if sys.platform != "win32":
        assert not (home / "run" / "spotify-ducker.lock").exists()


def test_reset_keeps_cache_and_lock(home):
    uninstall.remove_user_data(None, include_cache=False)
    assert not (home / "cfg" / "SpotifyDucker").exists()
    assert (home / "cache" / "SpotifyDucker" / "staging").exists()
    assert (home / "run" / "spotify-ducker.lock").exists()


def test_remove_user_data_is_fine_when_nothing_exists(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "a"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "b"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "b"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "c"))
    assert uninstall.remove_user_data(lambda on: None) == []


def test_startup_failure_is_reported_not_raised(home):
    def boom(on):
        raise OSError("denied")
    failed = uninstall.remove_user_data(boom)
    assert len(failed) == 1 and "start-at-sign-in" in failed[0]


def test_program_folder_only_for_packaged_layout(tmp_path, monkeypatch):
    assert uninstall.program_folder() is None      # running from source: nothing to delete
    exe = tmp_path / uninstall.EXE_NAME
    exe.write_text("")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert uninstall.program_folder() is None      # no _internal next to it: don't guess
    (tmp_path / "_internal").mkdir()
    assert uninstall.program_folder() == str(tmp_path)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows uses the helper after exit")
def test_remove_program_files_keeps_other_files(tmp_path):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    (folder / uninstall.EXE_NAME).write_text("")
    (folder / "_internal").mkdir()
    (folder / "_internal" / "lib.so").write_text("")
    (folder / "_internal.old").mkdir()
    (folder / "my-notes.txt").write_text("keep")
    assert uninstall.remove_program_files(str(folder)) == []
    assert sorted(os.listdir(folder)) == ["my-notes.txt"]   # folder kept because it isn't empty


@pytest.mark.skipif(sys.platform == "win32", reason="Windows uses the helper after exit")
def test_remove_program_files_removes_empty_folder(tmp_path):
    folder = tmp_path / "SpotifyDucker"
    folder.mkdir()
    (folder / uninstall.EXE_NAME).write_text("")
    (folder / "_internal").mkdir()
    assert uninstall.remove_program_files(str(folder)) == []
    assert not folder.exists()


def test_read_only_store_and_disabled_log_write_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    store = SettingsStore(str(tmp_path / "SpotifyDucker" / "settings.json"))
    store.read_only = True
    store.replace(Settings())
    store.update(lambda s: setattr(s, "pending_restore", {"spotify.exe": 1.0}))
    monkeypatch.setattr(log, "_disabled", False)
    log.disable()
    log.write("hello")
    assert not (tmp_path / "SpotifyDucker").exists()
