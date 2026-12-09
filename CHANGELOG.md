# Changelog

What changed in each version of Spotify Ducker, newest first.

## 0.7.0 (Mac support)
- **macOS (experimental).** Spotify Ducker now runs on Apple Silicon Macs (M1 or newer) with macOS 14 Sonoma or newer. It lives in the menu bar, and lowers, pauses and resumes Spotify and Apple Music while other apps play sound. Thanks to [@chunkathethicc](https://github.com/chunkathethicc), who wrote the Mac version.
- On a Mac it needs no admin rights and records no audio. The only permission it asks for is to control Spotify or Music (Privacy & Security > Automation). Settings > About lists everything it can access on a Mac.
- Mac limits for now: only Spotify and Apple Music can be lowered, apps that keep their sound open while silent count as playing (give them an *Ignore* rule), and the on/off hotkey isn't available yet.
- On a Mac, Check for updates saves the new, verified .dmg to your Downloads folder. Open it and drag the new version over the old one.

## 0.6.4 (bug fixes)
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

## 0.6.3 (bug fixes)
- If you remove a music player from your list while it's lowered or paused, it gets its volume back (or starts playing again) instead of staying quiet.
- A second music player that starts while the music is lowered or paused is now lowered or paused too.
- If settings can't be saved, the app tries again and then tells you, instead of silently losing your changes.
- If another app already uses your on/off hotkey, quitting can no longer affect another program.
- "Turn back on" in Settings also switches the app on if it was turned off.
- Settings files saved as "UTF-8 with BOM" (some Windows editors do this) load correctly.
- Undo covers a click on a rule's slider; closing Quick levels with the X keeps the level you just set; Classic "Make a rule" no longer replaces an existing rule.
- Uninstalling the single-file .exe now removes it.
- Linux: "Ignore system sounds" works, and the test sound and the app right after an update work in the packaged version.

## 0.6.2 (bug fixes)
- After a crash or an unexpected shutdown while the music was lowered, your music player gets its normal volume back whenever you next open it, on every output device. Before, this only worked if it opened within a minute.
- If the music can't be paused while it's fading back up, it's lowered instead of playing at full volume over your call.
- A settings file that's briefly locked (by antivirus or a backup tool) is no longer replaced with the defaults, and settings are written to disk more safely.
- Linux: switching to headphones or other speakers no longer stops the app noticing that sound.
- Smaller fixes: hotkeys with letters like ß are refused instead of breaking Save, importing an unrelated file is refused, Classic Quick levels saves the level it shows, Start with Windows works when running from source, uninstall says if it couldn't remove the startup entry, and the tray shows "Pausing..." while a pause is on its way.
- Linux: Browse in the first-run setup shows all programs, and opening folders and the test sound work in the packaged app.
- Release builds now install every package from an exact, fingerprint-checked list, and are built without the test tools.

## 0.6.1 (bug fixes)
- After you move your music player's volume yourself while it's lowered, the next sound lowers it again. Before, it stopped working until you restarted the app.
- If your music player closes, or your headphones are unplugged, while the music is lowered, it comes back at its normal volume instead of staying quiet.
- If a call ends while a game is still playing, the music comes back at the game's lowered level instead of staying paused.
- Closing the first-run setup with X keeps the defaults and no longer turns on Start with Windows.
- Saving Settings no longer undoes changes you made from the tray menu while the window was open.
- After a snooze runs out, the tray's "On" shows correctly, so clicking it no longer turns the app off.
- One failing tray action can no longer break Settings, Quit or the hotkey.
- Windows uninstall removes the program files however long you leave the last message open.
- Update downloads are checked before following each redirect, so nothing but GitHub is ever contacted.
- Linux: reconnects after PipeWire or PulseAudio restarts, lowers streams set above 100%, and lowers the music if a player refuses to pause.
- Builds now audit every installed package for known security flaws.

## 0.6.0
- **Uninstall** button (Settings > Options): puts your music back, then removes the app, its settings, its activity log, its update cache and its Start with Windows entry, so a fresh download starts with the first-run setup again. No admin rights needed.
- **Reset to first-run** button next to it: keeps the app but puts every setting back to default and opens the first-run setup again.

## 0.5.1
- Updates are now signed for one specific file and version, so an older signed download can't be passed off as a newer release.
- Quitting always closes the app, even if your music player stopped answering. Before, the app could keep running in the background, so it wouldn't start again and updates couldn't finish.
- Linux: a stuck test sound now stops its sound player and deletes its temporary file.

## 0.5.0 (security update)
- Fixed: pressing **Play test sound** with no music playing could freeze the whole app. The test sound now plays from a small separate copy of the app that closes when it's done, so the app never waits on it.
- Play/pause calls to your music player run in the background, so a player that stops answering can't stall the app or leave your music stuck lowered or paused.
- Safer updates: the new version is put in place next to the old one, and if anything goes wrong the old version comes back and starts again. Downloads must stay on HTTPS and have a size limit.
- Damaged settings reset only the broken part (the unreadable file is kept as `settings.json.bad`).
- Linux: the single-instance lock no longer uses the shared /tmp folder, and the autostart entry is quoted correctly.
- Release builds are locked down (read-only build permissions, pinned tools, security scans on every build).
- Updates are now signed. From this version on, the app installs an update only if it carries the publisher's signature, so a stolen GitHub login can't push code to your PC.

## 0.4.3
- Really checks 30 times a second on Windows (it was about 21, because Windows rounded each short wait up to its 15.6 ms timer).
- Playing now: when your music player is the only thing making sound, its meter uses your speakers' overall level, so in-app volume sliders (like Spotify's) now show. Ducking itself is unchanged.
- Copy debug info adds your speakers' level and a quarter-second timeline of your music player, and its text now covers any music player.

## 0.4.2
- New **Copy debug info** button on the Playing now page. It records 4 seconds of raw meter readings for each app (meter, the app's volume, mute, checks per second), shows them and copies them so you can paste them into a bug report. Nothing is sent anywhere.

## 0.4.1
- Playing now's loudness meter now follows each app's own volume, including Spotify's in-app slider. Windows measures loudness before an app's volume, so the meter used to ignore it.
- Music you've turned way down still counts as playing, so lowering and pausing keep working.

## 0.4.0
- **Linux version**: lowers or pauses music through PipeWire/PulseAudio and MPRIS, with the same settings, rules, tray menu and update button. The on/off hotkey is Windows-only for now.
- Playing now shows each app's real loudness with a percentage. Before, the bar filled up at normal volume, so lowering Spotify looked like it did nothing.
- Apps muted or set to 0 in the volume mixer no longer lower your music.
- Fixed: after updating from 0.2.0, the app could keep running the old version's code (checking only 5 times a second) and warn that it "failed to remove temporary directory".
