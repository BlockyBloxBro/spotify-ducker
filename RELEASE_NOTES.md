**Windows:** `SpotifyDucker-win64.zip`. Unzip it anywhere and run `SpotifyDucker.exe` inside the `SpotifyDucker` folder.
**Linux:** `SpotifyDucker-linux-x64.tar.gz`. Unpack it and run `SpotifyDucker/SpotifyDucker`. Needs PipeWire or PulseAudio; see the README for details.
**macOS (experimental):** `SpotifyDucker-macos-arm64.dmg`, for Apple Silicon Macs on macOS 14 or newer. Open it and drag Spotify Ducker to Applications.
Each download has a `.sha256` fingerprint next to it.

Already on 0.2.0 or newer? Open Settings > Options > **Check for updates**.

What's new in 0.7.0 (Mac support):
- **macOS (experimental).** Spotify Ducker now runs on Apple Silicon Macs (M1 or newer) with macOS 14 Sonoma or newer. It lives in the menu bar, and lowers, pauses and resumes Spotify and Apple Music while other apps play sound. Thanks to [@chunkathethicc](https://github.com/chunkathethicc), who wrote the Mac version.
- On a Mac it needs no admin rights and records no audio. The only permission it asks for is to control Spotify or Music (Privacy & Security > Automation). Settings > About lists everything it can access on a Mac.
- Mac limits for now: only Spotify and Apple Music can be lowered, apps that keep their sound open while silent count as playing (give them an *Ignore* rule), and the on/off hotkey isn't available yet.
- On a Mac, Check for updates saves the new, verified .dmg to your Downloads folder. Open it and drag the new version over the old one.

Windows may show SmartScreen the first time ("More info" > "Run anyway") because the app isn't code-signed. Likewise, macOS may say it can't check the app the first time: go to System Settings > Privacy & Security and click **Open Anyway**.

Earlier versions: see [CHANGELOG.md](https://github.com/BlockyBloxBro/spotify-ducker/blob/main/CHANGELOG.md).
