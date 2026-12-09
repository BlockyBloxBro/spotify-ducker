"""Picks the Windows, macOS or Linux version of each system-specific piece."""
from __future__ import annotations

import os
import sys

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
STARTUP_LABEL = "Start with Windows" if IS_WINDOWS else "Start at login"
HOTKEY_SUPPORTED = IS_WINDOWS
EXE_NAME = "SpotifyDucker.exe" if IS_WINDOWS else "SpotifyDucker"
OS_NAME = "Windows" if IS_WINDOWS else "macOS" if IS_MAC else "Linux"
# Words the windows show, so each system gets its own instructions.
ICON_HOME = ("Spotify Ducker lives in the menu bar. Click the icon" if IS_MAC
             else "Spotify Ducker lives by the clock. Right-click the icon")
TRAY_MENU = "the menu bar icon" if IS_MAC else "the tray menu"
RUNS_QUIETLY = "runs quietly in the menu bar" if IS_MAC else "runs quietly in the tray"
DATA_FOLDER = ("your Library folder (~/Library/Application Support/SpotifyDucker)" if IS_MAC
               else "your AppData folder" if IS_WINDOWS else "~/.config/SpotifyDucker")
THIS_COMPUTER = "this Mac" if IS_MAC else "this PC"
SYSTEM_SOUNDS_LABEL = f"Ignore {OS_NAME} system sounds"
HOTKEY_NOTE = ("Not available on macOS yet. Use the menu bar icon." if IS_MAC
               else "Windows only. On Linux, use the tray menu.")
BROWSE_APP = "Browse for .exe..." if IS_WINDOWS else "Browse for app..."
UI_FONT = "Segoe UI" if IS_WINDOWS else "Helvetica Neue" if IS_MAC else "TkDefaultFont"


def pick_title(what: str) -> str:
    """'the game' -> "Pick the game's .exe" on Windows, "Pick the game" elsewhere."""
    return f"Pick {what}'s .exe" if IS_WINDOWS else f"Pick {what}"


def program_types() -> tuple[str, list]:
    """Where the Browse dialog starts and which files it offers."""
    if IS_WINDOWS:
        return os.environ.get("ProgramFiles", os.path.expanduser("~")), [("Programs", "*.exe"), ("All files", "*.*")]
    if IS_MAC:
        return "/Applications", [("Applications", "*.app"), ("All files", "*")]
    return ("/usr/bin" if os.path.isdir("/usr/bin") else os.path.expanduser("~")), [("All files", "*")]


def _mac_asset() -> str:
    # Releases ship an Apple Silicon build only. An Intel Mac asks for a file that no release has,
    # so "Check for updates" says the download is missing instead of fetching an app that can't run.
    import platform
    return "SpotifyDucker-macos-arm64.dmg" if platform.machine() == "arm64" else "SpotifyDucker-macos-x64.dmg"


RELEASE_ASSET = ("SpotifyDucker-win64.zip" if IS_WINDOWS else
                 _mac_asset() if IS_MAC else "SpotifyDucker-linux-x64.tar.gz")


def is_single_file() -> bool:
    """The single-file .exe (kept for 0.2.0 updates) unpacks itself into a temporary folder elsewhere,
    so an "_internal" folder next to it isn't ours (PyInstaller apps all use that name)."""
    unpacked = getattr(sys, "_MEIPASS", None)
    if not getattr(sys, "frozen", False) or not unpacked:
        return False
    here = os.path.normcase(os.path.dirname(os.path.abspath(sys.executable)))
    return not os.path.normcase(os.path.abspath(unpacked)).startswith(here + os.sep)

if IS_WINDOWS:
    from .winextras import Hotkey, already_running, get_start_with_windows, set_start_with_windows, wait_for_pid

    def open_path(path: str) -> None:
        os.startfile(path)  # type: ignore[attr-defined]

    def play_wav_bytes(data: bytes) -> None:
        import winsound
        winsound.PlaySound(data, winsound.SND_MEMORY)
elif IS_MAC:
    from .macos.system import (
        Hotkey,
        already_running,
        get_start_with_windows,
        open_path,
        play_wav_bytes,
        set_start_with_windows,
        wait_for_pid,
    )
else:
    from .linux.system import (  # noqa: F401
        Hotkey,
        already_running,
        get_start_with_windows,
        open_path,
        play_wav_bytes,
        set_start_with_windows,
        wait_for_pid,
    )


def make_audio_backend(store):
    if IS_WINDOWS:
        from .audio import AudioBackend
        return AudioBackend()
    if IS_MAC:
        from .macos.audio import AudioBackend as MacBackend
        return MacBackend()
    from .linux.audio import AudioBackend
    return AudioBackend(strict_getter=lambda: store.current.linux_strict_meter)


def make_media():
    if IS_WINDOWS:
        from .media import MediaControl
    elif IS_MAC:
        from .macos.media import MediaControl
    else:
        from .linux.media import MediaControl
    return MediaControl()
