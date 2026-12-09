# Spotify Ducker

A small tray (menu bar) app for Windows, Linux and macOS. When another app starts making sound (a video in your browser, a Teams or Discord call, a game), it lowers or pauses your music. When that sound stops, it brings the music back.

The Windows version is in use on real PCs. The Linux version has been tested with real PulseAudio streams in a test machine, but not yet on a desktop, so expect a few rough edges there. The macOS version is **experimental**: it does less than the other two (see below), and hasn't had much real-world use yet.

## Download

### Windows

You need Windows 10 (1809 or later) or Windows 11. Download `SpotifyDucker-win64.zip` from the [latest release](https://github.com/BlockyBloxBro/spotify-ducker/releases/latest), unzip it anywhere, and double-click `SpotifyDucker.exe` inside the `SpotifyDucker` folder. Keep the `_internal` folder next to it; the app needs it. Running as a folder means one process and a fast start.

If Windows SmartScreen says "Windows protected your PC", click **More info**, then **Run anyway**. This happens with any new app that isn't code-signed.

The first time, a three-step setup asks: lower or pause, which music app, and start with Windows. A round icon with sound bars appears by the clock.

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

### macOS (experimental)

Needs an **Apple Silicon Mac** (M1 or newer) with **macOS 14 Sonoma or newer**. No administrator rights are needed.

1. Download `SpotifyDucker-macos-arm64.dmg` from the [latest release](https://github.com/BlockyBloxBro/spotify-ducker/releases/latest) and open it.
2. Drag **Spotify Ducker** onto the **Applications** shortcut in the window.
3. Open it from Applications. If macOS says it can't check the app for malicious software, go to System Settings > Privacy & Security, scroll down and click **Open Anyway**. This happens with any app that isn't notarized by Apple.
4. A round icon with sound bars appears in the menu bar (there's no Dock icon), and the three-step setup opens.
5. The first time it lowers or pauses your music, macOS asks to let Spotify Ducker control Spotify (or Music). Click **OK**. If you clicked Don't Allow, turn it back on in System Settings > Privacy & Security > Automation.

How it differs from Windows:
- macOS has no per-app volume mixer, so only **Spotify** and **Apple Music** can be lowered, paused and resumed (through their own AppleScript commands). Fades are a little steppier.
- macOS only says *whether* each app's sound is playing, not how loud it is. So an app that keeps its sound open while silent (some call apps, a paused video in some browsers) counts as playing, and Playing now shows 0% or 100% instead of a level bar. Give such an app an *Ignore* rule if it keeps your music down.
- Settings and the log live in `~/Library/Application Support/SpotifyDucker`. "Start at login" adds `~/Library/LaunchAgents/io.github.blockybloxbro.SpotifyDucker.plist`, and only works once the app is in Applications.
- **Check for updates** saves the new, verified .dmg in your Downloads folder. Open it and drag the new version over the old one.
- The on/off hotkey isn't available yet. Use the menu bar icon.

Mac support was contributed by [@chunkathethicc](https://github.com/chunkathethicc).

## Using it

**Tray icon** (right-click it; on macOS, click the menu bar icon):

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
- **No network, with one exception you control.** No Spotify login, no API keys, no telemetry, and no automatic or background checks of any kind. The only network code is the **Check for updates** button in Settings > Options. It runs only when you press it, contacts only GitHub (for `BlockyBloxBro/spotify-ducker`), tells you whether a newer version exists, and downloads only if you say yes. The download is checked against the SHA-256 fingerprint published with the release and thrown away if it doesn't match and against the publisher's signature (minisign); an update without a valid signature is refused. It's unpacked into `%LOCALAPPDATA%\SpotifyDucker\staging`. After the app closes, the new files are copied next to the old ones, swapped in, and only then are the old ones deleted; if anything fails, the old version is put back and started again. The staging copy is then deleted. The app stays in the same place, so shortcuts and Start with Windows keep working.
- **No recording.** It uses the Windows Core Audio *session* API, the same data the volume mixer shows. It reads one loudness number per app and sets the volume of your music players. It never opens a recording stream, never reads audio samples and never touches your microphone.
- **Pausing** goes through Windows' own media controls (the same as the volume flyout and lock screen). It is aimed at the music player's media session only, so it can't pause your video or call.
- **No keyboard hook.** The hotkey uses `RegisterHotKey`, so Windows only tells the app when that exact combination is pressed. It never sees anything else you type.
- **Process info:** it looks up the name and .exe path (with the minimal "limited information" right) only for apps that already have sound open. The path is used only to recognise games.
- **Test sound and import/export:** the test chime plays through the app's own audio like any app's sound. Import and export read or write only the one file you pick.
- **Files:** settings live in `%APPDATA%\SpotifyDucker\settings.json`, plus a small `log.txt` (capped at about 256 KB) in the same folder. **Browse for .exe** saves only the name you picked. It never scans your drives.
- **Registry:** only if you turn on **Start with Windows**, one value under your own `HKCU\...\CurrentVersion\Run` key. Turning it off removes the value.
- **On Linux:** it asks PulseAudio or PipeWire for the list of app streams and a peak-level number for each (the same meter your sound settings show; no audio is received or saved, and Strict mode turns even this off). It sets your music players' stream volume, pauses and resumes through MPRIS, keeps its files in `~/.config/SpotifyDucker`, and stages updates in `~/.cache/SpotifyDucker/staging`. It runs as your normal user and needs no extra permissions.
- **On macOS:** it reads Core Audio's list of apps using audio and whether each one's sound is playing right now. No audio is captured, and it needs no Screen & System Audio Recording, Accessibility or microphone permission. The only permission it asks for is Automation, so it can lower, pause and resume Spotify and Apple Music through their AppleScript commands. It keeps its files in `~/Library/Application Support/SpotifyDucker`, adds a LaunchAgent only if you turn on Start at login, and never changes files inside its own app: updates arrive as a verified .dmg in Downloads.

**To remove the app**, open Settings > Options > **Uninstall...**. After you confirm, it puts your music back to normal, closes, and removes its settings and log (`%APPDATA%\SpotifyDucker`), its update cache (`%LOCALAPPDATA%\SpotifyDucker`), the Start with Windows entry, and its own program files (`SpotifyDucker.exe` and `_internal`; the `SpotifyDucker` folder too once it's empty). On Windows the program files are deleted by a small hidden PowerShell helper a moment after the app closes, because a running .exe can't delete itself. It needs no admin rights, and it never touches anything else, such as exported settings or downloaded zips. On Linux the same button removes `~/.config/SpotifyDucker`, `~/.cache/SpotifyDucker`, the autostart file and the program files. On macOS it removes `~/Library/Application Support/SpotifyDucker`, `~/Library/Caches/SpotifyDucker`, the LaunchAgent and `Spotify Ducker.app` itself (only if it really is this app, and not while it runs from the .dmg).

To keep the app but start fresh, use **Reset to first-run...** next to it: every setting goes back to its default, the activity log is cleared, Start with Windows is turned off, and the first-run setup opens again.

Deleting only the app folder leaves your settings behind, so a fresh copy would pick them up again. Use Uninstall (or Reset) instead.

## More

- [What's changed in each version](CHANGELOG.md)
- [Building from source](docs/BUILDING.md)
