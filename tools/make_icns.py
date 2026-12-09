"""Writes a macOS .iconset folder from ducker/icons.py; build-mac.sh turns it into AppIcon.icns with iconutil.
Run: python tools/make_icns.py build/AppIcon.iconset"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ducker.icons import WATCHING, make_icon

out = sys.argv[1] if len(sys.argv) > 1 else "build/AppIcon.iconset"
os.makedirs(out, exist_ok=True)
for size in (16, 32, 128, 256, 512):
    make_icon(WATCHING, size).save(os.path.join(out, f"icon_{size}x{size}.png"))
    make_icon(WATCHING, size * 2).save(os.path.join(out, f"icon_{size}x{size}@2x.png"))
