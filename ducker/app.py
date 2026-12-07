"""Starts everything: the audio engine thread, the tray icon, the hotkey and the settings window."""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime, timedelta

import customtkinter as ctk
import pystray
from PIL import ImageTk

from . import icons, log, testsound
from .engine import ENGAGED, OFF, Engine
from .settings import FADE, PAUSE, SettingsStore, app_folder


class App:
    def __init__(self):
        from . import osal
        self.win = osal
        self.store = SettingsStore()
        self.stop = threading.Event()
        self.ui = queue.Queue()
        self.engine: Engine | None = None
        self.engine_ready = threading.Event()
        self.hotkey = None
        self.settings_window = None

        from . import ui_theme
        ui_theme.apply()
        self.root = ctk.CTk()
        self.root.withdraw()
        self.quick = None
        self._tk_icon = ImageTk.PhotoImage(icons.make_icon(icons.WATCHING, 64))

        self.icon = pystray.Icon(
            "SpotifyDucker", icons.make_icon(icons.WATCHING, 64), "Spotify Ducker", menu=self._menu())

    # ------------------------------------------------------------- tray
    def _menu(self):
        M, I = pystray.Menu, pystray.MenuItem  # noqa: E741
        s = lambda: self.store.current

        def snooze(minutes):
            def go(icon, item):
                until = (datetime.now() + timedelta(minutes=minutes)).isoformat(timespec="seconds")
                self.store.update(lambda st: (setattr(st, "snooze_until", until), setattr(st, "enabled", True)))
            return go

        def set_mode(mode):
            return lambda icon, item: self.store.update(lambda st: setattr(st, "mode", mode))

        return M(
            I(lambda item: self.engine.status if self.engine else "Starting...", None, enabled=False),
            M.SEPARATOR,
            I(lambda item: f"On   ({s().hotkey})" if s().hotkey_enabled and self.win.HOTKEY_SUPPORTED else "On",
              lambda icon, item: self.toggle(), checked=lambda item: s().enabled and not s().snooze_until),
            I("Quick levels...", lambda icon, item: self.ui.put("quick")),
            I("Snooze", M(
                I("15 minutes", snooze(15)),
                I("1 hour", snooze(60)),
                I("3 hours", snooze(180)),
                I("Turn back on", lambda icon, item: self.store.update(
                    lambda st: (setattr(st, "snooze_until", None), setattr(st, "enabled", True)))),
            )),
            I("When other audio plays", M(
                I("Lower the music", set_mode(FADE), checked=lambda item: s().mode == FADE, radio=True),
                I("Pause the music", set_mode(PAUSE), checked=lambda item: s().mode == PAUSE, radio=True),
            )),
            M.SEPARATOR,
            I("Settings...", lambda icon, item: self.ui.put("settings"), default=True),
            I("Activity log...", lambda icon, item: self.ui.put("activity")),
            I("Open settings folder", lambda icon, item: self._open_folder()),
            M.SEPARATOR,
            I("Quit", lambda icon, item: self.ui.put("quit")),
        )

    def _open_folder(self):
        os.makedirs(app_folder(), exist_ok=True)
        self.win.open_path(app_folder())

    def _on_engine_change(self, engine: Engine):
        if engine.state == OFF:
            state = icons.OFF
        elif engine.state == ENGAGED:
            state = icons.PAUSED if engine.status.startswith("Paused") else icons.LOWERED
        else:
            state = icons.WATCHING
        try:
            self.icon.icon = icons.make_icon(state, 64)
            # Quick status: hover over the tray icon to see what's happening and why.
            tip = "Spotify Ducker\n" + engine.status
            self.icon.title = tip if len(tip) <= 127 else tip[:124] + "..."
            self.icon.update_menu()
        except Exception as exc:
            log.write(f"Tray update failed: {exc!r}")

    def toggle(self):
        def flip(st):
            if st.enabled and not st.snoozed(datetime.now()):
                st.enabled = False
            else:
                st.enabled, st.snooze_until = True, None
        self.store.update(flip)
        on = self.store.current.enabled
        try:
            self.icon.notify("Watching for other audio again." if on else "Turned off. Your music won't be touched.",
                             "Spotify Ducker")
        except Exception as exc:
            log.write(f"Couldn't show the on/off notification: {exc!r}")

    # ------------------------------------------------------------ engine
    def _engine_thread(self):
        try:
            backend = self.win.make_audio_backend(self.store)
        except Exception as exc:
            log.write(f"Couldn't open the system mixer: {exc!r}")
            self.engine_ready.set()
            return
        from .media_worker import BackgroundMedia
        media = BackgroundMedia(self.win.make_media())   # play/pause never block the engine thread
        self.engine = Engine(self.store, backend, media, on_change=self._on_engine_change)
        self.engine_ready.set()
        self.engine.run(self.stop)

    def _apply_hotkey(self):
        if self.hotkey:
            self.hotkey.stop()
            self.hotkey = None
        s = self.store.current
        if s.hotkey_enabled:
            self.hotkey = self.win.Hotkey(s.hotkey, lambda: self.ui.put("toggle"))
            self.hotkey.start()

    # ---------------------------------------------------------------- ui
    def _pump(self):
        try:
            while True:
                msg = self.ui.get_nowait()
                if msg == "settings":
                    self._open_settings()
                elif msg == "quick":
                    self._open_quick()
                elif msg == "activity":
                    self._open_settings()
                    self.settings_window.show_tab("activity")
                elif msg == "toggle":
                    self.toggle()
                elif msg == "quit":
                    self.quit()
                    return
                elif msg == "reset":
                    self.reset_to_first_run()
                elif msg == "uninstall":
                    self.uninstall()
                    return
        except queue.Empty:
            pass
        self.root.after(150, self._pump)

    def _classic(self):
        return self.store.current.ui_style == "classic"

    def _open_quick(self):
        from .popups import ClassicQuickLevels, QuickLevels
        try:
            if self.quick is not None and self.quick.win.winfo_exists():
                self.quick.win.lift()
                return
        except tk.TclError:
            pass
        cls = ClassicQuickLevels if self._classic() else QuickLevels
        self.quick = cls(self.root, self.store,
                                 lambda: list(self.engine.snapshot) if self.engine else [], self._tk_icon)

    def _open_setup(self):
        from .popups import ClassicFirstRunSetup, FirstRunSetup
        cls = ClassicFirstRunSetup if self._classic() else FirstRunSetup
        cls(self.root, self.store, self.win.set_start_with_windows,
                      on_done=lambda: self.icon.notify("I'm by the clock. Right-click me for options.",
                                                       "Spotify Ducker is ready"),
                      icon_image=self._tk_icon)

    def _open_settings(self):
        from .classic_window import ClassicSettingsWindow
        from .settings_window import SettingsWindow
        if self.settings_window is not None:
            try:
                if self.settings_window.win.winfo_exists():
                    self.settings_window.win.deiconify()
                    self.settings_window.win.lift()
                    self.settings_window.win.focus_force()
                    return
            except tk.TclError:
                pass
        cls = ClassicSettingsWindow if self._classic() else SettingsWindow
        self.settings_window = cls(
            self.root, self.store,
            get_snapshot=lambda: list(self.engine.snapshot) if self.engine else [],
            on_saved=self._apply_hotkey,
            get_startup=self.win.get_start_with_windows,
            set_startup=self.win.set_start_with_windows,
            icon_image=self._tk_icon,
            play_test=testsound.play,
            request_quit=lambda: self.ui.put("quit"),
        )
        self.settings_window.get_engine = lambda: self.engine
        self.settings_window.request_reset = lambda: self.ui.put("reset")
        self.settings_window.request_uninstall = lambda: self.ui.put("uninstall")

    def _close_windows(self):
        for w in (self.settings_window, self.quick):
            try:
                if w is not None:
                    w.win.destroy()
            except Exception:
                pass
        self.settings_window = self.quick = None

    def reset_to_first_run(self):
        """Forget every setting, the activity log and the startup entry, then show first-run setup again."""
        from . import uninstall
        from .settings import Settings
        self._close_windows()
        failed = uninstall.remove_user_data(self.win.set_start_with_windows, include_cache=False)
        self.store.replace(Settings())   # keeps any "put the music back" note the engine still needs
        log.write("Reset to first-run settings." + (f" Couldn't remove: {'; '.join(failed)}" if failed else ""))
        self._apply_hotkey()
        self.root.after(300, self._open_setup)

    def uninstall(self):
        """Put the music back, stop, then remove everything the app put on this PC."""
        from tkinter import messagebox

        from . import uninstall
        log.write("Uninstalling: putting the music back, then removing the app's files.")
        self._close_windows()
        self._shutdown()
        self.store.read_only = True     # nothing may recreate the settings file from here on
        log.disable()
        failed = uninstall.remove_user_data(self.win.set_start_with_windows)
        folder = uninstall.program_folder()
        if folder:
            failed += uninstall.remove_program_files(folder)
        if failed:
            text = ("Spotify Ducker has been removed, except for these, which you can delete yourself:\n\n"
                    + "\n".join(failed))
        else:
            text = "Spotify Ducker has been removed from this PC, including its settings."
            if folder and self.win.IS_WINDOWS:
                text += "\n\nThe program files will disappear a moment after this message closes."
            else:
                text += "\n\nYou ran it from source code, so that folder was left as it is."
        try:
            messagebox.showinfo("Spotify Ducker", text)
        except Exception:
            pass
        self.root.quit()

    def quit(self):
        self._shutdown()
        self.root.quit()

    def _shutdown(self):
        log.write("Quitting; putting the music back.")
        self.stop.set()
        if self.hotkey:
            self.hotkey.stop()
        if self._engine_t.is_alive():
            self._engine_t.join(5)
        try:
            self.icon.stop()
        except Exception:
            pass

    def run(self):
        log.write("Started.")
        self._engine_t = threading.Thread(target=self._engine_thread, name="engine", daemon=True)
        self._engine_t.start()
        threading.Thread(target=self.icon.run, name="tray", daemon=True).start()
        self._apply_hotkey()
        if not self.store.current.setup_done:
            self.root.after(1200, self._open_setup)  # first run: three quick questions
        self.root.after(150, self._pump)
        self.root.mainloop()


def arg_after(name):
    try:
        return sys.argv[sys.argv.index(name) + 1]
    except (ValueError, IndexError):
        return None


def main():
    if sys.platform not in ("win32", "linux"):
        print("Spotify Ducker runs on Windows and Linux.")
        return
    if testsound.FLAG in sys.argv:  # a short-lived copy that only plays the test sound
        sys.exit(testsound.child_main(arg_after(testsound.FLAG)))
    from . import osal as winextras
    arg = arg_after

    if arg("--wait-for-pid"):  # started by the updater: let the old copy finish quitting
        try:
            winextras.wait_for_pid(int(arg("--wait-for-pid")))
        except ValueError:
            pass
    if arg("--apply-update"):  # the new version, running from staging, installs itself
        from . import updater
        try:
            updater.apply_update(arg("--apply-update"))
        except Exception as exc:
            log.write(f"Installing the update failed: {exc!r}")
        return
    if arg("--cleanup-staging"):
        from . import updater
        threading.Thread(target=updater.cleanup_staging, args=(arg("--cleanup-staging"),), daemon=True).start()
    if winextras.already_running():
        return
    App().run()
