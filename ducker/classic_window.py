"""The Classic settings window: plain grey Tkinter widgets, the old-school look.

Same settings and features as the Modern window; pick between them under Options > Window style.
"""
from __future__ import annotations

import tkinter as tk
from datetime import datetime, timedelta
from tkinter import messagebox, simpledialog, ttk

from .osal import (
    BROWSE_APP,
    DATA_FOLDER,
    HOTKEY_NOTE,
    HOTKEY_SUPPORTED,
    IS_MAC,
    IS_WINDOWS,
    RUNS_QUIETLY,
    STARTUP_LABEL,
    SYSTEM_SOUNDS_LABEL,
    THIS_COMPUTER,
    TRAY_MENU,
    pick_title,
)
from .settings import (
    ACTION_LABELS,
    ACTIONS,
    DEFAULT,
    FADE,
    IGNORE,
    PAUSE,
    AppRule,
    Settings,
    normalize_name,
    parse_hhmm,
)
from .settings_common import ABOUT_ACCESS, ABOUT_USAGE, ABOUT_WHAT, CLASSIC, MODERN, SettingsActions

LABEL_TO_ACTION = {v: k for k, v in ACTION_LABELS.items()}
GAME_ACTIONS = [FADE, PAUSE, IGNORE, DEFAULT]
PAD = {"padx": 8, "pady": 4}


def classic_style(widget):
    style = ttk.Style(widget)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    style.configure("Hint.TLabel", foreground="#5b6270")
    style.configure("Title.TLabel", font=("TkDefaultFont", 10, "bold"))
    # The mouse wheel never changes number boxes or drop-downs; it only scrolls lists.
    for cls in ("TSpinbox", "TCombobox", "TScale", "Spinbox", "Scale"):
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>", "<Shift-MouseWheel>"):
            widget.bind_class(cls, seq, lambda e: "break")
    return style


