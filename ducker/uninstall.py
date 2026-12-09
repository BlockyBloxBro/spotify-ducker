"""Full uninstall and "start over" for the app.

Everything the app ever writes on its own lives in a few places, all owned by the current user:
  * the settings folder: %APPDATA%\\SpotifyDucker (Linux: ~/.config/SpotifyDucker), which holds
    settings.json, settings.json.bad / .tmp, log.txt and log.txt.old
  * the cache folder: %LOCALAPPDATA%\\SpotifyDucker (Linux: ~/.cache/SpotifyDucker), which holds
    update staging and, on Linux, the single-instance lock if $XDG_RUNTIME_DIR isn't available
  * the Linux single-instance lock in $XDG_RUNTIME_DIR
  * the start-at-sign-in entry: one value in HKCU\\...\\Run (Linux: ~/.config/autostart/spotify-ducker.desktop)
  * the program files, only when running the packaged app: SpotifyDucker(.exe) and _internal
    (plus any *.old / *.new an update left behind) in the app's own folder
  * macOS: ~/Library/Application Support/SpotifyDucker, ~/Library/Caches/SpotifyDucker, the lock in
    $TMPDIR, the LaunchAgent in ~/Library/LaunchAgents, and the "Spotify Ducker.app" bundle itself

Nothing here needs admin rights. Only those exact names are removed: a folder is deleted only if
its name is SpotifyDucker, and the program folder itself is removed only once it is empty, so
anything else you keep next to the app is never touched. Files you saved yourself, such as exported
settings or downloaded update zips in Downloads, are left alone.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

from .osal import is_single_file
from .settings import APP_NAME, app_folder

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
BUNDLE_ID = "io.github.blockybloxbro.SpotifyDucker"
EXE_NAME = "SpotifyDucker.exe" if IS_WINDOWS else "SpotifyDucker"


def cache_folder() -> str:
    """Windows: %LOCALAPPDATA%\\SpotifyDucker. Linux: ~/.cache/SpotifyDucker."""
    if IS_MAC:
        return os.path.join(os.path.expanduser("~/Library/Caches"), APP_NAME)
    if IS_WINDOWS:
        import tempfile
        base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, APP_NAME)


def data_folders() -> list[str]:
    return [app_folder(), cache_folder()]


def extra_files() -> list[str]:
    files = []
    run_dir = os.environ.get("XDG_RUNTIME_DIR")
    if IS_MAC:
        import tempfile
        files.append(os.path.join(tempfile.gettempdir(), "spotify-ducker.lock"))
    elif not IS_WINDOWS and run_dir:
        files.append(os.path.join(run_dir, "spotify-ducker.lock"))
    return files


def program_folder() -> str | None:
    """The folder of the packaged app, or None when running from source (nothing to delete then)."""
    if not getattr(sys, "frozen", False):
        return None
    if IS_MAC:
        return mac_bundle()
    d = os.path.dirname(os.path.abspath(sys.executable))
    if os.path.isdir(os.path.join(d, "_internal")) or is_single_file():
        return d
    return None   # not a layout we ship: don't guess


def mac_bundle() -> str | None:
    """The running "Spotify Ducker.app", only if it really is ours (its Info.plist names our bundle id)
    and it isn't on a read-only .dmg. Anything else: don't guess, delete nothing."""
    import plistlib
    exe = os.path.realpath(sys.executable)
    macos_dir = os.path.dirname(exe)
    contents = os.path.dirname(macos_dir)
    bundle = os.path.dirname(contents)
    if (os.path.basename(macos_dir) != "MacOS" or os.path.basename(contents) != "Contents"
            or not bundle.endswith(".app") or bundle.startswith("/Volumes/")):
        return None
    try:
        with open(os.path.join(contents, "Info.plist"), "rb") as f:
            if plistlib.load(f).get("CFBundleIdentifier") != BUNDLE_ID:
                return None
    except (OSError, ValueError):
        return None
    return bundle


def program_items(folder: str) -> list[str]:
    """Exactly the files and folders the app ships with, plus update leftovers."""
    if IS_MAC:
        return [folder] if folder == mac_bundle() else []   # the whole .app, and nothing next to it
    ours = [EXE_NAME] if is_single_file() else [EXE_NAME, "_internal"]   # else another app's folder
    names = ours + [n + suffix for n in ours for suffix in (".old", ".new")]
    if getattr(sys, "frozen", False):
        own = os.path.basename(sys.executable)   # a download may be renamed, e.g. "SpotifyDucker (1).exe"
        if os.path.normcase(os.path.dirname(os.path.abspath(sys.executable))) == os.path.normcase(
                os.path.abspath(folder)) and own not in names:
            names.append(own)
    return [os.path.join(folder, n) for n in names if os.path.lexists(os.path.join(folder, n))]


def _remove(path: str) -> None:
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.remove(path)


def remove_user_data(set_startup=None, include_cache: bool = True) -> list[str]:
    """Delete settings, logs, the start-at-sign-in entry and (with include_cache) the cache folder and
    lock file. Returns a list of things that couldn't be removed (empty when everything went)."""
    failed = []
    if set_startup is not None:
        try:
            if set_startup(False) is False:   # it logs and returns False rather than raising
                failed.append("start-at-sign-in entry (couldn't be removed)")
        except Exception as exc:
            failed.append(f"start-at-sign-in entry ({exc})")
    for folder in data_folders() if include_cache else [app_folder()]:
        if os.path.basename(os.path.normpath(folder)) != APP_NAME:
            failed.append(f"{folder} (unexpected name, left alone)")
            continue
        try:
            _remove(folder)
        except OSError as exc:
            failed.append(f"{folder} ({exc.strerror or exc})")
    for f in extra_files() if include_cache else []:
        try:
            _remove(f)
        except OSError as exc:
            failed.append(f"{f} ({exc.strerror or exc})")
    return failed


