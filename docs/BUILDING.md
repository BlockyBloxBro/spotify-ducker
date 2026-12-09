# Building from source

Most people should just download the app from the [latest release](https://github.com/BlockyBloxBro/spotify-ducker/releases/latest). This page is for building or changing it yourself.

## Windows: build it on your PC (about 5 minutes)

1. Install **Python 3.12** from <https://www.python.org/downloads/>. On the first installer screen, tick **"Add python.exe to PATH"**.
2. Download or clone this repository anywhere, for example `Documents\spotify-ducker`.
3. Double-click **`build.bat`**. It downloads the libraries and builds the app into the folder `dist\SpotifyDucker\`.
4. Move that folder wherever you like (for example `Documents\SpotifyDucker`) and double-click `SpotifyDucker.exe` inside it. A round icon with sound bars appears by the clock. The first time, a three-step setup asks: lower or pause, which music app, and start with Windows.

If Windows SmartScreen says "Windows protected your PC", click **More info**, then **Run anyway**. This happens with any new app that isn't code-signed.

To try changes without rebuilding, double-click `run-from-source.bat` instead.

## Let GitHub build it

In a fork of this repository, the included workflow (`.github/workflows/build.yml`) builds the app on GitHub's Windows, Linux and macOS machines on every push. Open the repository's **Actions** tab, click the latest run, and download **windows**, **linux** or **macos** under Artifacts.

## Linux: run from source

`pip install -r requirements.txt` (PyGObject needs `libgirepository-2.0-dev` and `libcairo2-dev`), then `python3 run.pyw`.

## macOS: build it on your Mac (about 5 minutes)

Needs an Apple Silicon Mac with macOS 14 or newer.

1. Install **Python 3.12** from <https://www.python.org/downloads/>. That version includes Tk, which the windows need.
2. In Terminal, in this folder, run `./build-mac.sh`. It sets up a private environment in `.venv-mac` from the hash-locked `locks/build-macos.txt`, makes the icon, builds `dist/Spotify Ducker.app`, and packs it into `dist/SpotifyDucker-macos-arm64.dmg` with its `.sha256` file.
3. The app is ad-hoc signed, which is fine on your own Mac. Other Macs need **Open Anyway** the first time. To share it without that warning you need a paid Apple Developer account: set `MAC_SIGN_IDENTITY` (your "Developer ID Application" certificate) and `NOTARY_PROFILE` (made once with `xcrun notarytool store-credentials`) before running the script. It then signs with the hardened runtime, notarizes and staples the .dmg.

To try changes without building: make a Python 3.12 venv, install `locks/build-macos.txt` with `pip install --require-hashes --no-deps`, then `python run.pyw`. Run this way, the Automation prompt names Terminal instead of Spotify Ducker.

## How the code is laid out

```
ducker/
  engine.py           decision logic (no Windows code; tested in tests/)
  audio.py            reads the volume mixer (pycaw/comtypes)
  media.py            pause/play through Windows media controls (winrt)
  media_worker.py     runs pause/play off the engine thread, so a stuck call can't freeze it
  winextras.py        hotkey, start with Windows, single instance
  linux/              the Linux versions (PulseAudio/PipeWire, MPRIS)
  macos/              the macOS versions (Core Audio process list, AppleScript, LaunchAgent)
  osal.py             picks the Windows, Linux or macOS version of each piece
  settings.py         settings and their defaults
  settings_window.py  the Modern settings window (CustomTkinter)
  classic_window.py   the Classic settings window (plain Tkinter)
  settings_common.py  undo, test, import/export and updates, shared by both
  popups.py           Quick levels and first-run setup
  testsound.py        the test chime
  updater.py          the manual "Check for updates" (only network code)
  signing.py          checks the publisher's signature on updates (minisign format)
  version.py          version number and update repository
  icons.py            the logo, drawn in code
  app.py              wires it all together with the tray icon (pystray)
```

Release builds install every package, indirect ones included, from the hash-pinned lists in `locks/` (`pip install --require-hashes`), and build in an environment without the test tools. After changing a version in a `requirements*.txt` file, run `tools/update-locks.sh` (needs [uv](https://docs.astral.sh/uv/)) and review the lock diff before committing.

Run the tests with `python -m pytest tests`. These work on any OS. Lint with `ruff check .` (tools: `pip install -r requirements-dev.txt`).
