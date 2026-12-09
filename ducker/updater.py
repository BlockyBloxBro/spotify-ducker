"""Manual update check: the app's ONLY network access.

It runs only when you press "Check for updates" in Settings. There are no automatic or
background checks. It talks only to GitHub (api.github.com and GitHub's download servers)
for the one repository in version.py, and it downloads only after you say yes. Every download
is checked against the SHA-256 fingerprint published with the release before it is used, and,
once a publisher key is set in version.py, against the publisher's signature too (signing.py).

The app ships as a folder (SpotifyDucker.exe, or SpotifyDucker on Linux, plus an _internal
folder). An update is installed like this, with no admin rights:
  1. download SpotifyDucker-win64.zip (Linux: SpotifyDucker-linux-x64.tar.gz), check its
     SHA-256, unpack it to a staging folder in %LOCALAPPDATA%\\SpotifyDucker\\staging
     (Linux: ~/.cache/SpotifyDucker/staging)
  2. start the new copy from staging with --apply-update; the running copy quits
  3. the new copy waits for the old one to close, copies itself next to the app's files
     (_internal.new), moves the old files aside (_internal.old), moves the new ones into place
     and only then deletes the old ones. If any step fails the old files are put back and the old
     version is started again. Otherwise the app starts from its usual place (so shortcuts and
     Start with Windows keep working) and the staging folder is deleted on that start.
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
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile

from . import log
from .childenv import system_library_path
from .osal import EXE_NAME, IS_MAC, IS_WINDOWS, RELEASE_ASSET, is_single_file
from .version import UPDATE_PUBKEY, UPDATE_REPO, __version__

ZIP_ASSET = RELEASE_ASSET                 # SpotifyDucker-win64.zip or SpotifyDucker-linux-x64.tar.gz
EXE_ASSET = "SpotifyDucker.exe"          # Windows single-file build, kept so 0.2.0 can update
ALLOWED_HOSTS = ("api.github.com", "github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com")
TIMEOUT_S = 30
MAX_DOWNLOAD = 200 * 1024 * 1024   # the app is ~40-60 MB; anything far bigger is refused


class UpdateError(Exception):
    pass


def _parse(v: str) -> tuple:
    """"v1.2.3" -> (1, 2, 3, 1). A pre-release ("1.2.3-rc1") sorts just below its release: (1, 2, 3, 0)."""
    m = re.match(r"\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(.*)", v or "")
    if not m:
        return (0, 0, 0, 0)
    nums = tuple(int(x or 0) for x in m.group(1, 2, 3))
    return nums + (0 if m.group(4).strip().startswith(("-", "a", "b", "rc")) else 1,)


def _allowed(url: str) -> bool:
    return url.startswith("https://") and (urllib.parse.urlparse(url).hostname or "") in ALLOWED_HOSTS


class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    """Checks where a redirect goes BEFORE following it, so nothing but GitHub is ever contacted."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            host = urllib.parse.urlparse(newurl).hostname or newurl
            raise UpdateError(f"Download was redirected to an unexpected site ({host}).")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# Where Linux distributions keep the system's trusted certificates. The packaged app's own SSL
# library looks only where the build machine (Ubuntu) keeps them, which isn't where Fedora, openSUSE
# and others do. Using the system's own list (not one bundled into the app) keeps it up to date.
SYSTEM_CA_FILES = (
    "/etc/ssl/certs/ca-certificates.crt",                 # Debian, Ubuntu, Arch, Gentoo
    "/etc/pki/tls/certs/ca-bundle.crt",                   # Fedora, RHEL
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",  # Fedora, RHEL (newer)
    "/etc/ssl/ca-bundle.pem",                             # openSUSE
    "/etc/ssl/cert.pem",                                  # Alpine, Arch, Void
)


def _ssl_context(ca_files=SYSTEM_CA_FILES) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if IS_WINDOWS:   # Windows' own certificate store is always used
        return ctx
    paths = ssl.get_default_verify_paths()
    try:
        has_dir = bool(paths.capath and os.listdir(paths.capath))
    except OSError:
        has_dir = False
    if paths.cafile or has_dir:
        return ctx   # the default location works (or you pointed SSL_CERT_FILE / SSL_CERT_DIR somewhere)
    for f in ca_files:
        if os.path.isfile(f):
            ctx.load_verify_locations(cafile=f)
            break
    return ctx


