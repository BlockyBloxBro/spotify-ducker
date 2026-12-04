"""Manual update check: the app's ONLY network access.

It runs only when you press "Check for updates" in Settings. There are no automatic or
background checks. It talks only to GitHub (api.github.com and GitHub's download servers)
for the one repository in version.py, and it downloads only after you say yes. Every download
is checked against the SHA-256 fingerprint published with the release before it is used.

The app ships as a folder (SpotifyDucker.exe, or SpotifyDucker on Linux, plus an _internal
folder). An update is installed like this, with no admin rights:
  1. download SpotifyDucker-win64.zip (Linux: SpotifyDucker-linux-x64.tar.gz), check its
     SHA-256, unpack it to a staging folder in %LOCALAPPDATA%\\SpotifyDucker\\staging
     (Linux: ~/.cache/SpotifyDucker/staging)
  2. start the new copy from staging with --apply-update; the running copy quits
  3. the new copy waits for the old one to close, copies itself over the app's folder,
     starts the app from its usual place (so shortcuts and Start with Windows keep working),
     and the staging folder is deleted on that start.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import tarfile
import zipfile

from . import log
from .osal import EXE_NAME, IS_WINDOWS, RELEASE_ASSET
from .version import UPDATE_REPO, __version__

ZIP_ASSET = RELEASE_ASSET                 # SpotifyDucker-win64.zip or SpotifyDucker-linux-x64.tar.gz
EXE_ASSET = "SpotifyDucker.exe"          # Windows single-file build, kept so 0.2.0 can update
ALLOWED_HOSTS = ("api.github.com", "github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com")
TIMEOUT_S = 30


class UpdateError(Exception):
    pass


def _parse(v: str) -> tuple:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - min(3, len(nums)))


def _get(url: str) -> bytes:
    host = urllib.parse.urlparse(url).hostname or ""
    if not url.startswith("https://") or host not in ALLOWED_HOSTS:
        raise UpdateError(f"Refusing to contact {host or url}.")
    req = urllib.request.Request(url, headers={"User-Agent": "SpotifyDucker-update-check",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S, context=ssl.create_default_context()) as r:
        final_host = urllib.parse.urlparse(r.geturl()).hostname or ""
        if final_host not in ALLOWED_HOSTS:
            raise UpdateError(f"Download was redirected to an unexpected site ({final_host}).")
        return r.read()


def check() -> dict:
    if not UPDATE_REPO:
        raise UpdateError("Updates aren't set up for this copy (no GitHub repository is configured).")
    log.write(f"Checking for updates (you asked): github.com/{UPDATE_REPO}")
    data = json.loads(_get(f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"))
    tag = data.get("tag_name", "")
    assets = {a.get("name"): a.get("browser_download_url") for a in data.get("assets", [])}
    info = {
        "available": _parse(tag) > _parse(__version__),
        "version": tag.lstrip("v"),
        "notes": (data.get("body") or "").strip()[:600],
        "zip_url": assets.get(ZIP_ASSET, ""),
        "zip_sha_url": assets.get(ZIP_ASSET + ".sha256", ""),
        "exe_url": assets.get(EXE_ASSET, ""),
        "exe_sha_url": assets.get(EXE_ASSET + ".sha256", ""),
    }
    log.write(f"Latest release is {tag or 'unknown'}; you have {__version__}.")
    return info


def _verified(url: str, sha_url: str) -> bytes:
    if not url or not sha_url:
        raise UpdateError("That release is missing its download or SHA-256 file, so it won't be installed.")
    expected = _get(sha_url).decode("ascii", "replace").split()[0].strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise UpdateError("The release's SHA-256 file isn't valid.")
    blob = _get(url)
    if hashlib.sha256(blob).hexdigest() != expected:
        log.write("Update download failed its SHA-256 check and was thrown away.")
        raise UpdateError("The download didn't match its SHA-256 fingerprint, so it was thrown away.")
    return blob


def install_dir():
    """The folder of the running .exe, if this is a packaged build and the folder is writable."""
    if not getattr(sys, "frozen", False):
        return None
    d = os.path.dirname(sys.executable)
    try:
        with tempfile.TemporaryFile(dir=d):
            pass
        return d
    except OSError:
        return None


def staging_root() -> str:
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "SpotifyDucker", "staging")


def _downloads_dir():
    d = os.path.join(os.path.expanduser("~"), "Downloads")
    return d if os.path.isdir(d) else tempfile.gettempdir()


def _inside(root: str, dest: str, name: str) -> None:
    target = os.path.realpath(os.path.join(dest, name))
    if not (target == root or target.startswith(root + os.sep)):
        raise UpdateError("The update archive has an unsafe file path, so it won't be used.")


def _safe_extract(blob: bytes, dest: str) -> None:
    root = os.path.realpath(dest)
    if blob[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for m in z.infolist():
                _inside(root, dest, m.filename)
            z.extractall(dest)
        return
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as t:
        members = t.getmembers()
        for m in members:
            _inside(root, dest, m.name)
            if not (m.isfile() or m.isdir() or m.issym()):
                raise UpdateError("The update archive has an unusual file in it, so it won't be used.")
            if m.issym():
                _inside(root, dest, os.path.join(os.path.dirname(m.name), m.linkname))
        t.extractall(dest, members=members, filter="data")


def download(info: dict) -> str:
    """Downloads and verifies the new version. Returns either the staged app (ready to install)
    or, when this copy can't update itself, the path of the saved archive."""
    blob = _verified(info.get("zip_url", ""), info.get("zip_sha_url", ""))
    version = re.sub(r"[^0-9A-Za-z.\-]", "", info.get("version", "new"))
    if install_dir() is None:
        path = os.path.join(_downloads_dir(), ZIP_ASSET.replace("SpotifyDucker-", f"SpotifyDucker-{version}-"))
        with open(path, "wb") as f:
            f.write(blob)
        log.write(f"Downloaded and verified version {version} to {path}.")
        return path
    stage = os.path.join(staging_root(), version)
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(stage, exist_ok=True)
    _safe_extract(blob, stage)
    exe = os.path.join(stage, "SpotifyDucker", EXE_NAME)
    if not os.path.isfile(exe):
        raise UpdateError(f"The update archive doesn't contain {EXE_NAME}.")
    log.write(f"Downloaded and verified version {version}; ready to install.")
    return exe


