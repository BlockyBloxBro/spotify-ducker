# Spotify Ducker

A small tray app for Windows and Linux. When another app starts making sound (a video in your browser, a Teams or Discord call, a game), it lowers or pauses your music. When that sound stops, it brings the music back.

The Windows version is in use on real PCs. The Linux version has been tested with real PulseAudio streams in a test machine, but not yet on a desktop, so expect a few rough edges there.

## Get it running

You need Windows 10 (1809 or later) or Windows 11.

### Easiest: download it

Download `SpotifyDucker-win64.zip` from the [latest release](https://github.com/BlockyBloxBro/spotify-ducker/releases/latest), unzip it anywhere, and double-click `SpotifyDucker.exe` inside the `SpotifyDucker` folder. Keep the `_internal` folder next to it; the app needs it. Running as a folder means one process and a fast start.

### Option A: build it on your PC (about 5 minutes)

1. Install **Python 3.12** from <https://www.python.org/downloads/>. On the first installer screen, tick **"Add python.exe to PATH"**.
2. Unzip this folder anywhere, for example `Documents\spotify-ducker`.
3. Double-click **`build.bat`**. It downloads the libraries and builds the app into the folder `dist\SpotifyDucker\`.
4. Move that folder wherever you like (for example `Documents\SpotifyDucker`) and double-click `SpotifyDucker.exe` inside it. A round icon with sound bars appears by the clock. The first time, a three-step setup asks: lower or pause, which music app, and start with Windows.

If Windows SmartScreen says "Windows protected your PC", click **More info**, then **Run anyway**. This happens with any new app that isn't code-signed.

To try changes without rebuilding, double-click `run-from-source.bat` instead.

### Option B: let GitHub build it

If you put this folder in a GitHub repository, the included workflow (`.github/workflows/build.yml`) builds the app on GitHub's Windows and Linux machines on every push. Open the repository's **Actions** tab, click the latest run, and download **windows** or **linux** under Artifacts.

### Linux

Works with PipeWire (through its PulseAudio layer) or PulseAudio, on a 64-bit desktop from about 2024 or newer (built on Ubuntu 24.04). Download `SpotifyDucker-linux-x64.tar.gz` from the latest release, then:

```
tar -xzf SpotifyDucker-linux-x64.tar.gz
./SpotifyDucker/SpotifyDucker
```

The tray icon uses AppIndicator. On GNOME, install the "AppIndicator and KStatusNotifierItem Support" extension if the icon doesn't show. Differences from Windows:
- Music is paused and resumed through MPRIS, the standard media controls that Spotify and most players support.
- Settings and the log live in `~/.config/SpotifyDucker`. "Start at login" adds `~/.config/autostart/spotify-ducker.desktop`.
- The on/off hotkey is Windows-only. Use the tray menu instead.
- Strict mode (Settings > Options) stops reading loudness entirely and counts an app as playing whenever its stream is running.
- GNOME may show its microphone icon in the top bar while the app runs. GNOME treats any level meter as recording, including the volume meters this app reads. No microphone is opened and no audio is recorded. Strict mode turns the meters off, and the icon with them.

To run from source: `pip install -r requirements.txt` (PyGObject needs `libgirepository-2.0-dev` and `libcairo2-dev`), then `python3 run.pyw`.

## Using it

**Tray icon** (right-click it):

| Icon | Meaning |
|---|---|
| Teal sound bars | Watching |
| Short amber bars | Music is lowered |
| Blue pause sign | Music is paused |
| Grey bars with a slash | Off, snoozed or quiet hours |

Hover over the icon to see what it's doing right now and why, for example "Lowered Spotify to 20% for chrome".

The menu has **On** (also the hotkey, Ctrl+Alt+M by default), **Quick levels** (pick an app and slide how low the music goes while it plays; saves as you slide), **Snooze** (15 minutes, 1 hour, 3 hours), **When other audio plays** (lower or pause), **Settings**, **Activity log**, and **Quit**. Quitting always puts your music back first.

**Settings** come in two styles. Pick one under Options > Window style: **Modern** (the default, which follows Windows' light or dark mode) or **Classic** (the old-school grey look). Both have every feature, and Ctrl+Z or the Undo button reverts rule changes.

- **General:** lower or pause, how low (default 20%), fade speeds, how long to wait before bringing music back (default 3 s), the short-sound filter (sounds under 0.5 s, such as notification dings, are ignored), and **Play test sound**: start your music, press it, and watch the music dip and come back.
- **App rules**
  - Give any app its own rule: *Lower music* (optionally to its own level), *Pause music*, *Ignore*, or *Use main setting*. Add apps by typing the name or with **Browse for .exe**.
- **Games:** one setting for all games. By default, games lower the music to 60% instead of stopping it, because game sound never stops. Games in Steam, Epic, GOG, Xbox, EA, Ubisoft, Riot, Battle.net, itch and Amazon folders are found automatically. Add others with **Browse for .exe**. An app with its own rule on the Apps tab uses that rule instead.
- **Playing now:** a live list of every app with sound open, its loudness right now (bar and percentage), and how the app treats it. Apps muted in the volume mixer count as silent. Select one to make a rule, add it to Games, or mark it as a music player.
- **Schedule:** quiet hours (for example 22:00 to 07:00) and snooze buttons.
- **Activity:** a short history of what the app did and why ("Paused Spotify for ms-teams"), to help fix rules that misfire. It stays on your PC and is capped at about 256 KB.
- **Options:** the on/off hotkey, Start with Windows, the list of music players (Spotify, Apple Music, iTunes and YouTube Music desktop by default), **Export / Import** settings to move them to another PC, **Check for updates**, **Reset to first-run** and **Uninstall** (see below).

**Good to know**

- If several things play at once, the strongest action wins. A call set to *Pause* will pause music that a video had already lowered. Among *Lower* rules, the lowest level wins.
- If you move Spotify's volume yourself while it's lowered, the app leaves it where you put it.
- **Smart resume:** the app only presses play on music it paused itself. If you pause Spotify yourself, or press play and pause again during a call, it won't restart it later.
- If pausing doesn't work for a player, the app lowers it instead.
- Spotify playing *inside a web browser* can't be told apart from other browser sound. Use the Spotify desktop app.
- Windows has its own "reduce other sounds during calls" feature (Sound settings > More sound settings > Communications). If calls make Spotify drop twice, set that to **Do nothing**.

## What the app can access (least privilege)

The app is built to touch as little as possible:

- **No admin rights.** It runs as you (`asInvoker`) and never asks to elevate.
- **No network, with one exception you control.** No Spotify login, no API keys, no telemetry, and no automatic or background checks of any kind. The only network code is the **Check for updates** button in Settings > Options. It runs only when you press it, contacts only GitHub (for `BlockyBloxBro/spotify-ducker`), tells you whether a newer version exists, and downloads only if you say yes. The download is checked against the SHA-256 fingerprint published with the release and thrown away if it doesn't match (and, once a publisher key is set in `version.py`, against the publisher's minisign signature too). It's unpacked into `%LOCALAPPDATA%\SpotifyDucker\staging`. After the app closes, the new files are copied next to the old ones, swapped in, and only then are the old ones deleted; if anything fails, the old version is put back and started again. The staging copy is then deleted. The app stays in the same place, so shortcuts and Start with Windows keep working.
- **No recording.** It uses the Windows Core Audio *session* API, the same data the volume mixer shows. It reads one loudness number per app and sets the volume of your music players. It never opens a recording stream, never reads audio samples and never touches your microphone.
- **Pausing** goes through Windows' own media controls (the same as the volume flyout and lock screen). It is aimed at the music player's media session only, so it can't pause your video or call.
- **No keyboard hook.** The hotkey uses `RegisterHotKey`, so Windows only tells the app when that exact combination is pressed. It never sees anything else you type.
- **Process info:** it looks up the name and .exe path (with the minimal "limited information" right) only for apps that already have sound open. The path is used only to recognise games.
- **Test sound and import/export:** the test chime plays through the app's own audio like any app's sound. Import and export read or write only the one file you pick.
- **Files:** settings live in `%APPDATA%\SpotifyDucker\settings.json`, plus a small `log.txt` (capped at about 256 KB) in the same folder. **Browse for .exe** saves only the name you picked. It never scans your drives.
- **Registry:** only if you turn on **Start with Windows**, one value under your own `HKCU\...\CurrentVersion\Run` key. Turning it off removes the value.
- **On Linux:** it asks PulseAudio or PipeWire for the list of app streams and a peak-level number for each (the same meter your sound settings show; no audio is received or saved, and Strict mode turns even this off). It sets your music players' stream volume, pauses and resumes through MPRIS, keeps its files in `~/.config/SpotifyDucker`, and stages updates in `~/.cache/SpotifyDucker/staging`. It runs as your normal user and needs no extra permissions.

**To remove the app**, open Settings > Options > **Uninstall...**. After you confirm, it puts your music back to normal, closes, and removes its settings and log (`%APPDATA%\SpotifyDucker`), its update cache (`%LOCALAPPDATA%\SpotifyDucker`), the Start with Windows entry, and its own program files (`SpotifyDucker.exe` and `_internal`; the `SpotifyDucker` folder too once it's empty). On Windows the program files are deleted by a small hidden PowerShell helper a moment after the app closes, because a running .exe can't delete itself. It needs no admin rights, and it never touches anything else, such as exported settings or downloaded zips. On Linux the same button removes `~/.config/SpotifyDucker`, `~/.cache/SpotifyDucker`, the autostart file and the program files.

To keep the app but start fresh, use **Reset to first-run...** next to it: every setting goes back to its default, the activity log is cleared, Start with Windows is turned off, and the first-run setup opens again.

Deleting only the app folder leaves your settings behind, so a fresh copy would pick them up again. Use Uninstall (or Reset) instead.

## Publishing a new version (GitHub)

Releases publish themselves. Every push to `main` builds and tests the app. When `__version__` in `ducker/version.py` is a version that hasn't been released yet, the workflow also creates the `vX.Y.Z` tag and release, using `RELEASE_NOTES.md` as the description, and attaches `SpotifyDucker-win64.zip` (the app folder) with its SHA-256 file. It also attaches a single-file `SpotifyDucker.exe` so copies of 0.2.0, which expect that file, can still update themselves.

The workflow's token is read-only except in the final publish job, actions are pinned by commit, and a checks job runs Ruff, Bandit and pip-audit on every push.

To release: update `RELEASE_NOTES.md`, raise the version number, and push. The workflow creates the release as a **draft**; it isn't public (and the update button can't see it) until it's signed and published:

1. Open the draft under Releases and download `SpotifyDucker-win64.zip` and `SpotifyDucker-linux-x64.tar.gz`.
2. Sign each one with the secret key on your own PC (never on GitHub). Each signature has to name its file and the version (here 0.5.1), exactly like this:
   ```
   minisign -S -E -t "SpotifyDucker-win64.zip 0.5.1" -m SpotifyDucker-win64.zip
   minisign -S -E -t "SpotifyDucker-linux-x64.tar.gz 0.5.1" -m SpotifyDucker-linux-x64.tar.gz
   ```
   `-E` picks the Ed25519 `minisign.key` (minisign 2.0 otherwise uses its new `minisign2.key`, which the app can't check yet). The `-t` label ties the signature to that file and version, so an old signed download can't be re-published as a newer version. Start from an empty Downloads folder, so you don't sign an older copy by mistake.
3. Upload the two `.minisig` files to the draft and press **Publish release**.

The matching public key is `UPDATE_PUBKEY` in `ducker/version.py` (key ID F0160DC8A10F5FDA). The app installs only updates with a valid signature from that key, so every release from now on must be signed. Keep `minisign.key` and its password backed up: if it's lost, a new key has to be shipped in a release that people install by hand. Pushes that don't change the version only build; they never publish. The repository must stay **public** so the update button can read releases without signing in.

## For tinkerers

```
ducker/
  engine.py           decision logic (no Windows code; tested in tests/)
  audio.py            reads the volume mixer (pycaw/comtypes)
  media.py            pause/play through Windows media controls (winrt)
  media_worker.py     runs pause/play off the engine thread, so a stuck call can't freeze it
  winextras.py        hotkey, start with Windows, single instance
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
