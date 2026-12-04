"""Manual update check: the app's ONLY network access.

It runs only when you press "Check for updates" in Settings. There are no automatic or
background checks. It talks only to GitHub (api.github.com and GitHub's download servers)
for the one repository in version.py, and it downloads only after you say yes. Every download
is checked against the SHA-256 fingerprint published with the release before it is used.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import sys
import tempfile
import urllib.parse
import urllib.request

from . import log
from .version import UPDATE_REPO, __version__

EXE_ASSET = "SpotifyDucker.exe"
SHA_ASSET = "SpotifyDucker.exe.sha256"
ALLOWED_HOSTS = ("api.github.com", "github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com")
TIMEOUT_S = 20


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
    """Returns {"available": bool, "version": str, "notes": str, "exe_url": str, "sha_url": str}."""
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
        "exe_url": assets.get(EXE_ASSET, ""),
        "sha_url": assets.get(SHA_ASSET, ""),
    }
    log.write(f"Latest release is {tag or 'unknown'}; you have {__version__}.")
    return info


def download(info: dict) -> str:
    """Downloads and verifies the new .exe. Returns its path. Raises UpdateError on any problem."""
    if not info.get("exe_url") or not info.get("sha_url"):
        raise UpdateError("That release is missing the .exe or its SHA-256 file, so it won't be installed.")
    expected = _get(info["sha_url"]).decode("ascii", "replace").split()[0].strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise UpdateError("The release's SHA-256 file isn't valid.")
    blob = _get(info["exe_url"])
    actual = hashlib.sha256(blob).hexdigest()
    if actual != expected:
        log.write("Update download failed its SHA-256 check and was thrown away.")
        raise UpdateError("The download didn't match its SHA-256 fingerprint, so it was thrown away.")
    target_dir = _install_dir() or _downloads_dir()
    path = os.path.join(target_dir, f"SpotifyDucker-{info['version']}.exe")
    with open(path, "wb") as f:
        f.write(blob)
    log.write(f"Downloaded and verified version {info['version']} to {path}.")
    return path


def _install_dir():
    """The folder of the running .exe, if it's a packaged build and the folder is writable."""
    if not getattr(sys, "frozen", False):
        return None
    d = os.path.dirname(sys.executable)
    try:
        with tempfile.TemporaryFile(dir=d):
            pass
        return d
    except OSError:
        return None


def _downloads_dir():
    d = os.path.join(os.path.expanduser("~"), "Downloads")
    return d if os.path.isdir(d) else tempfile.gettempdir()


def can_self_install(new_path: str) -> bool:
    return bool(_install_dir()) and os.path.dirname(new_path) == _install_dir()


def install_and_restart(new_path: str) -> None:
    """Swap the running .exe for the new one and start it. Works without admin because the
    app's own folder is writable. The old version is kept as SpotifyDucker.old.exe."""
    import subprocess
    current = sys.executable
    old = os.path.join(os.path.dirname(current), "SpotifyDucker.old.exe")
    if os.path.exists(old):
        os.remove(old)
    os.replace(current, old)          # Windows lets a running .exe be renamed
    os.replace(new_path, current)
    # The new copy waits for this one to quit before starting up.
    subprocess.Popen([current, "--wait-for-pid", str(os.getpid())], close_fds=True)