def _clean_env() -> dict:
    """Environment for starting another copy of the app. Without this, a new copy started by a
    packaged (PyInstaller) app can reuse the OLD copy's unpacked files and run the old code."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def can_self_install(path: str) -> bool:
    return os.path.basename(path) == EXE_NAME and os.path.isfile(path) and install_dir() is not None


def install_and_restart(staged_exe: str) -> None:
    """Start the staged copy; it finishes the install after this copy quits."""
    subprocess.Popen([staged_exe, "--apply-update", install_dir(), "--wait-for-pid", str(os.getpid())],
                     close_fds=True, env=_clean_env())


# ---------------------------------------------------------------- run by the new copy
def _retry(fn, *args, tries=20):
    for i in range(tries):
        try:
            return fn(*args)
        except OSError:
            if i == tries - 1:
                raise
            time.sleep(0.5)


def apply_update(target_dir: str) -> None:
    """Runs from the staging folder: copy this new version over the app's folder, then start it."""
    src_dir = os.path.dirname(sys.executable)
    log.write(f"Installing the update into {target_dir}.")
    src_internal = os.path.join(src_dir, "_internal")
    dst_internal = os.path.join(target_dir, "_internal")
    if os.path.isdir(dst_internal):
        _retry(shutil.rmtree, dst_internal)
    _retry(lambda: shutil.copytree(src_internal, dst_internal, symlinks=True))
    _retry(shutil.copy2, sys.executable, os.path.join(target_dir, EXE_NAME))
    stage = os.path.dirname(src_dir)
    subprocess.Popen([os.path.join(target_dir, EXE_NAME), "--cleanup-staging", stage],
                     close_fds=True, env=_clean_env())
    log.write("Update installed; starting the new version.")


def cleanup_staging(stage: str) -> None:
    """Delete the staging folder left by an update (only inside our own staging root)."""
    root = os.path.realpath(staging_root())
    stage = os.path.realpath(stage)
    if stage.startswith(root + os.sep):
        for _ in range(20):
            shutil.rmtree(stage, ignore_errors=True)
            if not os.path.exists(stage):
                break
            time.sleep(0.5)