def _get(url: str, max_bytes: int = 5 * 1024 * 1024) -> bytes:
    if not _allowed(url):
        raise UpdateError(f"Refusing to contact {urllib.parse.urlparse(url).hostname or url}.")
    req = urllib.request.Request(url, headers={"User-Agent": "SpotifyDucker-update-check",
                                               "Accept": "application/vnd.github+json"})
    opener = urllib.request.build_opener(
        _SafeRedirects, urllib.request.HTTPSHandler(context=_ssl_context()))
    with opener.open(req, timeout=TIMEOUT_S) as r:
        if not _allowed(r.geturl()):   # belt and braces: every hop was already checked above
            raise UpdateError("Download was redirected to an unexpected site.")
        chunks, total = [], 0
        while True:
            chunk = r.read(1024 * 1024)
            if not chunk:
                return b"".join(chunks)
            total += len(chunk)
            if total > max_bytes:
                raise UpdateError("The download is far bigger than expected, so it was stopped.")
            chunks.append(chunk)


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
        "zip_sig_url": assets.get(ZIP_ASSET + ".minisig", ""),
        "exe_url": assets.get(EXE_ASSET, ""),
        "exe_sha_url": assets.get(EXE_ASSET + ".sha256", ""),
    }
    log.write(f"Latest release is {tag or 'unknown'}; you have {__version__}.")
    return info


def signed_label(version: str) -> str:
    """The trusted comment every release file must be signed with: the file name and the version,
    e.g. "SpotifyDucker-win64.zip 0.5.1". It binds the signature to this file and this version,
    so an old signed download can't be passed off as a newer release (or the Linux file as Windows)."""
    return f"{ZIP_ASSET} {version}"


def _verified(url: str, sha_url: str, sig_url: str = "", version: str = "") -> bytes:
    if not url or not sha_url:
        raise UpdateError("That release is missing its download or SHA-256 file, so it won't be installed.")
    expected = _get(sha_url).decode("ascii", "replace").split()[0].strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise UpdateError("The release's SHA-256 file isn't valid.")
    blob = _get(url, MAX_DOWNLOAD)
    if hashlib.sha256(blob).hexdigest() != expected:
        log.write("Update download failed its SHA-256 check and was thrown away.")
        raise UpdateError("The download didn't match its SHA-256 fingerprint, so it was thrown away.")
    if UPDATE_PUBKEY:
        from .signing import SignatureError, verify
        if not sig_url:
            raise UpdateError("That release isn't signed by the publisher, so it won't be installed.")
        try:
            trusted = verify(blob, _get(sig_url).decode("utf-8", "replace"), UPDATE_PUBKEY)
        except SignatureError as exc:
            log.write(f"Update signature check failed: {exc}")
            raise UpdateError(str(exc)) from exc
        if trusted.strip() != signed_label(version):
            log.write(f"Update signature is for '{trusted}', not '{signed_label(version)}'; refused.")
            raise UpdateError("The update's signature is for a different file or version, so it won't be installed.")
        log.write(f"Update signature checked ({trusted}).")
    return blob


def install_dir():
    """The folder of the running .exe, if this is a packaged build and the folder is writable."""
    if not getattr(sys, "frozen", False):
        return None
    if IS_MAC:
        # Never rewrite files inside a signed .app bundle: the verified .dmg is saved to Downloads
        # instead, and you drag the new version into Applications.
        return None
    d = os.path.dirname(sys.executable)
    if is_single_file() and os.path.lexists(os.path.join(d, "_internal")):
        return None   # the single-file .exe sits next to another app's "_internal": don't touch it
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
            # Bandit B202 is a false positive: every entry was checked by _inside() above.
            z.extractall(dest)  # nosec B202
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
    blob = _verified(info.get("zip_url", ""), info.get("zip_sha_url", ""), info.get("zip_sig_url", ""),
                     info.get("version", ""))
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
    system_library_path(env)   # Linux: not our bundled libraries
    return env


def can_self_install(path: str) -> bool:
    return os.path.basename(path) == EXE_NAME and os.path.isfile(path) and install_dir() is not None


def install_and_restart(staged_exe: str) -> None:
    """Start the staged copy; it finishes the install after this copy quits."""
    subprocess.Popen([staged_exe, "--apply-update", install_dir(), "--exe-name", os.path.basename(sys.executable),
                      "--wait-for-pid", str(os.getpid())],
                     close_fds=True, env=_clean_env())


def target_exe_name(name: str | None) -> str:
    """The file name the app has now (a download may be renamed, e.g. "SpotifyDucker (1).exe"), so
    the update replaces it rather than leaving it behind. Anything odd falls back to the usual name."""
    if not name or name != os.path.basename(name) or name in (".", "..") or "/" in name or "\\" in name:
        return EXE_NAME
    if IS_WINDOWS and not name.lower().endswith(".exe"):
        return EXE_NAME
    if name.lower().startswith("_internal"):
        return EXE_NAME
    return name


