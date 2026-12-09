**Windows:** `SpotifyDucker-win64.zip`. Unzip it anywhere and run `SpotifyDucker.exe` inside the `SpotifyDucker` folder.
**Linux:** `SpotifyDucker-linux-x64.tar.gz`. Unpack it and run `SpotifyDucker/SpotifyDucker`. Needs PipeWire or PulseAudio; see the README for details.
Each download has a `.sha256` fingerprint next to it.

Already on 0.2.0 or newer? Open Settings > Options > **Check for updates**.

What's new in 0.6.4 (bug fixes):
- If a music player can't be paused during a call, it's lowered to your main level, even while a game is also playing. Before, it could stay at the game's higher level.
- Removing a music player from your list while it's lowered no longer makes its volume jump up and down.
- If your music player comes back while lowered (Spotify restarted, headphones replugged), its normal volume is saved right away, so a crash can't leave it quiet.
- If your music player is slow to answer just as the other sound stops, the app asks it to play again instead of leaving it paused.
- Quiet hours that start in the middle of a call wait for the call to end before bringing the music back.
- "Bring music back after 0 seconds" no longer makes the music pump up and down between words.
- If the settings file is locked when the app starts, the first-run setup no longer opens again.
- Classic look: closing Quick levels with the X keeps your last change, and a non-number in the setup's level box shows a message instead of doing nothing.
- Importing a settings file saved as "UTF-8 with BOM" works.
- Updating a renamed copy (like "SpotifyDucker (1).exe") replaces it instead of leaving the old one behind.
- The single-file .exe never removes another app's "_internal" folder when you update or uninstall.
- Windows: the tray menu no longer closes or flickers while it's open. build.bat stops if it can't create its private Python environment.
- Linux: lowering the music keeps its left/right balance, and Check for updates works on Fedora, openSUSE and others. The README explains why GNOME may show its microphone icon.

Windows may show SmartScreen the first time ("More info" > "Run anyway") because the app isn't code-signed.

Earlier versions: see [CHANGELOG.md](https://github.com/BlockyBloxBro/spotify-ducker/blob/main/CHANGELOG.md).