def finished_message(failed: list[str], folder: str | None, later: bool) -> str:
    """What to tell the user. `later` means the program files go once the message is closed (Windows)."""
    if failed:
        text = ("Spotify Ducker has been removed, except for these, which you can delete yourself:\n\n"
                + "\n".join(failed))
    else:
        text = "Spotify Ducker has been removed from " + ("this Mac" if IS_MAC else "this PC") + ", including its settings."
    if later:
        text += "\n\nThe program files will disappear a moment after this message closes."
    elif folder is None:
        text += "\n\nYou ran it from source code, so that folder was left as it is."
    return text


def remove_program_files(folder: str) -> list[str]:
    """Delete the app's own files. On Linux a running program can delete itself, so this happens now.
    On Windows the .exe is locked while it runs, so a small hidden PowerShell helper waits for this
    process to end and then deletes the same exact items (paths are handed over in environment
    variables, never pasted into a command line)."""
    items = program_items(folder)
    if not IS_WINDOWS:
        failed = []
        for p in items:
            try:
                _remove(p)
            except OSError as exc:
                failed.append(f"{p} ({exc.strerror or exc})")
        try:
            os.rmdir(folder)   # only if it's now empty
        except OSError:
            pass
        return failed

    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "Wait-Process -Id ([int]$env:SD_PID) -Timeout 30;"
        "$items = $env:SD_ITEMS -split [char]10;"
        "for ($i = 0; $i -lt 20; $i++) {"
        "  foreach ($p in $items) { if ($p) { Remove-Item -LiteralPath $p -Recurse -Force } };"
        "  if (-not ($items | Where-Object { $_ -and (Test-Path -LiteralPath $_) })) { break };"
        "  Start-Sleep -Milliseconds 500 };"
        "if (-not (Get-ChildItem -LiteralPath $env:SD_DIR -Force)) { Remove-Item -LiteralPath $env:SD_DIR -Force }"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEIPASS"))}
    env.update(SD_PID=str(os.getpid()), SD_ITEMS="\n".join(items), SD_DIR=folder)
    windir = os.environ.get("SystemRoot") or r"C:\Windows"
    ps = os.path.join(windir, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    CREATE_NO_WINDOW = 0x08000000
    try:
        subprocess.Popen([ps, "-NoProfile", "-NonInteractive",
                          "-Command", script],
                         env=env, cwd=os.path.dirname(folder) or None, close_fds=True,
                         creationflags=CREATE_NO_WINDOW)
    except OSError as exc:
        return [f"{folder} (couldn't start the cleanup helper: {exc}); delete this folder yourself"]
    return []
