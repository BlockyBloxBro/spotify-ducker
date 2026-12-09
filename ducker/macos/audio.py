"""macOS audio sessions through Core Audio's process list (macOS 14 Sonoma or newer).

What this touches, and nothing more:
  * the list of processes that are using Core Audio (kAudioHardwarePropertyProcessObjectList)
  * for each one: its PID, bundle id, and whether its audio output is running right now

That's all metadata. No audio is captured, no tap is created, and macOS shows no permission
prompt for it. The trade-off is the same as Strict mode on Linux: an app counts as "playing"
whenever its output is running, rather than by how loud it is.

Volume: macOS has no per-app mixer, so only music players with AppleScript volume control
(Spotify, Apple Music; see players.py) can be lowered. Other apps' get_volume() returns None.
"""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import POINTER, byref, c_char_p, c_int32, c_uint32, c_void_p

import psutil

from .. import log
from . import players


def _fourcc(code: str) -> int:
    return int.from_bytes(code.encode("ascii"), "big")


SYSTEM_OBJECT = 1
SCOPE_GLOBAL = _fourcc("glob")
ELEMENT_MAIN = 0
PROCESS_LIST = _fourcc("prs#")         # kAudioHardwarePropertyProcessObjectList
PROCESS_PID = _fourcc("ppid")          # kAudioProcessPropertyPID
PROCESS_BUNDLE = _fourcc("pbid")       # kAudioProcessPropertyBundleID
PROCESS_RUNNING_OUT = _fourcc("piro")  # kAudioProcessPropertyIsRunningOutput
UTF8 = 0x08000100                      # kCFStringEncodingUTF8

PEAK_CACHE_S = 0.015

# Best-effort: processes that play alerts, notification sounds or speech for the system.
SYSTEM_BUNDLES = {"com.apple.systemsoundserverd", "com.apple.notificationcenterui",
                  "com.apple.UserNotificationCenter", "com.apple.VoiceOver", "com.apple.speech.synthesisserver"}
# Helper processes that make sound on behalf of an app that isn't their parent bundle.
BUNDLE_NAMES = {"com.apple.WebKit.GPU": "Safari", "com.apple.WebKit.WebContent": "Safari"}


class _Addr(ctypes.Structure):
    _fields_ = [("mSelector", c_uint32), ("mScope", c_uint32), ("mElement", c_uint32)]


def _load():
    ca = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    ca.AudioObjectHasProperty.argtypes = [c_uint32, POINTER(_Addr)]
    ca.AudioObjectHasProperty.restype = ctypes.c_bool
    ca.AudioObjectGetPropertyDataSize.argtypes = [c_uint32, POINTER(_Addr), c_uint32, c_void_p, POINTER(c_uint32)]
    ca.AudioObjectGetPropertyDataSize.restype = c_int32
    ca.AudioObjectGetPropertyData.argtypes = [c_uint32, POINTER(_Addr), c_uint32, c_void_p,
                                              POINTER(c_uint32), c_void_p]
    ca.AudioObjectGetPropertyData.restype = c_int32
    cf.CFStringGetCString.argtypes = [c_void_p, c_char_p, ctypes.c_long, c_uint32]
    cf.CFStringGetCString.restype = ctypes.c_bool
    cf.CFRelease.argtypes = [c_void_p]
    return ca, cf


