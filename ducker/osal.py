"""Picks the Windows or Linux version of each system-specific piece."""
from __future__ import annotations

import os
import sys

IS_WINDOWS = sys.platform == "win32"
STARTUP_LABEL = "Start with Windows" if IS_WINDOWS else "Start at login"
HOTKEY_SUPPORTED = IS_WINDOWS
EXE_NAME = "SpotifyDucker.exe" if IS_WINDOWS else "SpotifyDucker"
RELEASE_ASSET = "SpotifyDucker-win64.zip" if IS_WINDOWS else "SpotifyDucker-linux-x64.tar.gz"

if IS_WINDOWS:
    from .winextras import (Hotkey, already_running, get_start_with_windows,  # noqa: F401
                            set_start_with_windows, wait_for_pid)

    def open_path(path: str) -> None:
        os.startfile(path)  # type: ignore[attr-defined]

    def play_wav_bytes(data: bytes) -> None:
        import winsound
        winsound.PlaySound(data, winsound.SND_MEMORY)
else:
    from .linux.system import (Hotkey, already_running, get_start_with_windows,  # noqa: F401
                               open_path, play_wav_bytes, set_start_with_windows, wait_for_pid)


def make_audio_backend(store):
    if IS_WINDOWS:
        from .audio import AudioBackend
        return AudioBackend()
    from .linux.audio import AudioBackend
    return AudioBackend(strict_getter=lambda: store.current.linux_strict_meter)


def make_media():
    if IS_WINDOWS:
        from .media import MediaControl
    else:
        from .linux.media import MediaControl
    return MediaControl()
