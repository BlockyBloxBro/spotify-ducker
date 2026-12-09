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

WM_RBUTTONUP = 0x0205


def _tray_icon(*args, **kwargs):
    """On Windows, pystray rebuilds the menu by destroying it, and doing that from the engine thread
    while the menu is open makes it close or glitch. So the menu is built on the tray's own thread,
    just before it opens, and is always up to date."""

    class TrayIcon(pystray.Icon):
        def _on_notify(self, wparam, lparam):
            if sys.platform == "win32" and lparam == WM_RBUTTONUP:
                try:
                    self._update_menu()
                except Exception as exc:
                    log.write(f"Tray menu update failed: {exc!r}")
            return super()._on_notify(wparam, lparam)

    return TrayIcon(*args, **kwargs)


class App:
    MIXER_RETRY_S = 5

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
        # The packaged app has no console, so window errors would vanish: put them in the log.
        self.root.report_callback_exception = self._window_error
        self.store.on_error = lambda text: self.ui.put(("error", text))   # shown once, on the UI thread
        self.quick = None
        self._tk_icon = ImageTk.PhotoImage(icons.make_icon(icons.WATCHING, 64))

        self.icon = _tray_icon(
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
              lambda icon, item: self.toggle(), checked=lambda item: self._switched_on(s())),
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
        if sys.platform == "darwin":
            # AppKit objects may only be touched on the main thread: hand the update to the UI loop.
            self.ui.put(("tray", engine))
            return
        self._update_tray(engine)

    def _update_tray(self, engine: Engine):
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
            if sys.platform != "win32":   # Windows builds the menu fresh each time it opens (see _tray_icon)
                self.icon.update_menu()
        except Exception as exc:
            log.write(f"Tray update failed: {exc!r}")

    @staticmethod
    def _switched_on(st) -> bool:
        """What the tray's "On" shows, and what toggling it flips. A snooze that has run out doesn't count."""
        return st.enabled and st.snoozed(datetime.now()) is None

    def toggle(self):
        def flip(st):
            if self._switched_on(st):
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
        backend, last_error = None, ""
        while backend is None:      # at sign-in the sound system may not be up yet, so keep trying
            try:
                backend = self.win.make_audio_backend(self.store)
            except Exception as exc:
                if repr(exc) != last_error:   # once per new error, not every few seconds
                    last_error = repr(exc)
                    log.write(f"Couldn't open the system mixer, will keep trying: {exc!r}")
                if self.stop.wait(self.MIXER_RETRY_S):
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
        while True:
            try:
                msg = self.ui.get_nowait()
            except queue.Empty:
                break
            try:
                if self._handle(msg):
                    return          # quitting
            except Exception as exc:   # one broken action must not take the whole tray menu (and Quit) with it
                log.write(f"The '{msg}' action failed: {exc!r}")
        self.root.after(150, self._pump)

    @staticmethod
    def _window_error(exc_type, exc, tb):
        import traceback
        log.write("Window error: " + "".join(traceback.format_exception(exc_type, exc, tb, limit=8)))

    def _handle(self, msg) -> bool:
        """Do what the tray menu or hotkey asked. Returns True when the app is quitting."""
        if isinstance(msg, tuple) and msg[0] == "tray":
            self._update_tray(msg[1])
        elif isinstance(msg, tuple) and msg[0] == "error":
            from tkinter import messagebox
            self._tell(messagebox.showwarning, msg[1])
        elif msg == "settings":
            self._open_settings()
        elif msg == "quick":
            self._open_quick()
        elif msg == "activity":
            self._open_settings()
            self.settings_window.show_tab("activity")
        elif msg == "toggle":
            self.toggle()
        elif msg == "quit":
            try:
                self.quit()
            finally:
                self.root.quit()   # whatever went wrong, don't leave it running without a tray icon
            return True
        elif msg == "reset":
            self.reset_to_first_run()
        elif msg == "uninstall":
            try:
                self.uninstall()
            finally:
                self.root.quit()
            return True
        return False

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

    def _say_ready(self):
        where = "in the menu bar. Click me" if sys.platform == "darwin" else "by the clock. Right-click me"
        try:
            self.icon.notify(f"I'm {where} for options.", "Spotify Ducker is ready")
        except Exception as exc:   # pystray has no notifications on macOS
            log.write(f"Couldn't show the ready notification: {exc!r}")

    def _open_setup(self):
        from .popups import ClassicFirstRunSetup, FirstRunSetup
        cls = ClassicFirstRunSetup if self._classic() else FirstRunSetup
        cls(self.root, self.store, self.win.set_start_with_windows,
                      on_done=self._say_ready,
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
        # Windows can't delete a running .exe, so a helper does it once we're gone. It waits only so long,
        # so start it after the message is closed, however long that stays on screen.
        later = bool(folder) and self.win.IS_WINDOWS
        if folder and not later:
            failed += uninstall.remove_program_files(folder)
        self._tell(messagebox.showinfo, uninstall.finished_message(failed, folder, later))
        if folder and later:
            failed = uninstall.remove_program_files(folder)
            if failed:
                self._tell(messagebox.showwarning, "Please delete this yourself:\n\n" + "\n".join(failed))
        self.root.quit()

    @staticmethod
    def _tell(show, text):
        try:
            show("Spotify Ducker", text)
        except Exception as exc:
            log.write(f"Couldn't show a message: {exc!r}")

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
        if sys.platform == "darwin":
            # macOS: the menu bar icon must live on the main thread, which Tk's mainloop owns.
            # run_detached() sets it up without starting a second event loop; Tk's loop drives it.
            self.icon.run_detached()
        else:
            threading.Thread(target=self.icon.run, name="tray", daemon=True).start()
        self._apply_hotkey()
        if not self.store.current.setup_done and not self.store.hold_saves:   # locked file: not a first run
            self.root.after(1200, self._open_setup)  # first run: three quick questions
        self.root.after(150, self._pump)
        self.root.mainloop()


def arg_after(name):
    try:
        return sys.argv[sys.argv.index(name) + 1]
    except (ValueError, IndexError):
        return None


def main():
    if sys.platform not in ("win32", "linux", "darwin"):
        print("Spotify Ducker runs on Windows, macOS and Linux.")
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
            updater.apply_update(arg("--apply-update"), arg("--exe-name"))
        except Exception as exc:
            log.write(f"Installing the update failed: {exc!r}")
        return
    if arg("--cleanup-staging"):
        from . import updater
        threading.Thread(target=updater.cleanup_staging, args=(arg("--cleanup-staging"),), daemon=True).start()
    if winextras.already_running():
        return
    App().run()
