"""Small Windows helpers: the on/off hotkey, start with Windows, and single instance.

* Hotkey uses RegisterHotKey: Windows tells us only when that exact key combo is pressed.
  No keyboard hook, so the app never sees any other keys you type.
* "Start with Windows" writes one value under the current user's Run key (HKCU), so it
  needs no admin rights and affects only your account.
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
from ctypes import wintypes

from . import log

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "SpotifyDucker"

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012

_MODS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT,
         "shift": MOD_SHIFT, "win": MOD_WIN}


def parse_hotkey(text: str):
    """'ctrl+alt+m' -> (modifiers, virtual key) or None."""
    mods, vk = 0, None
    for part in [p.strip().lower() for p in (text or "").split("+") if p.strip()]:
        if part in _MODS:
            mods |= _MODS[part]
        elif len(part) == 1 and part.isascii() and part.isalnum():   # A-Z, 0-9 (not ß, é, ...)
            vk = ord(part.upper())
        elif part.startswith("f") and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            vk = 0x70 + int(part[1:]) - 1
        else:
            return None
    if vk is None or mods == 0:
        return None
    return mods, vk


class Hotkey:
    def __init__(self, text: str, callback):
        self.text, self.callback = text, callback
        self._thread = None
        self._tid = None
        self.ok = False

    def start(self):
        parsed = parse_hotkey(self.text)
        if parsed is None:
            log.write(f"Hotkey '{self.text}' isn't valid; skipping it.")
            return
        ready = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(parsed, ready), daemon=True)
        self._thread.start()
        ready.wait(2)

    def _loop(self, parsed, ready):
        user32 = ctypes.windll.user32
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        mods, vk = parsed
        self.ok = bool(user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk))
        if not self.ok:
            log.write(f"Hotkey '{self.text}' is already used by another app.")
            self._tid = None   # this thread ends now; Windows may give its ID to another program's thread
        ready.set()
        if not self.ok:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                try:
                    self.callback()
                except Exception as exc:
                    log.write(f"Hotkey action failed: {exc!r}")
        user32.UnregisterHotKey(None, 1)

    def stop(self):
        if self._tid:
            ctypes.windll.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        if self._thread:
            self._thread.join(1)
        self._thread = self._tid = None


def _launch_command() -> str:
    if getattr(sys, "frozen", False):  # packaged .exe
        return f'"{sys.executable}"'
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    # From source, "-m ducker" only works inside the project folder, and sign-in starts it elsewhere.
    run = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run.pyw")
    return f'"{pyw}" "{run}"'


def get_start_with_windows() -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_VALUE)
            return True
    except OSError:
        return False


def set_start_with_windows(on: bool) -> bool:
    """Returns False if it couldn't be changed (already logged)."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, _launch_command())
            else:
                try:
                    winreg.DeleteValue(k, RUN_VALUE)
                except FileNotFoundError:
                    pass
    except OSError as exc:
        log.write(f"Couldn't change start-with-Windows: {exc!r}")
        return False
    return True


_mutex = None
_k32 = None


def _kernel32():
    """Our own kernel32 handle: use_last_error=True so GetLastError is captured right after each
    call (a separate GetLastError call can see a value Python itself overwrote in between)."""
    global _k32
    if _k32 is None:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateMutexW.restype = wintypes.HANDLE
        k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        _k32 = k
    return _k32


def already_running() -> bool:
    global _mutex
    k32 = _kernel32()
    _mutex = k32.CreateMutexW(None, False, "Local\\SpotifyDucker.SingleInstance")
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


def wait_for_pid(pid: int, timeout_s: float = 15) -> None:
    SYNCHRONIZE = 0x00100000
    k32 = _kernel32()
    h = k32.OpenProcess(SYNCHRONIZE, False, pid)
    if h:
        k32.WaitForSingleObject(h, int(timeout_s * 1000))
        k32.CloseHandle(h)
