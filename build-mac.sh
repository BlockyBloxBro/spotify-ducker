#!/bin/bash
# Builds "Spotify Ducker.app" and SpotifyDucker-macos-arm64.dmg into dist/. Run on a Mac: ./build-mac.sh
# Needs Python 3.12 from python.org (it includes Tk) on an Apple Silicon Mac. No admin rights needed.
#
# Optional, for sharing with other people without a Gatekeeper warning (needs a paid Apple Developer account):
#   export MAC_SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
#   export NOTARY_PROFILE="spotify-ducker"   # made once with: xcrun notarytool store-credentials spotify-ducker
set -euo pipefail
cd "$(dirname "$0")"

fail() { echo; echo "Something went wrong: $1"; echo "Copy the messages above and send them to whoever is helping you."; exit 1; }

[[ "$(uname)" == "Darwin" ]] || fail "this script only runs on macOS."

PY="${PYTHON:-}"
if [[ -z "$PY" ]]; then
  command -v python3.12 >/dev/null && PY=python3.12
fi
[[ -n "$PY" ]] || fail "Python 3.12 isn't installed. Get it from https://www.python.org/downloads/"
[[ "$("$PY" -c 'import sys; print(sys.version_info[:2] == (3, 12))')" == "True" ]] \
  || fail "$PY isn't Python 3.12 (the locked libraries are for 3.12)."
[[ "$(uname -m)" == "arm64" ]] || fail "the locked libraries are for Apple Silicon (arm64) Macs."

echo "[1/5] Setting up a private Python environment in .venv-mac ..."
[[ -x .venv-mac/bin/python ]] || "$PY" -m venv .venv-mac || fail "couldn't create .venv-mac"
VPY="$PWD/.venv-mac/bin/python"
"$VPY" -c "import tkinter; tkinter.Tcl()" 2>/dev/null \
  || fail "this Python has no Tk. Use the python.org installer (or: brew install python-tk@3.12)."

echo "[2/5] Installing libraries ..."
# Exact versions, each checked against its SHA-256 (see locks/ and tools/update-locks.sh).
"$VPY" -m pip install -q --require-hashes --no-deps -r locks/pip.txt || fail "pip install failed"
"$VPY" -m pip install -q --require-hashes --no-deps --only-binary :all: -r locks/build-macos.txt \
  || fail "pip install failed"
"$VPY" -m pip check || fail "pip check failed"

echo "[3/5] Making the app icon ..."
rm -rf build/AppIcon.iconset
"$VPY" tools/make_icns.py build/AppIcon.iconset
iconutil -c icns build/AppIcon.iconset -o assets/AppIcon.icns || fail "iconutil failed"

echo "[4/5] Building Spotify Ducker.app ..."
"$VPY" -m PyInstaller --noconfirm --clean SpotifyDucker-mac.spec || fail "PyInstaller failed"
APP="dist/Spotify Ducker.app"
codesign --verify --deep --strict "$APP" || fail "the app's signature didn't verify"

echo "[5/5] Making the .dmg ..."
DMG="dist/SpotifyDucker-macos-arm64.dmg"
STAGE="build/dmg"
rm -rf "$STAGE" "$DMG"
mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"   # drag-to-install shortcut
hdiutil create -volname "Spotify Ducker" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null \
  || fail "hdiutil couldn't make the .dmg"

if [[ -n "${MAC_SIGN_IDENTITY:-}" ]]; then
  codesign --force --sign "$MAC_SIGN_IDENTITY" --timestamp "$DMG" || fail "signing the .dmg failed"
  if [[ -n "${NOTARY_PROFILE:-}" ]]; then
    echo "Sending to Apple for notarization (a few minutes) ..."
    xcrun notarytool submit "$DMG" --keychain-profile "$NOTARY_PROFILE" --wait || fail "notarization failed"
    xcrun stapler staple "$DMG" || fail "stapling failed"
  fi
fi

# The checksum file the in-app updater checks (upload it next to the .dmg in the GitHub release).
(cd dist && shasum -a 256 SpotifyDucker-macos-arm64.dmg > SpotifyDucker-macos-arm64.dmg.sha256)

echo
echo "Done!"
echo "  App: $PWD/$APP"
echo "  DMG: $PWD/$DMG"
[[ -n "${MAC_SIGN_IDENTITY:-}" ]] || echo "  (Ad-hoc signed: other Macs will need System Settings > Privacy & Security > Open Anyway the first time.)"
