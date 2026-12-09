"""Tests for the security-sensitive parts: update archive checks, install rollback, version
comparison, update signatures, settings repair, and the Linux helpers."""
import io
import json
import os
import sys
import tarfile
import tempfile
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APPDATA", tempfile.mkdtemp())

from ducker import signing, updater
from ducker.settings import FADE, AppRule, Settings, SettingsStore


# ------------------------------------------------------------- archives
def _zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries:
            z.writestr(name, data)
    return buf.getvalue()


def _tar(add):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        add(t)
    return buf.getvalue()


def _file(t, name, data=b"x"):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    t.addfile(info, io.BytesIO(data))


def test_zip_ok(tmp_path):
    updater._safe_extract(_zip([("SpotifyDucker/a.txt", b"hi")]), str(tmp_path))
    assert (tmp_path / "SpotifyDucker" / "a.txt").read_bytes() == b"hi"


@pytest.mark.parametrize("name", ["../evil.txt", "a/../../evil.txt"])
def test_zip_traversal_refused(tmp_path, name):
    with pytest.raises(updater.UpdateError):
        updater._safe_extract(_zip([(name, b"x")]), str(tmp_path / "dest"))
    assert not (tmp_path / "evil.txt").exists()


def test_tar_ok(tmp_path):
    updater._safe_extract(_tar(lambda t: _file(t, "SpotifyDucker/a.txt", b"hi")), str(tmp_path))
    assert (tmp_path / "SpotifyDucker" / "a.txt").read_bytes() == b"hi"


def test_tar_traversal_refused(tmp_path):
    with pytest.raises(updater.UpdateError):
        updater._safe_extract(_tar(lambda t: _file(t, "../evil.txt")), str(tmp_path / "dest"))


def test_tar_symlink_out_refused(tmp_path):
    def add(t):
        link = tarfile.TarInfo("SpotifyDucker/link")
        link.type, link.linkname = tarfile.SYMTYPE, "../../../etc/passwd"
        t.addfile(link)
    with pytest.raises(updater.UpdateError):
        updater._safe_extract(_tar(add), str(tmp_path / "dest"))


def test_tar_device_refused(tmp_path):
    def add(t):
        dev = tarfile.TarInfo("SpotifyDucker/dev")
        dev.type = tarfile.CHRTYPE
        t.addfile(dev)
    with pytest.raises(updater.UpdateError):
        updater._safe_extract(_tar(add), str(tmp_path / "dest"))


# ------------------------------------------------------------- install with rollback
def _app(root, version):
    os.makedirs(os.path.join(root, "_internal"), exist_ok=True)
    with open(os.path.join(root, "_internal", "lib.txt"), "w") as f:
        f.write(version)
    exe = os.path.join(root, updater.EXE_NAME)
    with open(exe, "w") as f:
        f.write(version)
    return exe


def _read(root):
    with open(os.path.join(root, "_internal", "lib.txt")) as f, open(os.path.join(root, updater.EXE_NAME)) as g:
        return f.read(), g.read()


def test_swap_in_replaces_and_cleans_up(tmp_path):
    target, src = str(tmp_path / "app"), str(tmp_path / "stage")
    _app(target, "old")
    exe = _app(src, "new")
    updater._swap_in(target, os.path.join(src, "_internal"), exe)
    assert _read(target) == ("new", "new")
    assert sorted(os.listdir(target)) == sorted(["_internal", updater.EXE_NAME])