# ---------------------------------------------------------------- run by the new copy
def _retry(fn, *args, tries=20):
    for i in range(tries):
        try:
            return fn(*args)
        except OSError:
            if i == tries - 1:
                raise
            time.sleep(0.5)


def _remove(path: str) -> None:
    if os.path.isdir(path) and not os.path.islink(path):
        _retry(shutil.rmtree, path)
    elif os.path.lexists(path):
        _retry(os.remove, path)


def _swap_in(target_dir: str, src_internal: str, src_exe: str, exe_name: str = EXE_NAME) -> None:
    """Install without ever leaving a half-deleted app behind:
    copy the new files next to the old ones (*.new), move the old ones aside (*.old), move the new
    ones into place, and only then delete the old ones. If anything fails, the old ones go back."""
    internal = os.path.join(target_dir, "_internal")
    exe = os.path.join(target_dir, exe_name)
    new_internal, old_internal = internal + ".new", internal + ".old"
    new_exe, old_exe = exe + ".new", exe + ".old"
    for leftover in (new_internal, new_exe, old_internal, old_exe):   # from an earlier, interrupted try
        _remove(leftover)

    # 1. Copy. Failing here changes nothing about the installed app.
    try:
        _retry(lambda: shutil.copytree(src_internal, new_internal, symlinks=True, dirs_exist_ok=True))
        _retry(shutil.copy2, src_exe, new_exe)
    except Exception:
        for p in (new_internal, new_exe):
            try:
                _remove(p)
            except OSError:
                pass
        raise

    # 2. Swap with renames, remembering what was moved so it can be put back.
    moved = []
    try:
        if os.path.lexists(internal):
            _retry(os.rename, internal, old_internal)
            moved.append((old_internal, internal))
        if os.path.lexists(exe):
            _retry(os.rename, exe, old_exe)
            moved.append((old_exe, exe))
        _retry(os.rename, new_internal, internal)
        moved.append(("new", internal))
        _retry(os.rename, new_exe, exe)
    except Exception:
        log.write("Swapping in the update failed; putting the old version back.")
        for old, cur in reversed(moved):
            try:
                if old == "new":
                    _retry(os.rename, cur, new_internal)
                else:
                    if os.path.lexists(cur):
                        _remove(cur)
                    _retry(os.rename, old, cur)
            except Exception as exc:
                log.write(f"Couldn't put {cur} back: {exc!r}")
        for p in (new_internal, new_exe):
            try:
                _remove(p)
            except OSError:
                pass
        raise

    # 3. The new version is in place; the old copy is no longer needed.
    for p in (old_internal, old_exe):
        try:
            _remove(p)
        except OSError as exc:   # cleaned up on the next start instead
            log.write(f"Couldn't delete {p} yet: {exc!r}")


def apply_update(target_dir: str, exe_name: str | None = None) -> None:
    """Runs from the staging folder: install this new version into the app's folder, then start it.
    If installing fails, the old version is kept (or put back) and started again instead."""
    src_dir = os.path.dirname(sys.executable)
    exe_name = target_exe_name(exe_name)
    log.write(f"Installing the update into {target_dir} as {exe_name}.")
    try:
        _swap_in(target_dir, os.path.join(src_dir, "_internal"), sys.executable, exe_name)
    except Exception as exc:
        log.write(f"Installing the update failed, keeping the current version: {exc!r}")
        old = os.path.join(target_dir, exe_name)
        if os.path.isfile(old):
            subprocess.Popen([old], close_fds=True, env=_clean_env())
        raise
    stage = os.path.dirname(src_dir)
    subprocess.Popen([os.path.join(target_dir, exe_name), "--cleanup-staging", stage],
                     close_fds=True, env=_clean_env())
    log.write("Update installed; starting the new version.")


def cleanup_staging(stage: str) -> None:
    """Delete the staging folder left by an update (only inside our own staging root)."""
    here = install_dir()
    if here:   # leftovers from an update whose old files were still locked
        for p in (os.path.join(here, "_internal.old"), os.path.join(here, target_exe_name(os.path.basename(sys.executable)) + ".old")):
            try:
                _remove(p)
            except OSError as exc:
                log.write(f"Couldn't delete {p}: {exc!r}")
    root = os.path.realpath(staging_root())
    stage = os.path.realpath(stage)
    if stage.startswith(root + os.sep):
        for _ in range(20):
            shutil.rmtree(stage, ignore_errors=True)
            if not os.path.exists(stage):
                break
            time.sleep(0.5)
