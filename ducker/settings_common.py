"""Behaviour shared by the Modern and Classic settings windows: undo, test sound,
import/export, and the manual update check. Each window supplies a few small UI hooks."""
from __future__ import annotations

import copy
import json
import os
import sys
import threading
from dataclasses import fields
from tkinter import filedialog, messagebox

from . import log
from .settings import ENGINE_FIELDS, Settings, normalize_name

MODERN, CLASSIC = "modern", "classic"


def settings_from_import(data) -> Settings:
    """Settings from an exported file. Refuses any other JSON, which would otherwise reset everything."""
    known = {f.name for f in fields(Settings)} - set(ENGINE_FIELDS)
    if not isinstance(data, dict) or not known & set(data):
        raise ValueError("it has none of Spotify Ducker's settings in it")
    return Settings.from_dict(data)

ABOUT_WHAT = (
    ("Spotify Ducker sits in your menu bar and watches which apps are playing sound. "
     if sys.platform == "darwin" else
     "Spotify Ducker sits in your system tray and listens to each app's level meter in the volume mixer. ")
    +
    "When another app starts making sound, such as a video, a call or a game, it lowers or pauses your "
    "music, then brings it back a few seconds after that sound stops. Your rules decide what each app does."
)

if sys.platform == "win32":
    ABOUT_ACCESS = (
        "What it can access: the volume mixer's loudness readings for each app, and the volume of your music "
        "players only. It never records or hears any audio, and never touches your microphone. It pauses and "
        "resumes music through Windows' own media controls. It listens for one hotkey that you choose, and no "
        "other keys. It keeps its settings and a small activity log in your AppData folder. It adds itself to "
        "your sign-in startup only if you turn on Start with Windows. It opens only the files you pick, for "
        "Browse, Import and Export. It runs without admin rights, and it uses the internet only when you press "
        "Check for updates, which asks GitHub for a newer version and downloads one only if you say yes."
    )
elif sys.platform == "darwin":
    ABOUT_ACCESS = (
        "What it can access: macOS's list of apps that are using audio (Core Audio), and only whether each "
        "one's sound is playing right now, not how loud it is. For those apps it looks up their name and "
        "location, to tell apps and games apart. It never records or hears any audio, and never touches your "
        "microphone. The only macOS permission it asks for is Automation (Privacy & Security > Automation): "
        "once for Spotify and once for Apple Music, so it can lower, pause and resume them through their own "
        "AppleScript commands. It can't control any other app this way. It needs no Screen & System Audio "
        "Recording, Accessibility, Input Monitoring or Full Disk Access permission, and watches no keys (there "
        "is no hotkey on macOS yet). It keeps its settings and a small activity log in ~/Library/Application "
        "Support/SpotifyDucker. It adds a login item (one file in ~/Library/LaunchAgents) only if you turn on "
        "Start at login. It opens only the files you pick. It runs without admin rights and never changes "
        "its own app. It uses the internet only when you press Check for updates, which saves a verified new "
        ".dmg to your Downloads folder if you say yes."
    )
else:
    ABOUT_ACCESS = (
        "What it can access: the list of apps playing sound in PulseAudio or PipeWire, a peak loudness number "
        "for each (the same meter your volume control panel shows, about 25 numbers a second; no audio is "
        "received or saved, and Strict mode turns even this off), and the volume of your music players only. "
        "It never touches your microphone. It pauses and resumes music through the standard MPRIS media "
        "controls. It keeps its settings and a small activity log in ~/.config/SpotifyDucker, and adds a "
        "login entry only if you turn on Start at login. It opens only the files you pick. It runs as your "
        "normal user, and it uses the internet only when you press Check for updates. The on/off hotkey is "
        "Windows-only; use the tray menu instead."
    )

ABOUT_USAGE = (
    "Computer use: very light. It checks "
    + ("which apps are playing" if sys.platform == "darwin" else "each app's loudness")
    + " 30 times a second, typically using "
    "about 1% of one CPU core and about 40 to 80 MB of memory, as a single process. No graphics card use, and no network use unless you check for updates."
)