class CoreAudio:
    def __init__(self):
        self.ca, self.cf = _load()
        if not self.ca.AudioObjectHasProperty(SYSTEM_OBJECT, byref(self._addr(PROCESS_LIST))):
            raise RuntimeError("This Mac doesn't list audio processes; Spotify Ducker needs macOS 14 or newer.")

    @staticmethod
    def _addr(sel: int) -> _Addr:
        return _Addr(sel, SCOPE_GLOBAL, ELEMENT_MAIN)

    def processes(self) -> list[int]:
        addr, size = self._addr(PROCESS_LIST), c_uint32(0)
        if self.ca.AudioObjectGetPropertyDataSize(SYSTEM_OBJECT, byref(addr), 0, None, byref(size)):
            return []
        ids = (c_uint32 * (size.value // 4))()
        if self.ca.AudioObjectGetPropertyData(SYSTEM_OBJECT, byref(addr), 0, None, byref(size), ids):
            return []
        return list(ids[: size.value // 4])

    def _u32(self, obj: int, sel: int) -> int | None:
        out, size = c_uint32(0), c_uint32(4)
        err = self.ca.AudioObjectGetPropertyData(obj, byref(self._addr(sel)), 0, None, byref(size), byref(out))
        return None if err else out.value

    def pid(self, obj: int) -> int | None:
        value = self._u32(obj, PROCESS_PID)
        return None if value is None else ctypes.c_int32(value).value

    def running_output(self, obj: int) -> bool:
        return bool(self._u32(obj, PROCESS_RUNNING_OUT))

    def bundle_id(self, obj: int) -> str:
        ref, size = c_void_p(), c_uint32(ctypes.sizeof(c_void_p))
        if self.ca.AudioObjectGetPropertyData(obj, byref(self._addr(PROCESS_BUNDLE)), 0, None,
                                              byref(size), byref(ref)) or not ref.value:
            return ""
        try:
            buf = ctypes.create_string_buffer(512)
            return buf.value.decode("utf-8") if self.cf.CFStringGetCString(ref, buf, 512, UTF8) else ""
        finally:
            self.cf.CFRelease(ref)   # Core Audio hands back a CFString we own


def app_name(pid: int, bundle: str) -> tuple[str, str]:
    """(display name, executable path). Helpers like "Google Chrome Helper (Renderer)" live inside
    the main app's bundle, so the outermost "Something.app" in the path names the app."""
    exe = ""
    try:
        exe = psutil.Process(pid).exe()
    except (psutil.Error, OSError):
        pass
    if bundle in BUNDLE_NAMES:
        return BUNDLE_NAMES[bundle], exe
    for part in exe.split("/"):
        if part.endswith(".app"):
            name = part[:-4]
            return ("Apple Music" if bundle == "com.apple.Music" else name), exe
    try:
        return psutil.Process(pid).name(), exe
    except (psutil.Error, OSError):
        return bundle or f"process {pid}", exe


class Session:
    """One app. Several processes of the same app (Chrome's helpers) are merged into one session."""

    def __init__(self, backend, name, exe_path, objects, is_system):
        self._b, self.name, self.exe_path, self.is_system = backend, name, exe_path, is_system
        self.key = f"ca|{name}"
        self._objects = objects
        self._bundle = players.bundle_for(name)
        self._peak, self._peak_at = 0.0, -1.0

    def peak(self) -> float:
        now = time.monotonic()
        if now - self._peak_at >= PEAK_CACHE_S:
            self._peak = 1.0 if any(self._b.ca.running_output(o) for o in self._objects) else 0.0
            self._peak_at = now
        return self._peak

    def debug(self) -> dict:
        return {"objects": self._objects, "running": self.peak(), "volume": self.get_volume()}

    def get_volume(self):
        return self._b.volumes.get(self._bundle) if self._bundle else None

    def set_volume(self, v: float) -> bool:
        if not self._bundle:
            return False
        self._b.volumes.set(self._bundle, v)
        return True


class AudioBackend:
    """Use on one thread only (the engine thread)."""

    def __init__(self, strict_getter=lambda: True):
        self.ca = CoreAudio()
        self.volumes = players.VolumeCache()
        self._me = os.getpid()
        self._names: dict[int, tuple[str, str, str]] = {}   # object id -> (name, exe, bundle)
        log.write("macOS: watching Core Audio's process list (no audio is captured).")

    def list_sessions(self) -> list:
        objs = self.ca.processes()
        live = set(objs)
        for gone in [o for o in self._names if o not in live]:
            del self._names[gone]
        groups: dict[str, list] = {}
        for obj in objs:
            info = self._names.get(obj)
            if info is None:
                pid = self.ca.pid(obj)
                if pid is None or pid == self._me:
                    continue
                bundle = self.ca.bundle_id(obj)
                info = self._names[obj] = (*app_name(pid, bundle), bundle)
            name, exe, bundle = info
            groups.setdefault(name, [exe, bundle in SYSTEM_BUNDLES, []])[2].append(obj)
        out = []
        for name, (exe, is_system, members) in groups.items():
            # Core Audio lists every process that ever opened audio; show only ones playing now,
            # plus music players (they must stay listed while paused so they can be resumed).
            bundle = players.bundle_for(name)
            if bundle:
                self.volumes.watch(bundle)
            if bundle or any(self.ca.running_output(o) for o in members):
                out.append(Session(self, name, exe, members, is_system))
        return out

    def close(self) -> None:
        self.volumes.close()