def test_swap_in_failure_keeps_old_version(tmp_path, monkeypatch):
    target, src = str(tmp_path / "app"), str(tmp_path / "stage")
    _app(target, "old")
    exe = _app(src, "new")
    real_rename = os.rename

    def flaky(a, b):
        if a.endswith(".new") and not os.path.isdir(a):   # moving the new .exe into place fails
            raise PermissionError("in use")
        return real_rename(a, b)

    monkeypatch.setattr(updater.os, "rename", flaky)
    monkeypatch.setattr(updater.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        updater._swap_in(target, os.path.join(src, "_internal"), exe)
    assert _read(target) == ("old", "old")
    assert sorted(os.listdir(target)) == sorted(["_internal", updater.EXE_NAME])


def test_swap_in_copy_failure_leaves_app_untouched(tmp_path, monkeypatch):
    target, src = str(tmp_path / "app"), str(tmp_path / "stage")
    _app(target, "old")
    exe = _app(src, "new")

    def disk_full(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(updater.shutil, "copy2", disk_full)
    monkeypatch.setattr(updater.time, "sleep", lambda s: None)
    with pytest.raises(OSError):
        updater._swap_in(target, os.path.join(src, "_internal"), exe)
    assert _read(target) == ("old", "old")
    assert sorted(os.listdir(target)) == sorted(["_internal", updater.EXE_NAME])


# ------------------------------------------------------------- versions
def test_version_order():
    p = updater._parse
    assert p("v0.4.10") > p("0.4.9")
    assert p("v1.0.0-rc1") < p("1.0.0")
    assert p("v0.5") > p("0.4.3")
    assert p("garbage") == (0, 0, 0, 0)


# ------------------------------------------------------------- signatures (made with minisign 0.11)
PUB = "RWQ/E1NMkamEHu5aSSNB4Gfk+kp538uByg2Yt8SLjogk15nZq74qHJ/q"
OTHER_PUB = "RWTBk3bvYGbY9KdAqewAlAQrhL2CxHMcBLTov/TcDGO4bqoL3wwLg4IL"
DATA = b"hello update\n"
SIG = """untrusted comment: signature from minisign secret key
RUQ/E1NMkamEHuSeIlvIFE4U+DVM0ZV9yKft0tUl9HOMj+rMSD0LUrILBAOuwDI6xhPXOhHUYhsw2+r0LBtJGeYhA0jL/MhjdAM=
trusted comment: timestamp:1 file:f.bin
fESQHaiH/LA2x0Nd279Mi7wO11FAwUoqGYd2GEt82STBnpbyZt8t810h1U8j6e22bsdOYFIIqHE3lrgPehhrCQ==
"""
LEGACY_SIG = """untrusted comment: signature from minisign secret key
RWQ/E1NMkamEHmhIuMhRkhaSfxYHo/S8keNvPE7RbICj9uaxscm0gGmR1pkdJ2ueVzW5NR5DDjn8Bcxhh8uov0tlfJ8eCKRdoQA=
trusted comment: legacy
CnIjA9Qo4RdIA14MRxnI44eW0LdxutCjdg/MyTUk2tMQ5QcrL4V5M9yggshnaUs7WkBbox4NTeZImDU2vfRMCQ==
"""


def test_signature_ok():
    assert signing.verify(DATA, SIG, PUB) == "timestamp:1 file:f.bin"
    assert signing.verify(DATA, LEGACY_SIG, "untrusted comment: x\n" + PUB) == "legacy"


def test_signature_wrong_data():
    with pytest.raises(signing.SignatureError):
        signing.verify(DATA + b"!", SIG, PUB)


def test_signature_wrong_key():
    with pytest.raises(signing.SignatureError):
        signing.verify(DATA, SIG, OTHER_PUB)


def test_signature_trusted_comment_tampered():
    with pytest.raises(signing.SignatureError):
        signing.verify(DATA, SIG.replace("timestamp:1", "timestamp:2"), PUB)


def test_signature_garbage():
    with pytest.raises(signing.SignatureError):
        signing.verify(DATA, "not a signature", PUB)


_FILE_SIG = "RUQ/E1NMkamEHuSeIlvIFE4U+DVM0ZV9yKft0tUl9HOMj+rMSD0LUrILBAOuwDI6xhPXOhHUYhsw2+r0LBtJGeYhA0jL/MhjdAM="
LABELLED = {   # made with: minisign -S -t "<file> 1.2.3" -m f.bin
    "SpotifyDucker-win64.zip": "gy5f10FjG1E2GilRd2cqfOwgCC7zThfQYu2axXd2nYnHfLmoG3dlHDgl0bmmRWR0bT5PKT0x/uysx4JNBFkbCQ==",
    "SpotifyDucker-linux-x64.tar.gz":
        "1aMhJW4CTngAkQcaLpAL08PTPtI+hheId6LR3VAoQZ1Pvx4Zbfpw03acB4hEdi4283aPHuW72SIL2I4Yk3t4CA==",
}


@pytest.fixture(autouse=True)
def _asset_with_a_test_signature(monkeypatch):
    # On a Mac the app asks for the .dmg, which has no test signature here: check the logic with the
    # Linux file instead. (test_macos.py checks that a Mac copy refuses the other platforms' files.)
    if updater.ZIP_ASSET not in LABELLED:
        monkeypatch.setattr(updater, "ZIP_ASSET", "SpotifyDucker-linux-x64.tar.gz")


def _labelled_sig(asset):
    return (f"untrusted comment: signature from minisign secret key\n{_FILE_SIG}\n"
            f"trusted comment: {asset} 1.2.3\n{LABELLED[asset]}\n")


def _serve(monkeypatch, sig):
    import hashlib
    monkeypatch.setattr(updater, "UPDATE_PUBKEY", PUB)
    monkeypatch.setattr(updater, "_get", lambda url, max_bytes=0: {
        "sha": hashlib.sha256(DATA).hexdigest().encode(), "zip": DATA, "sig": sig.encode()}[url])


def test_signed_release_for_this_file_and_version_accepted(monkeypatch):
    _serve(monkeypatch, _labelled_sig(updater.ZIP_ASSET))
    assert updater._verified("zip", "sha", "sig", "1.2.3") == DATA


def test_unsigned_release_refused_when_key_set(monkeypatch):
    _serve(monkeypatch, _labelled_sig(updater.ZIP_ASSET))
    with pytest.raises(updater.UpdateError):
        updater._verified("zip", "sha", "", "1.2.3")


def test_signature_for_another_version_refused(monkeypatch):
    """An old signed download re-published under a newer tag."""
    _serve(monkeypatch, _labelled_sig(updater.ZIP_ASSET))
    with pytest.raises(updater.UpdateError):
        updater._verified("zip", "sha", "sig", "9.9.9")


def test_signature_for_the_other_platform_refused(monkeypatch):
    other = next(a for a in LABELLED if a != updater.ZIP_ASSET)
    _serve(monkeypatch, _labelled_sig(other))
    with pytest.raises(updater.UpdateError):
        updater._verified("zip", "sha", "sig", "1.2.3")


def test_signature_without_label_refused(monkeypatch):
    _serve(monkeypatch, SIG)   # valid signature, but minisign's default comment
    with pytest.raises(updater.UpdateError):
        updater._verified("zip", "sha", "sig", "1.2.3")


# ------------------------------------------------------------- settings repair
def test_clamp_survives_wrong_types():
    s = Settings.from_dict({"duck_level": "35", "fade_in_ms": None, "game_folders": None,
                            "rules": [{"app": 5}, {"action": "pause"}, {"app": "chrome", "level": "x"}, 7],
                            "enabled": "yes", "mode": 3, "pending_restore": {"Spotify": 0.8, "x": "bad"},
                            "music_players": "Spotify", "threshold_pct": float("nan")})
    d = Settings()
    assert s.duck_level == 35 and s.fade_in_ms == d.fade_in_ms and s.game_folders == d.game_folders
    assert [r.app for r in s.rules] == ["chrome"] and s.rules[0].level is None
    assert s.enabled is True and s.mode == FADE and s.music_players == d.music_players
    assert s.pending_restore == {"Spotify": 0.8} and s.threshold_pct == d.threshold_pct


def test_unreadable_settings_backed_up(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    store = SettingsStore(str(path))
    assert store.current == Settings()
    assert (tmp_path / "settings.json.bad").read_text() == "{not json"


def test_one_bad_field_keeps_the_rest(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"duck_level": [1], "fade_out_ms": 900, "pending_restore": {"Spotify": 0.5},
                                "rules": [{"app": "chrome", "action": "ignore"}]}))
    s = SettingsStore(str(path)).current
    assert s.fade_out_ms == 900 and s.pending_restore == {"Spotify": 0.5}
    assert s.rules == [AppRule(app="chrome", action="ignore")]
    assert not (tmp_path / "settings.json.bad").exists()


# ------------------------------------------------------------- Linux helpers
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux helpers")


@linux_only
def test_mpris_exact_match_first():
    from ducker.linux.media import match_player
    names = ["org.freedesktop.DBus", "org.mpris.MediaPlayer2.spotifyd", "org.mpris.MediaPlayer2.spotify",
             "org.mpris.MediaPlayer2.vlc.instance123"]
    assert match_player("Spotify", names) == "org.mpris.MediaPlayer2.spotify"
    assert match_player("VLC", names) == "org.mpris.MediaPlayer2.vlc.instance123"
    assert match_player("YouTube Music", ["org.mpris.MediaPlayer2.youtubemusic"]) == "org.mpris.MediaPlayer2.youtubemusic"
    assert match_player("mp", ["org.mpris.MediaPlayer2.mpv"]) is None


@linux_only
def test_desktop_exec_quoting():
    from ducker.linux.system import _desktop_quote
    assert _desktop_quote("/opt/app") == '"/opt/app"'
    assert _desktop_quote('/opt/a "b" $c `d` 50%') == '"/opt/a \\\\"b\\\\" \\\\$c \\\\`d\\\\` 50%%"'
    assert _desktop_quote("/opt/a\\b") == '"/opt/a\\\\\\\\b"'


@linux_only
def test_lock_never_in_shared_tmp(tmp_path, monkeypatch):
    from ducker.linux import system
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert system._lock_dir() == str(tmp_path / "SpotifyDucker")
    assert oct(os.stat(system._lock_dir()).st_mode & 0o777) == "0o700"


def test_builtin_update_key_is_valid():
    from ducker.version import UPDATE_PUBKEY
    key_id, key = signing.parse_public_key(UPDATE_PUBKEY)
    assert key_id[::-1].hex().upper() == "F0160DC8A10F5FDA" and len(key) == 32