class SettingsActions:
    # Each window sets: win, s, store, on_saved, request_quit, play_test
    # and implements: _refill_lists(), _set_undo_enabled(bool), _set_test_status(str),
    #                 _set_update_status(str), _set_update_busy(bool), close()

    # ------------------------------------------------------------ undo
    def _init_history(self):
        self._history: list[tuple] = []
        self.base = copy.deepcopy(self.s)      # what this window started from (see SettingsStore.save_changes)
        self._touched: set[str] = set()        # fields to save even if they look unchanged

    def _push(self):
        """Remember the lists before a change, so Undo can put them back."""
        self._history.append(copy.deepcopy((self.s.rules, self.s.games, self.s.music_players)))
        del self._history[:-50]
        self._set_undo_enabled(True)

    def undo(self):
        if not self._history:
            return
        rules, games, players = self._history.pop()
        self.s.rules[:] = rules
        self.s.games[:] = games
        self.s.music_players[:] = players
        self._refill_lists()
        self._set_undo_enabled(bool(self._history))

    def _add_unique(self, items, name):
        name = normalize_name(name)
        if name and name.lower() not in [x.lower() for x in items]:
            self._push()
            items.append(name)
            return True
        return False

    # ------------------------------------------------------------ files
    def _ask_exe(self, title):
        from .osal import program_types
        start, types = program_types()
        return filedialog.askopenfilename(parent=self.win, title=title, initialdir=start, filetypes=types)

    def _export(self):
        path = filedialog.asksaveasfilename(parent=self.win, title="Export settings", defaultextension=".json",
                                            initialfile="SpotifyDucker-settings.json",
                                            filetypes=[("Settings file", "*.json")])
        if not path:
            return
        data = json.loads(self.store.copy().to_json())
        for name in (*ENGINE_FIELDS, "snooze_until"):
            data.pop(name, None)
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            messagebox.showinfo("Export", "Saved. (This exports your last saved settings.)", parent=self.win)
        except OSError as exc:
            messagebox.showerror("Export", f"Couldn't save the file: {exc}", parent=self.win)

    def _import(self):
        path = filedialog.askopenfilename(parent=self.win, title="Import settings",
                                          filetypes=[("Settings file", "*.json")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig") as f:   # -sig: Notepad may add a BOM
                data = json.load(f)
            new = settings_from_import(data)
        except Exception as exc:
            messagebox.showerror("Import", f"That file couldn't be read as settings: {exc}", parent=self.win)
            return
        if not messagebox.askyesno("Import", "Replace your current settings with the ones in this file?",
                                   parent=self.win):
            return
        new.setup_done = True
        self.store.replace(new)
        self.on_saved()
        messagebox.showinfo("Import", "Imported. Open Settings again to see them.", parent=self.win)
        self.close()

    def _open_folder(self):
        from .settings import app_folder
        try:
            os.makedirs(app_folder(), exist_ok=True)
            from .osal import open_path
            open_path(app_folder())
        except Exception as exc:
            log.write(f"Couldn't open the settings folder: {exc!r}")

    # ------------------------------------------------- reset / uninstall
    def _reset_first_run(self):
        req = getattr(self, "request_reset", None)
        if req is None:
            return
        if messagebox.askyesno(
                "Reset to first-run",
                "Put every setting back to how it was on the first day, clear the activity log, and turn "
                "off starting at sign-in?\n\nThe first-run setup will open again. Your music is left as it "
                "is. This can't be undone (use Export first if you want a copy).",
                icon="warning", default="no", parent=self.win):
            req()

    def _uninstall(self):
        req = getattr(self, "request_uninstall", None)
        if req is None:
            return
        from .uninstall import program_folder
        folder = program_folder()
        what = ("your settings, the activity log, update downloads it kept, and the start-at-sign-in "
                "entry")
        if folder:
            what += (f", and the app itself ({folder})" if sys.platform == "darwin"
                     else f", and the app itself (the program files in {folder})")
        if not messagebox.askyesno(
                "Uninstall Spotify Ducker",
                f"This puts your music back to its normal volume, closes the app, and removes {what}."
                "\n\nFiles you saved yourself, like exported settings, are kept. This can't be undone."
                "\n\nUninstall now?",
                icon="warning", default="no", parent=self.win):
            return
        req()

    # ------------------------------------------------------------- test
    def _test(self):
        if self.play_test is None:
            return
        ok = self.play_test()
        where = "menu bar" if sys.platform == "darwin" else "tray"
        self._set_test_status(f"Playing... watch the {where} icon." if ok else "A test is already playing.")
        self.win.after(9000, lambda: self._set_test_status(""))

    # ---------------------------------------------------------- updates
    # ------------------------------------------------------------ debug info
    def _copy_debug(self, on_status=lambda text: None):
        """Record raw meter readings for a few seconds, then show them and copy them to the clipboard."""
        engine = getattr(self, "get_engine", lambda: None)()
        if engine is None:
            on_status("The app isn't running its checks yet.")
            return
        engine.request_debug(4.0)
        on_status("Recording for 4 seconds... move your music player's volume slider now.")

        def poll(tries=0):
            text = engine.debug_result
            if text is None and tries < 60:
                self.win.after(200, lambda: poll(tries + 1))
                return
            if text is None:
                on_status("No readings came back.")
                return
            try:
                self.win.clipboard_clear()
                self.win.clipboard_append(text)
            except Exception as exc:
                log.write(f"Couldn't copy debug info to the clipboard: {exc!r}")
            on_status("Debug info copied. Paste it into the chat.")
            self._show_text("Debug info", text)

        self.win.after(200, poll)

    def _show_text(self, title, text):
        import tkinter as tk
        top = tk.Toplevel(self.win)
        top.title(title)
        top.transient(self.win)
        box = tk.Text(top, width=110, height=min(30, text.count("\n") + 3), wrap="none", font=("Consolas", 10))
        box.insert("1.0", text)
        box.configure(state="disabled")
        box.pack(fill="both", expand=True, padx=8, pady=(8, 4))

        def copy():
            top.clipboard_clear()
            top.clipboard_append(text)

        bar = tk.Frame(top)
        bar.pack(fill="x", padx=8, pady=(0, 8))
        tk.Button(bar, text="Copy", command=copy, width=10).pack(side="right", padx=4)
        tk.Button(bar, text="Close", command=top.destroy, width=10).pack(side="right")

    def _background(self, work, done):
        """Run network work off the UI thread, then call done(result, error) on the UI thread."""
        box = {}

        def run():
            try:
                box["result"] = work()
            except Exception as exc:
                box["error"] = exc
            box["finished"] = True

        def poll():
            if box.get("finished"):
                done(box.get("result"), box.get("error"))
            else:
                self.win.after(200, poll)

        threading.Thread(target=run, daemon=True).start()
        poll()

    def _check_updates(self):
        from . import updater
        self._set_update_busy(True)
        self._set_update_status("Asking GitHub...")

        def done(info, err):
            self._set_update_busy(False)
            if err is not None:
                self._set_update_status(f"Couldn't check: {err}")
                return
            if not info["available"]:
                self._set_update_status("You have the latest version.")
                return
            self._set_update_status(f"Version {info['version']} is available.")
            notes = f"\n\nWhat's new:\n{info['notes']}" if info["notes"] else ""
            if messagebox.askyesno("Update available", f"Version {info['version']} is available.{notes}"
                                   "\n\nDownload it now?", parent=self.win):
                self._download_update(info)

        self._background(updater.check, done)

    def _download_update(self, info):
        from . import updater
        self._set_update_busy(True)
        self._set_update_status("Downloading and checking the fingerprint...")

        def done(path, err):
            self._set_update_busy(False)
            if err is not None:
                self._set_update_status(f"Update stopped: {err}")
                return
            if updater.can_self_install(path) and self.request_quit:
                if not messagebox.askyesno("Ready to install", "Downloaded and verified. Restart Spotify "
                                           "Ducker now to finish?", parent=self.win):
                    self._set_update_status("Not installed. Check for updates again when you're ready.")
                    return
                try:
                    updater.install_and_restart(path)
                    self.request_quit()
                    self.close()
                    return
                except OSError as exc:
                    self._set_update_status(f"Couldn't swap in the new version: {exc}")
                    return
            self._set_update_status(f"Downloaded and verified: {path}. This folder can't be updated in place, "
                                    "so quit the app and unpack that file over it.")

        self._background(lambda: updater.download(info), done)
