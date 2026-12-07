"""Reads the Windows volume mixer through the Core Audio session API (via pycaw/comtypes).

What this touches, and nothing more:
  * the list of output devices and the audio sessions on them (what the volume mixer shows)
  * each session's level meter (a single number: how loud it is right now)
  * the per-app volume of music players, to lower and restore it
It never opens a recording stream, never reads audio samples and never uses microphones.
Process names (and, for game detection, the .exe path) are looked up only for apps that
already have an audio session.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

import comtypes
from comtypes import CLSCTX_ALL
from pycaw.api.audioclient import ISimpleAudioVolume
from pycaw.api.audiopolicy import IAudioSessionControl2, IAudioSessionManager2
from pycaw.api.endpointvolume import IAudioMeterInformation
from pycaw.api.mmdeviceapi import IMMDeviceEnumerator
from pycaw.constants import CLSID_MMDeviceEnumerator

from . import log

E_RENDER = 0
DEVICE_STATE_ACTIVE = 0x1
STATE_EXPIRED = 2

# Only the "limited information" right: enough to read a process's name and path.
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]


def exe_path_for_pid(pid: int) -> str:
    h = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        _k32.CloseHandle(h)


class Session:
    def __init__(self, key, name, exe_path, is_system, ctl2, pid=0, device=""):
        self.key, self.name, self.exe_path, self.is_system = key, name, exe_path, is_system
        self.pid = pid
        self.device = device   # Windows remembers an app's volume separately for each output device
        self._ctl = ctl2
        self._meter = None
        self._vol = None

    def raw_peak(self) -> float:
        """The session's meter as Windows reports it. Windows measures it BEFORE the app's own
        volume (the volume mixer slider). Some players' in-app sliders don't use that volume at all."""
        try:
            if self._meter is None:
                self._meter = self._ctl.QueryInterface(IAudioMeterInformation)
            return float(self._meter.GetPeakValue())
        except Exception:
            return 0.0

    def peak(self) -> float:
        """How loud the app actually is: the meter times the app's volume, and 0 when muted."""
        value = self.raw_peak()
        if value > 0.0:
            try:
                vol = self._volume_iface()
                if vol.GetMute():
                    return 0.0
                value *= max(0.0, min(1.0, float(vol.GetMasterVolume())))
            except Exception:   # session just closed: use the meter reading as is
                pass
        return value

    def debug(self) -> dict:
        """Raw readings for "Copy debug info" (Settings > Playing now). Errors are shown, not hidden."""
        d = {"pid": self.pid, "session": self.key.split("|")[-1][-60:]}
        try:
            d["state"] = {0: "inactive", 1: "active", 2: "expired"}.get(int(self._ctl.GetState()), "?")
        except Exception as exc:
            d["state"] = f"error {exc!r}"
        try:
            if self._meter is None:
                self._meter = self._ctl.QueryInterface(IAudioMeterInformation)
            d["raw"] = float(self._meter.GetPeakValue())
        except Exception as exc:
            d["raw"] = f"error {exc!r}"
        try:
            vol = self._volume_iface()
            d["volume"] = float(vol.GetMasterVolume())
            d["mute"] = bool(vol.GetMute())
        except Exception as exc:
            d["volume"] = f"error {exc!r}"
        d["shown"] = self.peak()
        return d

    def _volume_iface(self):
        if self._vol is None:
            self._vol = self._ctl.QueryInterface(ISimpleAudioVolume)
        return self._vol

    def get_volume(self):
        try:
            return float(self._volume_iface().GetMasterVolume())
        except Exception:
            return None

    def set_volume(self, v: float) -> bool:
        try:
            self._volume_iface().SetMasterVolume(max(0.0, min(1.0, float(v))), None)
            return True
        except Exception:
            return False


class AudioBackend:
    """Create and use this on one thread only (COM objects are tied to their thread)."""

    DEVICE_REFRESH_S = 10

    def __init__(self):
        comtypes.CoInitialize()
        self._enum = comtypes.CoCreateInstance(
            CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, comtypes.CLSCTX_INPROC_SERVER)
        self._managers: list[tuple[str, object]] = []
        self._devices_age = 1e9
        self._names: dict[int, tuple[str, str]] = {}
        self._out_meter = None

    def output_level(self):
        """The default speakers' overall level meter (all apps mixed; the same meter the Windows
        volume flyout shows). Unlike the per-app meters, this one includes a player's own in-app
        volume slider. Returns a float, or an "error ..." string."""
        try:
            if self._out_meter is None:
                dev = self._enum.GetDefaultAudioEndpoint(E_RENDER, 1)  # eMultimedia
                self._out_meter = dev.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None).QueryInterface(
                    IAudioMeterInformation)
            return float(self._out_meter.GetPeakValue())
        except Exception as exc:
            self._out_meter = None
            return f"error {exc!r}"

    debug_output_level = output_level

    def _refresh_devices(self):
        self._out_meter = None   # the default speakers may have changed; reopen on next use
        managers = []
        try:
            coll = self._enum.EnumAudioEndpoints(E_RENDER, DEVICE_STATE_ACTIVE)
            for i in range(coll.GetCount()):
                dev = coll.Item(i)
                try:
                    mgr = dev.Activate(IAudioSessionManager2._iid_, CLSCTX_ALL, None)
                    managers.append((dev.GetId(), mgr.QueryInterface(IAudioSessionManager2)))
                except Exception as exc:
                    log.write(f"Skipping an output device: {exc!r}")
        except Exception as exc:
            log.write(f"Could not list output devices: {exc!r}")
        self._managers = managers
        self._devices_age = 0

    def _name_for(self, pid: int) -> tuple[str, str]:
        if pid in self._names:
            return self._names[pid]
        path = exe_path_for_pid(pid)
        name = path.replace("/", "\\").split("\\")[-1] if path else f"pid {pid}"
        if name.lower().endswith(".exe"):
            name = name[:-4]
        self._names[pid] = (name, path)
        return name, path

    def list_sessions(self) -> list[Session]:
        self._devices_age += 1
        if not self._managers or self._devices_age >= self.DEVICE_REFRESH_S:
            self._refresh_devices()
        out, live = [], set()
        failed = False
        for dev_id, mgr in self._managers:
            try:
                en = mgr.GetSessionEnumerator()
                for i in range(en.GetCount()):
                    ctl = en.GetSession(i)
                    if ctl is None:
                        continue
                    ctl2 = ctl.QueryInterface(IAudioSessionControl2)
                    if ctl2.GetState() == STATE_EXPIRED:
                        continue
                    pid = int(ctl2.GetProcessId())
                    live.add(pid)
                    if pid == 0:
                        name, path, system = "System sounds", "", True
                    else:
                        (name, path), system = self._name_for(pid), False
                    try:
                        inst = ctl2.GetSessionInstanceIdentifier()
                    except Exception:
                        inst = str(pid)
                    out.append(Session(f"{dev_id}|{inst}", name, path, system, ctl2, pid, str(dev_id)))
            except Exception as exc:
                failed = True
                log.write(f"Reading an output device failed (will re-scan): {exc!r}")
        if failed:
            self._managers = []
        for pid in [p for p in self._names if p not in live]:
            del self._names[pid]
        return out
