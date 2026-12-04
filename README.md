# Spotify Ducker

A small Windows tray app. When another app starts making sound (a video in your browser, a Teams or Discord call, a game), it lowers or pauses your music. When that sound stops, it brings the music back.

Version 0.2. It has been tested with simulated audio but **not yet on a real Windows PC**, so expect a few rough edges.

## Get it running

You need Windows 10 (1809 or later) or Windows 11.

### Option A: build the .exe on your PC (about 5 minutes)

1. Install **Python 3.12** from <https://www.python.org/downloads/>. On the first installer screen, tick **"Add python.exe to PATH"**.
2. Unzip this folder anywhere, for example `Documents\spotify-ducker`.
3. Double-click **`build.bat`**. It downloads the libraries and builds the app. When it finishes, it prints where the app is: `dist\SpotifyDucker.exe`.
4. Double-click `SpotifyDucker.exe`. A round icon with sound bars appears by the clock. The first time, a three-step setup asks: lower or pause, which music app, and start with Windows.

If Windows SmartScreen says "Windows protected your PC", click **More info**, then **Run anyway**. This happens with any new app that isn't code-signed.

To try changes without rebuilding, double-click `run-from-source.bat` instead.

### Option B: let GitHub build it

If you put this folder in a GitHub repository, the included workflow (`.github/workflows/build.yml`) builds the .exe on GitHub's Windows machines on every push. Open the repository's **Actions** tab, click the latest run, and download **SpotifyDucker** under Artifacts.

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
- **Playing now:** a live list of every app with sound open and how the app treats it. Select one to make a rule, add it to Games, or mark it as a music player.
- **Schedule:** quiet hours (for example 22:00 to 07:00) and snooze buttons.
- **Activity:** a short history of what the app did and why ("Paused Spotify for ms-teams"), to help fix rules that misfire. It stays on your PC and is capped at about 256 KB.
- **Options:** the on/off hotkey, Start with Windows, the list of music players (Spotify, Apple Music, iTunes and YouTube Music desktop by default), **Export / Import** settings to move them to another PC, and **Check for updates**.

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
- **No network, with one exception you control.** No Spotify login, no API keys, no telemetry, and no automatic or background checks of any kind. The only network code is the **Check for updates** button in Settings > Options. It runs only when you press it, contacts only GitHub (for `BlockyBloxBro/spotify-ducker`), tells you whether a newer version exists, and downloads only if you say yes. The download is checked against the SHA-256 fingerprint published with the release and thrown away if it doesn't match. The old version is kept as `SpotifyDucker.old.exe`.
- **No recording.** It uses the Windows Core Audio *session* API, the same data the volume mixer shows. It reads one loudness number per app and sets the volume of your music players. It never opens a recording stream, never reads audio samples and never touches your microphone.
- **Pausing** goes through Windows' own media controls (the same as the volume flyout and lock screen). It is aimed at the music player's media session only, so it can't pause your video or call.
- **No keyboard hook.** The hotkey uses `RegisterHotKey`, so Windows only tells the app when that exact combination is pressed. It never sees anything else you type.
- **Process info:** it looks up the name and .exe path (with the minimal "limited information" right) only for apps that already have sound open. The path is used only to recognise games.
- **Test sound and import/export:** the test chime plays through the app's own audio like any app's sound. Import and export read or write only the one file you pick.
- **Files:** settings live in `%APPDATA%\SpotifyDucker\settings.json`, plus a small `log.txt` (capped at about 256 KB) in the same folder. **Browse for .exe** saves only the name you picked. It never scans your drives.
- **Registry:** only if you turn on **Start with Windows**, one value under your own `HKCU\...\CurrentVersion\Run` key. Turning it off removes the value.

To remove the app, quit it, untick Start with Windows first if you turned it on, then delete the .exe and the `%APPDATA%\SpotifyDucker` folder.

## Publishing a new version (GitHub)

The repository's workflow builds the .exe on every push. To publish a release that "Check for updates" can find:

1. Commit your changes and push them.
2. Create a tag that starts with `v` and is higher than the last one, for example `v0.3.0`, and push it (on github.com: **Releases > Draft a new release > Choose a tag > type v0.3.0 > Publish**).
3. The workflow builds `SpotifyDucker.exe` and `SpotifyDucker.exe.sha256` and attaches both to the release. The version number comes from the tag.

The repository must stay **public** so the update button can read releases without signing in.

## For tinkerers

```
ducker/
  engine.py           decision logic (no Windows code; tested in tests/)
  audio.py            reads the volume mixer (pycaw/comtypes)
  media.py            pause/play through Windows media controls (winrt)
  winextras.py        hotkey, start with Windows, single instance
  settings.py         settings and their defaults
  settings_window.py  the Modern settings window (CustomTkinter)
  classic_window.py   the Classic settings window (plain Tkinter)
  settings_common.py  undo, test, import/export and updates, shared by both
  popups.py           Quick levels and first-run setup
  testsound.py        the test chime
  updater.py          the manual "Check for updates" (only network code)
  version.py          version number and update repository
  icons.py            the logo, drawn in code
  app.py              wires it all together with the tray icon (pystray)
```

Run the tests with `python -m pytest tests`. These work on any OS.
