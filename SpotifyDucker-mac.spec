# PyInstaller recipe for the macOS app. Run through build-mac.sh, which also makes the icon and the .dmg.
# Signing: without MAC_SIGN_IDENTITY the app is ad-hoc signed (fine on your own Mac; other people get a
# Gatekeeper warning). With a "Developer ID Application: ..." identity it's signed with the hardened
# runtime and the one entitlement it needs, ready for notarization.
import os
import re

from PyInstaller.utils.hooks import collect_data_files

with open("ducker/version.py", encoding="utf-8") as f:
    VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', f.read()).group(1)

SIGN_IDENTITY = os.environ.get("MAC_SIGN_IDENTITY") or None

a = Analysis(
    ["run.pyw"],
    datas=collect_data_files("customtkinter"),
    hiddenimports=["PIL._tkinter_finder", "pystray._darwin"],
    # Windows- and Linux-only libraries never ship in the Mac app.
    excludes=["pycaw", "comtypes", "winrt", "pulsectl", "jeepney", "gi"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SpotifyDucker",          # matches osal.EXE_NAME
    console=False,
    argv_emulation=False,
    codesign_identity=SIGN_IDENTITY,
    entitlements_file="mac-entitlements.plist" if SIGN_IDENTITY else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="SpotifyDucker")
app = BUNDLE(
    coll,
    name="Spotify Ducker.app",
    icon="assets/AppIcon.icns",
    bundle_identifier="io.github.blockybloxbro.SpotifyDucker",
    version=VERSION,
    info_plist={
        "CFBundleDisplayName": "Spotify Ducker",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": "14.0",   # Core Audio's process list arrived in Sonoma
        "LSUIElement": True,                # menu bar only: no Dock icon
        "NSHighResolutionCapable": True,
        # Shown in macOS's "allow to control Spotify?" prompt. Without this key, a packaged app's
        # Apple events are refused silently and lowering/pausing would never work.
        "NSAppleEventsUsageDescription":
            "Spotify Ducker lowers, pauses and resumes your music app while other apps play sound.",
    },
)