class ClassicSettingsWindow(SettingsActions):
    def __init__(self, root, store, get_snapshot, on_saved,
                 get_startup=lambda: False, set_startup=lambda on: None, icon_image=None,
                 start_page="General", play_test=None, request_quit=None):
        self.store = store
        self.get_snapshot = get_snapshot
        self.on_saved = on_saved
        self.set_startup = set_startup
        self.play_test = play_test
        self.request_quit = request_quit
        self.s: Settings = store.copy()
        self._init_history()

        self.win = tk.Toplevel(root)
        self.win.title("Spotify Ducker settings")
        self.win.geometry("780x620")
        self.win.minsize(720, 580)
        self.win.configure(background="#dcdad5")
        if icon_image is not None:
            self.win.iconphoto(False, icon_image)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Control-z>", lambda e: self.undo())
        classic_style(self.win)

        self.nb = ttk.Notebook(self.win)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(10, 0))
        self._general_tab()
        self._rules_tab()
        self._schedule_tab()
        self._options_tab(get_startup())
        self._activity_tab()
        self._about_tab()

        bar = ttk.Frame(self.win)
        bar.pack(fill="x", padx=10, pady=10)
        ttk.Button(bar, text="Cancel", command=self.close).pack(side="right")
        ttk.Button(bar, text="Save", command=self.save).pack(side="right", padx=6)
        self.undo_btn = ttk.Button(bar, text="Undo", command=self.undo, state="disabled")
        self.undo_btn.pack(side="left")
        ttk.Label(bar, text="Changes apply when you press Save.", style="Hint.TLabel").pack(side="left", padx=8)

        self.show_tab(start_page)
        self._refresh_live()
        self._refresh_activity()

    # ------------------------------------------------- hooks for actions
    def _refill_lists(self):
        self._fill_rules()
        self._fill_lb(self.games_lb, self.s.games)
        self._fill_lb(self.players_lb, self.s.music_players)

    def _set_undo_enabled(self, on):
        self.undo_btn.configure(state="normal" if on else "disabled")

    def _set_test_status(self, text):
        self.test_var.set(text)

    def _set_update_status(self, text):
        self.update_var.set(text)

    def _set_update_busy(self, busy):
        self.update_btn.configure(state="disabled" if busy else "normal")

    def show_tab(self, name):
        tabs = {"General": 0, "App rules": 1, "Games": 1, "Playing now": 1, "Schedule": 2,
                "Options": 3, "Activity": 4, "activity": 4, "About": 5}
        self.nb.select(tabs.get(name, 0))
        if name == "Games":
            self.sub_nb.select(1)
        elif name == "Playing now":
            self.sub_nb.select(2)

    # ------------------------------------------------------------ General
    def _general_tab(self):
        f = ttk.Frame(self.nb, padding=12)
        self.nb.add(f, text="General")
        s = self.s
        ttk.Label(f, text="When another app plays sound", style="Title.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        self.mode = tk.StringVar(value=s.mode)
        ttk.Radiobutton(f, text="Lower the music (fade it down, then back up)", value=FADE,
                        variable=self.mode).grid(row=1, column=0, columnspan=3, sticky="w", **PAD)
        ttk.Radiobutton(f, text="Pause the music (press play again afterwards)", value=PAUSE,
                        variable=self.mode).grid(row=2, column=0, columnspan=3, sticky="w", **PAD)

        ttk.Separator(f).grid(row=3, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(f, text="Lowering", style="Title.TLabel").grid(row=4, column=0, columnspan=3, sticky="w")
        self.level = tk.IntVar(value=s.duck_level)
        ttk.Label(f, text="Lower music to").grid(row=5, column=0, sticky="w", **PAD)
        ttk.Scale(f, from_=0, to=100, variable=self.level, length=240,
                  command=lambda v: self.level.set(round(float(v)))).grid(row=5, column=1, sticky="w", **PAD)
        lv = ttk.Frame(f)
        lv.grid(row=5, column=2, sticky="w")
        ttk.Label(lv, textvariable=self.level).pack(side="left")
        ttk.Label(lv, text="% of its normal volume", style="Hint.TLabel").pack(side="left", padx=4)
        self.fade_out = self._spin(f, 6, "Fade down over", s.fade_out_ms, 0, 10000, 100, "milliseconds")
        self.fade_in = self._spin(f, 7, "Fade back up over", s.fade_in_ms, 0, 10000, 100, "milliseconds")

        ttk.Separator(f).grid(row=8, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(f, text="Timing", style="Title.TLabel").grid(row=9, column=0, columnspan=3, sticky="w")
        self.restore = self._spin(f, 10, "Bring music back after", s.restore_delay_s, 0, 120, 0.5, "seconds of quiet")
        self.min_sound = self._spin(f, 11, "Ignore sounds shorter than", s.min_sound_ms, 0, 10000, 100,
                                    "ms (skips notification dings)")
        self.threshold = self._spin(f, 12, "Count an app as playing above", s.threshold_pct, 0.1, 50, 0.5, "% loudness")
        self.ignore_sys = tk.BooleanVar(value=s.ignore_system_sounds)
        ttk.Checkbutton(f, text=SYSTEM_SOUNDS_LABEL, variable=self.ignore_sys).grid(
            row=13, column=0, columnspan=3, sticky="w", **PAD)

        ttk.Separator(f).grid(row=14, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(f, text="Try it", style="Title.TLabel").grid(row=15, column=0, columnspan=3, sticky="w")
        ttk.Button(f, text="Play test sound", command=self._test).grid(row=16, column=0, sticky="w", **PAD)
        self.test_var = tk.StringVar(value="Start your music first. It should dip, then come back after the chime.")
        ttk.Label(f, textvariable=self.test_var, style="Hint.TLabel").grid(row=16, column=1, columnspan=2, sticky="w")
        f.columnconfigure(2, weight=1)

    def _spin(self, parent, row, label, value, lo, hi, step, unit):
        var = tk.DoubleVar(value=value)
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", **PAD)
        ttk.Spinbox(parent, from_=lo, to=hi, increment=step, textvariable=var, width=10).grid(
            row=row, column=1, sticky="w", **PAD)
        ttk.Label(parent, text=unit, style="Hint.TLabel").grid(row=row, column=2, sticky="w")
        return var

    # ---------------------------------------------------------- App rules
    def _rules_tab(self):
        outer = ttk.Frame(self.nb, padding=8)
        self.nb.add(outer, text="App rules")
        self.sub_nb = sub = ttk.Notebook(outer)
        sub.pack(fill="both", expand=True)

        apps = ttk.Frame(sub, padding=10)
        sub.add(apps, text="Apps")
        ttk.Label(apps, text="Choose what happens to the music when a specific app plays sound. "
                  "Apps not listed use the main setting.", style="Hint.TLabel", wraplength=680).pack(anchor="w")
        cols = ("app", "action", "level")
        self.rules_tv = ttk.Treeview(apps, columns=cols, show="headings", height=9, selectmode="browse")
        for c, t, w in (("app", "App", 220), ("action", "When it plays", 250), ("level", "Music level", 120)):
            self.rules_tv.heading(c, text=t)
            self.rules_tv.column(c, width=w, anchor="w")
        self.rules_tv.pack(fill="both", expand=True, pady=6)
        self.rules_tv.bind("<<TreeviewSelect>>", lambda e: self._load_rule_into_editor())

        ed = ttk.Frame(apps)
        ed.pack(fill="x")
        self.rule_app = tk.StringVar()
        self.rule_action = tk.StringVar(value=ACTION_LABELS[PAUSE])
        self.rule_level = tk.StringVar(value="")
        ttk.Label(ed, text="App").grid(row=0, column=0, sticky="w")
        ttk.Entry(ed, textvariable=self.rule_app, width=22).grid(row=1, column=0, sticky="w", padx=(0, 6))
        ttk.Label(ed, text="When it plays").grid(row=0, column=1, sticky="w")
        ttk.Combobox(ed, textvariable=self.rule_action, state="readonly", width=28,
                     values=[ACTION_LABELS[a] for a in ACTIONS]).grid(row=1, column=1, sticky="w", padx=(0, 6))
        ttk.Label(ed, text="Music level %").grid(row=0, column=2, sticky="w")
        ttk.Spinbox(ed, from_=0, to=100, increment=5, textvariable=self.rule_level, width=8).grid(
            row=1, column=2, sticky="w", padx=(0, 6))
        eb = ttk.Frame(ed)
        eb.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Button(eb, text="Add / update rule", command=self._apply_rule).pack(side="left", padx=(0, 6))
        ttk.Button(eb, text=BROWSE_APP, command=self._browse_rule).pack(side="left", padx=(0, 6))
        ttk.Button(eb, text="Remove", command=self._remove_rule).pack(side="left")
        ttk.Label(apps, text="Leave Music level empty to use the main level.", style="Hint.TLabel").pack(anchor="w", pady=(8, 0))
        self._fill_rules()

        games = ttk.Frame(sub, padding=10)
        sub.add(games, text="Games")
        s = self.s
        ttk.Label(games, text="Games play sound all the time, so they get their own setting.",
                  style="Hint.TLabel").grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(games, text="When a game plays").grid(row=1, column=0, sticky="w", **PAD)
        self.games_action = tk.StringVar(value=ACTION_LABELS[s.games_action])
        ttk.Combobox(games, textvariable=self.games_action, state="readonly", width=30,
                     values=[ACTION_LABELS[a] for a in GAME_ACTIONS]).grid(row=1, column=1, sticky="w", **PAD)
        ttk.Label(games, text="Lower music to").grid(row=2, column=0, sticky="w", **PAD)
        gl = ttk.Frame(games)
        gl.grid(row=2, column=1, sticky="w", **PAD)
        self.games_level = tk.IntVar(value=s.games_level)
        ttk.Spinbox(gl, from_=0, to=100, increment=5, textvariable=self.games_level, width=8).pack(side="left")
        ttk.Label(gl, text="% while a game is playing", style="Hint.TLabel").pack(side="left", padx=6)
        self.games_auto = tk.BooleanVar(value=s.games_auto_detect)
        ttk.Checkbutton(games, text="Detect games automatically (Steam, Epic, GOG, Xbox, EA, Ubisoft, Riot, Battle.net, itch, Amazon)",
                        variable=self.games_auto).grid(row=3, column=0, columnspan=4, sticky="w", **PAD)
        ttk.Label(games, text="Games you added yourself").grid(row=4, column=0, columnspan=2, sticky="w", **PAD)
        self.games_lb = tk.Listbox(games, height=8, activestyle="none")
        self.games_lb.grid(row=5, column=0, columnspan=2, sticky="nsew", padx=8)
        self._fill_lb(self.games_lb, s.games)
        btns = ttk.Frame(games)
        btns.grid(row=5, column=2, sticky="n")
        ttk.Button(btns, text=BROWSE_APP, command=self._browse_game).pack(fill="x", pady=2)
        ttk.Button(btns, text="Type a name...", command=self._type_game).pack(fill="x", pady=2)
        ttk.Button(btns, text="Remove", command=lambda: self._lb_remove(self.games_lb, self.s.games)).pack(fill="x", pady=2)
        ttk.Label(games, text="An app with its own rule on the Apps tab uses that rule instead.",
                  style="Hint.TLabel").grid(row=6, column=0, columnspan=4, sticky="w", **PAD)
        games.columnconfigure(1, weight=1)
        games.rowconfigure(5, weight=1)

        live = ttk.Frame(sub, padding=10)
        sub.add(live, text="Playing now")
        ttk.Label(live, text="Apps that have sound open right now. Pick one to give it a rule.",
                  style="Hint.TLabel").pack(anchor="w")
        self.live_tv = ttk.Treeview(live, columns=("app", "level", "role"), show="headings", height=11, selectmode="browse")
        for c, t, w in (("app", "App", 180), ("level", "Level", 150), ("role", "Treated as", 320)):
            self.live_tv.heading(c, text=t)
            self.live_tv.column(c, width=w, anchor="w")
        self.live_tv.pack(fill="both", expand=True, pady=6)
        lb = ttk.Frame(live)
        lb.pack(fill="x")
        ttk.Button(lb, text="Make a rule for this app", command=self._rule_from_live).pack(side="left")
        ttk.Button(lb, text="Add to Games", command=self._game_from_live).pack(side="left", padx=6)
        ttk.Button(lb, text="Add as a music player", command=self._player_from_live).pack(side="left")
        db = ttk.Frame(live)
        db.pack(fill="x", pady=(8, 0))
        self.debug_var = tk.StringVar(value="Meter looks wrong? Press, then move your music player's own volume slider.")
        ttk.Button(db, text="Copy debug info", command=lambda: self._copy_debug(self.debug_var.set)).pack(side="left")
        ttk.Label(db, textvariable=self.debug_var, style="Hint.TLabel").pack(side="left", padx=8)

    def _fill_rules(self):
        self.rules_tv.delete(*self.rules_tv.get_children())
        for r in sorted(self.s.rules, key=lambda r: r.app.lower()):
            level = "" if r.action in (PAUSE, IGNORE) else (f"{r.level}%" if r.level is not None else "Main level")
            self.rules_tv.insert("", "end", iid=r.app.lower(), values=(r.app, ACTION_LABELS[r.action], level))

    @staticmethod
    def _fill_lb(lb, items):
        lb.delete(0, "end")
        for x in items:
            lb.insert("end", x)

    def _load_rule_into_editor(self):
        sel = self.rules_tv.selection()
        r = self.s.rule_for(sel[0]) if sel else None
        if r:
            self.rule_app.set(r.app)
            self.rule_action.set(ACTION_LABELS[r.action])
            self.rule_level.set("" if r.level is None else str(r.level))

    def _apply_rule(self, path=""):
        name = normalize_name(self.rule_app.get())
        if not name:
            messagebox.showinfo("App rules", f"Type an app name or use {BROWSE_APP.rstrip('.')} first.", parent=self.win)
            return
        lvl = self.rule_level.get().strip()
        level = int(float(lvl)) if lvl.replace(".", "", 1).isdigit() else None
        self._push()
        self.s.rules = [r for r in self.s.rules if r.app.lower() != name.lower()]
        self.s.rules.append(AppRule(app=name, action=LABEL_TO_ACTION[self.rule_action.get()], level=level, path=path))
        self._fill_rules()
        self.rules_tv.selection_set(name.lower())

    def _remove_rule(self):
        sel = self.rules_tv.selection()
        if not sel:
            return
        self._push()
        self.s.rules = [r for r in self.s.rules if r.app.lower() not in sel]
        self._fill_rules()

    def _browse_rule(self):
        path = self._ask_exe(pick_title("the app"))
        if path:
            self.rule_app.set(normalize_name(path))
            self._apply_rule(path=path)

    def _browse_game(self):
        path = self._ask_exe(pick_title("the game"))
        if path and self._add_unique(self.s.games, path):
            self._fill_lb(self.games_lb, self.s.games)

    def _type_game(self):
        name = simpledialog.askstring("Add a game", "Game's program name (for example eldenring):", parent=self.win)
        if name and self._add_unique(self.s.games, name):
            self._fill_lb(self.games_lb, self.s.games)

    def _lb_remove(self, lb, items):
        sel = [lb.get(i) for i in lb.curselection()]
        if not sel:
            return
        self._push()
        for name in sel:
            items.remove(name)
        self._fill_lb(lb, items)

    def _live_selected(self):
        sel = self.live_tv.selection()
        return self.live_tv.item(sel[0], "values")[0] if sel else None

    def _rule_from_live(self):
        name = self._live_selected()
        if name:
            self.sub_nb.select(0)
            self.rule_app.set(name)
            existing = self.s.rule_for(name)
            if existing is not None:   # already has a rule: show it rather than overwrite it
                self.rules_tv.selection_set(existing.app.lower())
                self.rules_tv.see(existing.app.lower())
                return
            self._apply_rule()

    def _game_from_live(self):
        name = self._live_selected()
        if name and self._add_unique(self.s.games, name):
            self._fill_lb(self.games_lb, self.s.games)
            self.sub_nb.select(1)

    def _player_from_live(self):
        name = self._live_selected()
        if name and self._add_unique(self.s.music_players, name):
            self._fill_lb(self.players_lb, self.s.music_players)

    def _refresh_live(self):
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            rows = {}
            for r in self.get_snapshot():
                k = r.name.lower()
                if k not in rows or r.peak > rows[k].peak:
                    rows[k] = r
            existing = set(self.live_tv.get_children())
            for iid in existing - set(rows):
                self.live_tv.delete(iid)
            for k in sorted(rows):
                r = rows[k]
                level = max(0.0, min(1.0, r.peak))
                bars = int(round(level * 12))
                values = (r.name, "█" * bars + "·" * (12 - bars) + f" {round(level * 100)}%", r.role)
                if k in existing:
                    self.live_tv.item(k, values=values)   # update in place: no flicker
                else:
                    self.live_tv.insert("", "end", iid=k, values=values)
        except Exception:
            pass
        showing = self.nb.index("current") == 1 and self.sub_nb.index("current") == 2
        self.win.after(33 if showing else 500, self._refresh_live)  # 30 times a second while visible

    # ----------------------------------------------------------- Schedule
    def _schedule_tab(self):
        f = ttk.Frame(self.nb, padding=12)
        self.nb.add(f, text="Schedule")
        s = self.s
        ttk.Label(f, text="Quiet hours", style="Title.TLabel").grid(row=0, column=0, columnspan=4, sticky="w")
        self.quiet_on = tk.BooleanVar(value=s.quiet_hours_enabled)
        ttk.Checkbutton(f, text="Stay off every day between", variable=self.quiet_on).grid(row=1, column=0, sticky="w", **PAD)
        self.quiet_start = tk.StringVar(value=s.quiet_start)
        self.quiet_end = tk.StringVar(value=s.quiet_end)
        ttk.Entry(f, textvariable=self.quiet_start, width=7).grid(row=1, column=1, sticky="w")
        ttk.Label(f, text="and").grid(row=1, column=2, padx=6)
        ttk.Entry(f, textvariable=self.quiet_end, width=7).grid(row=1, column=3, sticky="w")
        ttk.Label(f, text="24-hour time, for example 22:00 and 07:00", style="Hint.TLabel").grid(
            row=2, column=0, columnspan=4, sticky="w", **PAD)
        ttk.Separator(f).grid(row=3, column=0, columnspan=6, sticky="ew", pady=12)
        ttk.Label(f, text="Snooze", style="Title.TLabel").grid(row=4, column=0, columnspan=4, sticky="w")
        row = ttk.Frame(f)
        row.grid(row=5, column=0, columnspan=6, sticky="w", **PAD)
        for text, mins in (("15 minutes", 15), ("1 hour", 60), ("3 hours", 180)):
            ttk.Button(row, text=text, command=lambda m=mins: self._snooze(m)).pack(side="left", padx=(0, 6))
        ttk.Button(row, text="Turn back on", command=lambda: self._snooze(0)).pack(side="left", padx=(12, 0))
        self.snooze_var = tk.StringVar()
        ttk.Label(f, textvariable=self.snooze_var, style="Hint.TLabel").grid(row=6, column=0, columnspan=6, sticky="w", **PAD)
        self._snooze(None)

    def _snooze(self, minutes):
        if minutes is not None:
            self._touched.add("snooze_until")
            self.s.snooze_until = ((datetime.now() + timedelta(minutes=minutes)).isoformat(timespec="seconds")
                                   if minutes else None)
            if not minutes:   # "Turn back on" also undoes switching it off from the tray or hotkey
                self.s.enabled = True
                self._touched.add("enabled")
        until = self.s.snoozed(datetime.now())
        self.snooze_var.set(f"Snoozed until {until:%H:%M} (saved when you press Save)." if until
                            else f"Not snoozed. {TRAY_MENU.capitalize()}" + (" and the hotkey" if HOTKEY_SUPPORTED else "") + " can also snooze or turn it off.")

    # ------------------------------------------------------------ Options
    def _options_tab(self, startup_on):
        from .version import __version__
        f = ttk.Frame(self.nb, padding=12)
        self.nb.add(f, text="Options")
        s = self.s
        ttk.Label(f, text="On/off hotkey", style="Title.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        self.hotkey_on = tk.BooleanVar(value=s.hotkey_enabled)
        ttk.Checkbutton(f, text="Turn on and off with", variable=self.hotkey_on).grid(row=1, column=0, sticky="w", **PAD)
        self.hotkey = tk.StringVar(value=s.hotkey)
        ttk.Entry(f, textvariable=self.hotkey, width=18).grid(row=1, column=1, sticky="w")
        if not HOTKEY_SUPPORTED:
            ttk.Label(f, text=f"({HOTKEY_NOTE})", style="Hint.TLabel").grid(row=1, column=2, sticky="w")
        self.startup = tk.BooleanVar(value=startup_on)
        ttk.Checkbutton(f, text=f"{STARTUP_LABEL} ({RUNS_QUIETLY})", variable=self.startup).grid(
            row=2, column=0, columnspan=3, sticky="w", **PAD)
        self.strict = None
        if not IS_WINDOWS and not IS_MAC:   # macOS is always "strict": it reads no levels
            self.strict = tk.BooleanVar(value=s.linux_strict_meter)
            ttk.Checkbutton(f, text="Strict mode: never read loudness, only whether each app's stream is running",
                            variable=self.strict).grid(row=12, column=0, columnspan=3, sticky="w", **PAD)
        self.ui_style = tk.StringVar(value=s.ui_style)
        st = ttk.Frame(f)
        st.grid(row=3, column=0, columnspan=3, sticky="w", **PAD)
        ttk.Label(st, text="Window style:").pack(side="left")
        ttk.Radiobutton(st, text="Modern", value=MODERN, variable=self.ui_style).pack(side="left", padx=6)
        ttk.Radiobutton(st, text="Classic", value=CLASSIC, variable=self.ui_style).pack(side="left")
        ttk.Label(st, text="(applies next time a window opens)", style="Hint.TLabel").pack(side="left", padx=6)

        ttk.Separator(f).grid(row=4, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(f, text="Music players", style="Title.TLabel").grid(row=5, column=0, columnspan=3, sticky="w")
        self.players_lb = tk.Listbox(f, height=4, activestyle="none")
        self.players_lb.grid(row=6, column=0, columnspan=2, sticky="nsew", padx=8, pady=4)
        self._fill_lb(self.players_lb, s.music_players)
        b = ttk.Frame(f)
        b.grid(row=6, column=2, sticky="nw")
        ttk.Button(b, text=BROWSE_APP, command=self._browse_player).pack(fill="x", pady=2)
        ttk.Button(b, text="Remove", command=lambda: self._lb_remove(self.players_lb, self.s.music_players)).pack(fill="x", pady=2)

        ttk.Separator(f).grid(row=7, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(f, text="Back up, updates and privacy", style="Title.TLabel").grid(row=8, column=0, columnspan=3, sticky="w")
        row = ttk.Frame(f)
        row.grid(row=9, column=0, columnspan=3, sticky="w", **PAD)
        ttk.Button(row, text="Export settings...", command=self._export).pack(side="left")
        ttk.Button(row, text="Import settings...", command=self._import).pack(side="left", padx=6)
        ttk.Button(row, text="Open settings folder", command=self._open_folder).pack(side="left")
        row = ttk.Frame(f)
        row.grid(row=10, column=0, columnspan=3, sticky="w", **PAD)
        self.update_btn = ttk.Button(row, text="Check for updates", command=self._check_updates)
        self.update_btn.pack(side="left")
        self.update_var = tk.StringVar(value=f"You have version {__version__}. Only checks when you press this.")
        ttk.Label(row, textvariable=self.update_var, style="Hint.TLabel", wraplength=480).pack(side="left", padx=8)
        ttk.Label(f, text="Privacy: offline except the update button, never records audio, needs no admin rights. "
                  f"Settings and a small log are kept in {DATA_FOLDER}.", style="Hint.TLabel",
                  wraplength=640).grid(row=11, column=0, columnspan=3, sticky="w", **PAD)
        row = ttk.Frame(f)
        row.grid(row=13, column=0, columnspan=3, sticky="w", **PAD)
        ttk.Button(row, text="Reset to first-run...", command=self._reset_first_run).pack(side="left")
        ttk.Button(row, text="Uninstall...", command=self._uninstall).pack(side="left", padx=6)
        ttk.Label(row, text="Uninstall puts your music back, then removes everything.",
                  style="Hint.TLabel").pack(side="left", padx=6)
        f.columnconfigure(1, weight=1)
        f.rowconfigure(6, weight=1)

    def _browse_player(self):
        path = self._ask_exe(pick_title("the music app"))
        if path and self._add_unique(self.s.music_players, path):
            self._fill_lb(self.players_lb, self.s.music_players)

    # ----------------------------------------------------------- Activity
    def _activity_tab(self):
        from . import log
        self._log = log
        f = ttk.Frame(self.nb, padding=12)
        self.nb.add(f, text="Activity")
        ttk.Label(f, text=f"What the app did and why, newest at the bottom. Kept only on {THIS_COMPUTER}.",
                  style="Hint.TLabel").pack(anchor="w")
        box = ttk.Frame(f)
        box.pack(fill="both", expand=True, pady=6)
        self.activity = tk.Text(box, height=20, wrap="word", font=("Courier New", 9), background="#ffffff")
        sb = ttk.Scrollbar(box, command=self.activity.yview)
        self.activity.configure(yscrollcommand=sb.set, state="disabled")
        sb.pack(side="right", fill="y")
        self.activity.pack(side="left", fill="both", expand=True)
        b = ttk.Frame(f)
        b.pack(fill="x")
        ttk.Button(b, text="Clear", command=self._clear_activity).pack(side="left")
        ttk.Button(b, text="Open log file", command=self._open_log).pack(side="left", padx=6)
        self._last_log = None

    def _refresh_activity(self):
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            with open(self._log.path(), encoding="utf-8", errors="replace") as fh:
                text = "".join(fh.readlines()[-300:])
        except OSError:
            text = "Nothing yet. Play some music, then start a video to see the app at work.\n"
        if text != self._last_log:
            self._last_log = text
            self.activity.configure(state="normal")
            self.activity.delete("1.0", "end")
            self.activity.insert("end", text)
            self.activity.configure(state="disabled")
            self.activity.see("end")
        self.win.after(2000, self._refresh_activity)

    def _clear_activity(self):
        try:
            open(self._log.path(), "w").close()
        except OSError:
            pass
        self._last_log = None

    def _open_log(self):
        try:
            from .osal import open_path
            open_path(self._log.path())
        except Exception as exc:
            self._log.write(f"Couldn't open the activity log: {exc!r}")

    # -------------------------------------------------------------- About
    def _about_tab(self):
        from .version import UPDATE_REPO, __version__
        f = ttk.Frame(self.nb, padding=14)
        self.nb.add(f, text="About")
        ttk.Label(f, text=f"Spotify Ducker, version {__version__}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text=ABOUT_WHAT, wraplength=700, justify="left").pack(anchor="w", pady=(10, 0))
        ttk.Label(f, text=ABOUT_ACCESS, wraplength=700, justify="left").pack(anchor="w", pady=(10, 0))
        ttk.Label(f, text=ABOUT_USAGE, wraplength=700, justify="left").pack(anchor="w", pady=(10, 0))
        if UPDATE_REPO:
            ttk.Label(f, text=f"Source code: github.com/{UPDATE_REPO}", style="Hint.TLabel").pack(anchor="w", pady=(12, 0))

    # --------------------------------------------------------------- save
    def save(self):
        s = self.s
        for t in (self.quiet_start.get(), self.quiet_end.get()):
            if parse_hhmm(t) is None:
                messagebox.showerror("Quiet hours", f"'{t}' isn't a time like 22:00.", parent=self.win)
                return
        from .winextras import parse_hotkey
        if HOTKEY_SUPPORTED and self.hotkey_on.get() and parse_hotkey(self.hotkey.get()) is None:
            messagebox.showerror("Hotkey", "Use a hotkey like ctrl+alt+m: at least one of ctrl, alt, shift "
                                 "or win, plus a letter, number or F1 to F24.", parent=self.win)
            return
        try:
            s.mode = self.mode.get()
            s.duck_level = int(self.level.get())
            s.fade_out_ms = int(self.fade_out.get())
            s.fade_in_ms = int(self.fade_in.get())
            s.restore_delay_s = float(self.restore.get())
            s.min_sound_ms = int(self.min_sound.get())
            s.threshold_pct = float(self.threshold.get())
            s.games_level = int(self.games_level.get())
        except (tk.TclError, ValueError):
            messagebox.showerror("Settings", "One of the number boxes has something that isn't a number.", parent=self.win)
            return
        s.ignore_system_sounds = self.ignore_sys.get()
        s.games_action = LABEL_TO_ACTION[self.games_action.get()]
        s.games_auto_detect = self.games_auto.get()
        s.quiet_hours_enabled = self.quiet_on.get()
        s.quiet_start, s.quiet_end = self.quiet_start.get().strip(), self.quiet_end.get().strip()
        s.hotkey_enabled = self.hotkey_on.get()
        s.hotkey = self.hotkey.get().strip().lower()
        s.ui_style = self.ui_style.get()
        if self.strict is not None:
            s.linux_strict_meter = self.strict.get()
        self.store.save_changes(s, self.base, self._touched)
        self.set_startup(self.startup.get())
        self.on_saved()
        self.close()

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass
