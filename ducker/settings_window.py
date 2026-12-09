"""The settings window, in a modern style (CustomTkinter) that follows the system's light or dark mode.

Pages (left sidebar): General, App rules, Games, Playing now, Schedule, Options, Activity.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from tkinter import messagebox

import customtkinter as ctk

from . import ui_theme as T
from .osal import (
    BROWSE_APP,
    DATA_FOLDER,
    HOTKEY_NOTE,
    HOTKEY_SUPPORTED,
    IS_MAC,
    IS_WINDOWS,
    OS_NAME,
    RUNS_QUIETLY,
    STARTUP_LABEL,
    SYSTEM_SOUNDS_LABEL,
    THIS_COMPUTER,
    TRAY_MENU,
    pick_title,
)
from .settings import DEFAULT, FADE, IGNORE, PAUSE, AppRule, Settings, normalize_name, parse_hhmm
from .settings_common import ABOUT_ACCESS, ABOUT_USAGE, ABOUT_WHAT, CLASSIC, MODERN, SettingsActions

SHORT = {DEFAULT: "Main setting", FADE: "Lower music", PAUSE: "Pause music", IGNORE: "Ignore"}
SHORT_TO_ACTION = {v: k for k, v in SHORT.items()}
PAGES = ["General", "App rules", "Games", "Playing now", "Schedule", "Options", "Activity", "About"]
ROW_BG = ("#f6f7f9", "#252c3b")


class SettingsWindow(SettingsActions):
    def __init__(self, root, store, get_snapshot, on_saved,
                 get_startup=lambda: False, set_startup=lambda on: None, icon_image=None,
                 start_page="General", play_test=None, request_quit=None):
        T.apply()
        self.store = store
        self.get_snapshot = get_snapshot
        self.on_saved = on_saved
        self.set_startup = set_startup
        self.play_test = play_test
        self.request_quit = request_quit
        self.s: Settings = store.copy()
        self._startup_on = get_startup()
        self._init_history()

        self.win = ctk.CTkToplevel(root)
        self.win.title("Spotify Ducker")
        self.win.geometry("920x660")
        self.win.minsize(840, 580)
        if icon_image is not None:
            # CustomTkinter sets its own icon shortly after opening; set ours after it.
            self.win.after(250, lambda: self.win.iconphoto(False, icon_image))
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Control-z>", lambda e: self.undo())
        self.win.grid_columnconfigure(1, weight=1)
        self.win.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self.content = ctk.CTkFrame(self.win, fg_color="transparent", corner_radius=0)
        self.content.grid(row=0, column=1, sticky="nsew", padx=24, pady=(18, 18))
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(1, weight=1)
        head = ctk.CTkFrame(self.content, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.title_lbl = ctk.CTkLabel(head, text="", font=T.font(24, "bold"), anchor="w")
        self.title_lbl.pack(side="left")
        self.undo_btn = T.ghost_button(head, "Undo", self.undo, width=80, state="disabled")

        self.pages = {}
        builders = {
            "General": self._general, "App rules": self._rules, "Games": self._games,
            "Playing now": self._live, "Schedule": self._schedule, "Options": self._options,
            "Activity": self._activity, "About": self._about,
        }
        for name in PAGES:
            page = ctk.CTkScrollableFrame(self.content, fg_color="transparent", corner_radius=0)
            page.grid_columnconfigure(0, weight=1)
            builders[name](page)
            self.pages[name] = page
        self.show(start_page if start_page in self.pages else "General")
        self._refresh_live()
        self._refresh_activity()
        self.win.after(100, self.win.lift)

    # ------------------------------------------------------------- frame
    def _build_sidebar(self):
        bar = ctk.CTkFrame(self.win, width=210, corner_radius=0, fg_color=T.SIDEBAR)
        bar.grid(row=0, column=0, sticky="nsw")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(0, weight=1)
        head = ctk.CTkFrame(bar, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=16, pady=(20, 18))
        try:
            from .icons import WATCHING, make_icon
            self._logo = ctk.CTkImage(make_icon(WATCHING, 64), size=(32, 32))
            ctk.CTkLabel(head, image=self._logo, text="").pack(side="left")
        except Exception:
            pass
        ctk.CTkLabel(head, text="Spotify Ducker", font=T.font(15, "bold")).pack(side="left", padx=10)

        self.nav = {}
        for i, name in enumerate(PAGES, start=1):
            b = ctk.CTkButton(bar, text=name, anchor="w", height=36, font=T.font(13),
                              fg_color="transparent", text_color=("#1f2533", "#e5e7eb"),
                              hover_color=("#dde1e8", "#1c2230"), command=lambda n=name: self.show(n))
            b.grid(row=i, column=0, sticky="ew", padx=10, pady=2)
            self.nav[name] = b
        bar.grid_rowconfigure(len(PAGES) + 1, weight=1)
        ctk.CTkButton(bar, text="Save", height=38, font=T.font(13, "bold"), command=self.save).grid(
            row=len(PAGES) + 2, column=0, sticky="ew", padx=16, pady=(0, 8))
        T.ghost_button(bar, "Cancel", self.close, height=34).grid(
            row=len(PAGES) + 3, column=0, sticky="ew", padx=16, pady=(0, 18))

    def show(self, name):
        for n, page in self.pages.items():
            page.grid_forget()
            self.nav[n].configure(fg_color="transparent", font=T.font(13))
        self.pages[name].grid(row=1, column=0, sticky="nsew")
        self.nav[name].configure(fg_color=("#d5f3ee", "#173a3a"), font=T.font(13, "bold"))
        self.title_lbl.configure(text=name)
        if name in ("App rules", "Games", "Options"):
            self.undo_btn.pack(side="right")
        else:
            self.undo_btn.pack_forget()
        self.current = name

    def show_tab(self, name):  # used by the tray's "Activity log..." item
        self.show("Activity" if name == "activity" else name)

    # ------------------------------------------------- hooks for actions
    def _refill_lists(self):
        self._fill_rules()
        self._fill_games()
        self._fill_players()

    def _set_undo_enabled(self, on):
        self.undo_btn.configure(state="normal" if on else "disabled")

    def _set_test_status(self, text):
        self.test_lbl.configure(text=text)

    def _set_update_status(self, text):
        self.update_lbl.configure(text=text)

    def _set_update_busy(self, busy):
        self.update_btn.configure(state="disabled" if busy else "normal")

    # ----------------------------------------------------------- widgets
    def _card(self, page, title=None, hint=None):
        card = ctk.CTkFrame(page, corner_radius=12, border_width=1, border_color=("#e3e6ec", "#283042"))
        card.grid(sticky="ew", pady=(0, 14))
        card.grid_columnconfigure(1, weight=1)
        r = 0
        if title:
            ctk.CTkLabel(card, text=title, font=T.font(15, "bold"), anchor="w").grid(
                row=r, column=0, columnspan=3, sticky="w", padx=18, pady=(14, 0))
            r += 1
        if hint:
            ctk.CTkLabel(card, text=hint, font=T.font(12), text_color=T.MUTED, anchor="w", justify="left",
                         wraplength=580).grid(row=r, column=0, columnspan=3, sticky="w", padx=18, pady=(2, 0))
            r += 1
        card._next_row = r
        return card

    @staticmethod
    def _row(card):
        r = card._next_row
        card._next_row += 1
        return r

    def _slider(self, card, label, value, lo, hi, step, fmt):
        r = self._row(card)
        var = ctk.DoubleVar(value=value)
        ctk.CTkLabel(card, text=label, font=T.font(13), anchor="w").grid(row=r, column=0, sticky="w", padx=18, pady=10)
        out = ctk.CTkLabel(card, text=fmt(value), font=T.font(13, "bold"), width=70, anchor="e")
        steps = int(round((hi - lo) / step))
        ctk.CTkSlider(card, from_=lo, to=hi, number_of_steps=steps, variable=var,
                      command=lambda v: out.configure(text=fmt(v))).grid(row=r, column=1, sticky="ew", padx=8)
        out.grid(row=r, column=2, sticky="e", padx=18)
        return var

    def _switch(self, card, label, value, hint=None):
        r = self._row(card)
        var = ctk.BooleanVar(value=value)
        box = ctk.CTkFrame(card, fg_color="transparent")
        box.grid(row=r, column=0, columnspan=2, sticky="w", padx=18, pady=8)
        ctk.CTkLabel(box, text=label, font=T.font(13), anchor="w").pack(anchor="w")
        if hint:
            ctk.CTkLabel(box, text=hint, font=T.font(12), text_color=T.MUTED, anchor="w",
                         wraplength=480, justify="left").pack(anchor="w")
        ctk.CTkSwitch(card, text="", variable=var, width=46).grid(row=r, column=2, sticky="e", padx=18)
        return var

    @staticmethod
    def _space(card):
        ctk.CTkFrame(card, height=6, width=1, fg_color="transparent").grid(row=card._next_row, column=0, padx=18)
        card._next_row += 1

    @staticmethod
    def _clear_rows(card, first):
        for w in card.grid_slaves():
            if int(w.grid_info()["row"]) >= first:
                w.destroy()
        card._next_row = first

    # ------------------------------------------------------------ General
    def _general(self, page):
        s = self.s
        c = self._card(page, "When another app plays sound",
                       "Apps with their own rule (App rules and Games) can do something different.")
        self.mode = ctk.StringVar(value="Lower the music" if s.mode == FADE else "Pause the music")
        ctk.CTkSegmentedButton(c, values=["Lower the music", "Pause the music"], variable=self.mode,
                               font=T.font(13), height=34).grid(row=self._row(c), column=0, columnspan=3,
                                                                  sticky="w", padx=18, pady=(10, 16))

        c = self._card(page, "Lowering")
        self.level = self._slider(c, "Lower music to", s.duck_level, 0, 100, 1, lambda v: f"{round(v)}%")
        self.fade_out = self._slider(c, "Fade down over", s.fade_out_ms / 1000, 0, 3, 0.1, lambda v: f"{v:.1f} s")
        self.fade_in = self._slider(c, "Fade back up over", s.fade_in_ms / 1000, 0, 5, 0.1, lambda v: f"{v:.1f} s")
        self._space(c)

        c = self._card(page, "Timing")
        self.restore = self._slider(c, "Bring music back after", s.restore_delay_s, 0, 15, 0.5,
                                    lambda v: f"{v:.1f} s")
        self.min_sound = self._slider(c, "Ignore sounds shorter than", s.min_sound_ms / 1000, 0, 3, 0.1,
                                      lambda v: f"{v:.1f} s")
        self.threshold = self._slider(c, "Count an app as playing above", s.threshold_pct, 0.2, 10, 0.2,
                                      lambda v: f"{v:.1f}%")
        self.ignore_sys = self._switch(c, SYSTEM_SOUNDS_LABEL, s.ignore_system_sounds,
                                       "Error beeps and notification sounds never affect the music.")
        self._space(c)

        c = self._card(page, "Try it",
                       "Start your music, then press the button. A soft 4-second chime plays, and your music "
                       "should dip and come back a few seconds after it ends. Uses your saved settings.")
        r = self._row(c)
        self.test_lbl = ctk.CTkLabel(c, text="", text_color=T.MUTED, font=T.font(12))
        ctk.CTkButton(c, text="Play test sound", width=150, command=self._test).grid(
            row=r, column=0, sticky="w", padx=18, pady=(10, 16))
        self.test_lbl.grid(row=r, column=1, sticky="w")

    # ---------------------------------------------------------- App rules
    def _rules(self, page):
        c = self._card(page, "Add an app",
                       "Choose what happens to the music when this app plays sound. Apps without a rule "
                       "use the main setting.")
        r = self._row(c)
        bar = ctk.CTkFrame(c, fg_color="transparent")
        bar.grid(row=r, column=0, columnspan=3, sticky="ew", padx=18, pady=(10, 16))
        self.new_app = ctk.CTkEntry(bar, placeholder_text="App name, for example ms-teams", width=260, height=34)
        self.new_app.pack(side="left")
        self.new_app.bind("<Return>", lambda e: self._add_typed_rule())
        ctk.CTkButton(bar, text="Add", width=70, height=34, command=self._add_typed_rule).pack(side="left", padx=8)
        T.ghost_button(bar, BROWSE_APP, self._browse_rule, height=34).pack(side="left")

        self.rules_card = self._card(page, "Your rules", "Slide to set how low the music goes for that app.")
        self._rules_first = self.rules_card._next_row
        self._fill_rules()

    def _fill_rules(self):
        card = self.rules_card
        self._clear_rows(card, self._rules_first)
        if not self.s.rules:
            ctk.CTkLabel(card, text="No rules yet. Tip: give Teams and Zoom 'Pause music', and browsers "
                         "'Lower music'.", text_color=T.MUTED, font=T.font(12)).grid(
                row=self._row(card), column=0, columnspan=3, sticky="w", padx=18, pady=(6, 16))
            return
        for rule in sorted(self.s.rules, key=lambda x: x.app.lower()):
            self._rule_row(card, rule)
        self._space(card)

    def _rule_row(self, card, rule: AppRule):
        r = self._row(card)
        row = ctk.CTkFrame(card, fg_color=ROW_BG, corner_radius=10)
        row.grid(row=r, column=0, columnspan=3, sticky="ew", padx=12, pady=4)
        row.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(row, text=rule.app, font=T.font(13, "bold"), width=140, anchor="w").grid(
            row=0, column=0, padx=(14, 6), pady=10, sticky="w")
        action = ctk.StringVar(value=SHORT[rule.action])
        level_lbl = ctk.CTkLabel(row, width=90, anchor="e", font=T.font(12))
        slider = ctk.CTkSlider(row, from_=0, to=100, number_of_steps=20)

        def level_text():
            if rule.action in (PAUSE, IGNORE):
                return "-"
            return f"{rule.level}%" if rule.level is not None else f"Main ({self.s.duck_level}%)"

        dragging = {"pushed": False}

        def on_level(v):
            if not dragging["pushed"]:   # remember the rules BEFORE the first change of this click or drag
                self._push()
                dragging["pushed"] = True
            rule.level = int(round(v))
            if rule.action == DEFAULT:
                rule.action = FADE
                action.set(SHORT[FADE])
            level_lbl.configure(text=level_text())

        def on_action(choice, remember=True):
            if remember:
                self._push()
            rule.action = SHORT_TO_ACTION[choice]
            slider.configure(state="normal" if rule.action in (FADE, DEFAULT) else "disabled")
            level_lbl.configure(text=level_text())

        ctk.CTkOptionMenu(row, values=list(SHORT.values()), variable=action, width=130, command=on_action).grid(
            row=0, column=1, padx=6)
        slider.set(rule.level if rule.level is not None else self.s.duck_level)
        slider.configure(command=on_level)
        slider.bind("<ButtonRelease-1>", lambda e: dragging.update(pushed=False), add="+")
        slider.grid(row=0, column=2, sticky="ew", padx=6)
        level_lbl.grid(row=0, column=3, padx=6)
        ctk.CTkButton(row, text="Remove", width=70, fg_color="transparent", hover_color=("#fde8e7", "#3a2226"),
                      text_color=T.DANGER, command=lambda: self._remove_rule(rule)).grid(row=0, column=4, padx=(4, 10))
        on_action(action.get(), remember=False)

    def _add_rule(self, name, path=""):
        name = normalize_name(name)
        if not name or self.s.rule_for(name) is not None:
            return
        self._push()
        self.s.rules.append(AppRule(app=name, action=DEFAULT, path=path))
        self._fill_rules()

    def _add_typed_rule(self):
        self._add_rule(self.new_app.get())
        self.new_app.delete(0, "end")

    def _remove_rule(self, rule):
        self._push()
        self.s.rules = [r for r in self.s.rules if r is not rule]
        self._fill_rules()

    def _browse_rule(self):
        path = self._ask_exe(pick_title("the app"))
        if path:
            self._add_rule(path, path)

    # -------------------------------------------------------------- Games
    def _games(self, page):
        s = self.s
        c = self._card(page, "When a game plays sound",
                       "Games make sound the whole time you play, so they get their own setting.")
        self.games_action = ctk.StringVar(value=SHORT[s.games_action])
        ctk.CTkSegmentedButton(c, values=[SHORT[a] for a in (FADE, PAUSE, IGNORE, DEFAULT)],
                               variable=self.games_action, height=34).grid(
            row=self._row(c), column=0, columnspan=3, sticky="w", padx=18, pady=(10, 4))
        self.games_level = self._slider(c, "Lower music to", s.games_level, 0, 100, 1, lambda v: f"{round(v)}%")
        self.games_auto = self._switch(c, "Find games automatically", s.games_auto_detect,
                                       "Anything installed in Steam, Epic, GOG, Xbox, EA, Ubisoft, Riot, "
                                       "Battle.net, itch or Amazon game folders.")
        self._space(c)

        self.games_card = self._card(page, "Games you added",
                                     "For games installed somewhere else. An app with its own rule uses that rule.")
        r = self._row(self.games_card)
        bar = ctk.CTkFrame(self.games_card, fg_color="transparent")
        bar.grid(row=r, column=0, columnspan=3, sticky="w", padx=18, pady=(10, 6))
        self.new_game = ctk.CTkEntry(bar, placeholder_text="Program name, for example eldenring", width=260, height=34)
        self.new_game.pack(side="left")
        self.new_game.bind("<Return>", lambda e: self._add_typed_game())
        ctk.CTkButton(bar, text="Add", width=70, height=34, command=self._add_typed_game).pack(side="left", padx=8)
        T.ghost_button(bar, BROWSE_APP, self._browse_game, height=34).pack(side="left")
        self._games_first = self.games_card._next_row
        self._fill_games()

    def _fill_games(self):
        self._clear_rows(self.games_card, self._games_first)
        self._chip_list(self.games_card, self.s.games, self._fill_games)

    def _chip_list(self, card, items, refill):
        if not items:
            ctk.CTkLabel(card, text="None yet.", text_color=T.MUTED, font=T.font(12)).grid(
                row=self._row(card), column=0, sticky="w", padx=18, pady=(4, 14))
            return

        def remove(n):
            self._push()
            items.remove(n)
            refill()

        for name in items:
            r = self._row(card)
            row = ctk.CTkFrame(card, fg_color=ROW_BG, corner_radius=10)
            row.grid(row=r, column=0, columnspan=3, sticky="ew", padx=12, pady=3)
            row.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(row, text=name, font=T.font(13), anchor="w").grid(row=0, column=0, sticky="w", padx=14, pady=8)
            ctk.CTkButton(row, text="Remove", width=70, fg_color="transparent", hover_color=("#fde8e7", "#3a2226"),
                          text_color=T.DANGER, command=lambda n=name: remove(n)).grid(row=0, column=1, padx=10)
        self._space(card)

    def _add_typed_game(self):
        self._add_unique(self.s.games, self.new_game.get())
        self.new_game.delete(0, "end")
        self._fill_games()

    def _browse_game(self):
        path = self._ask_exe(pick_title("the game"))
        if path and self._add_unique(self.s.games, path):
            self._fill_games()

    # -------------------------------------------------------- Playing now
    def _live(self, page):
        self.live_card = self._card(page, "Apps with sound open right now",
                                    "The bar and number are each app's live loudness (peak level, 0 to 100%). Use the buttons to give an app a rule, "
                                    "mark it as a game, or treat it as music.")
        self._live_rows = {}
        self._live_empty = None
        self._live_first = self.live_card._next_row

        c = self._card(page, "Troubleshooting",
                       "If a meter looks wrong, press this, then move your music player's own volume slider (for "
                       "example from 100% to 20%) during the 4 seconds. It copies the raw readings so you can paste them "
                       "into a bug report. Nothing is sent anywhere.")
        r = self._row(c)
        T.ghost_button(c, "Copy debug info", lambda: self._copy_debug(
            lambda t: self.debug_lbl.configure(text=t))).grid(row=r, column=0, sticky="w", padx=18, pady=(10, 16))
        self.debug_lbl = ctk.CTkLabel(c, text="", text_color=T.MUTED, font=T.font(12), wraplength=380,
                                      justify="left", anchor="w")
        self.debug_lbl.grid(row=r, column=1, columnspan=2, sticky="w")

    def _refresh_live(self):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        try:
            rows = {}
            for r in self.get_snapshot():
                k = r.name.lower()
                if k not in rows or r.peak > rows[k].peak:
                    rows[k] = r
            for key in list(self._live_rows):
                if key not in rows:
                    self._live_rows.pop(key)["frame"].destroy()
            order = sorted(rows)
            for i, key in enumerate(order):
                info = rows[key]
                w = self._live_rows.get(key)
                if w is None:
                    w = self._make_live_row(info.name)
                    self._live_rows[key] = w
                if w.get("row") != i:  # only re-place a row when the list changes
                    w["frame"].grid(row=self._live_first + i, column=0, columnspan=3, sticky="ew", padx=12, pady=3)
                    w["row"] = i
                level = max(0.0, min(1.0, info.peak))
                w["bar"].set(level)
                pct = f"{round(level * 100)}%"
                if w.get("pct_text") != pct:
                    w["pct"].configure(text=pct)
                    w["pct_text"] = pct
                if w.get("role_text") != info.role:
                    w["role"].configure(text=info.role)
                    w["role_text"] = info.role
            if not rows and self._live_empty is None:
                self._live_empty = ctk.CTkLabel(self.live_card, text="Nothing has sound open right now.",
                                                text_color=T.MUTED)
                self._live_empty.grid(row=self._live_first, column=0, sticky="w", padx=18, pady=10)
            elif rows and self._live_empty is not None:
                self._live_empty.destroy()
                self._live_empty = None
        except Exception:
            pass
        # Same rate as the app's own checks (30 times a second) while this page is showing.
        self.win.after(33 if getattr(self, "current", "") == "Playing now" else 500, self._refresh_live)

    def _make_live_row(self, name):
        f = ctk.CTkFrame(self.live_card, fg_color=ROW_BG, corner_radius=10)
        f.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(f, text=name, font=T.font(13, "bold"), width=130, anchor="w").grid(
            row=0, column=0, padx=(14, 6), pady=(8, 0), sticky="w")
        bar = ctk.CTkProgressBar(f, width=140, height=8)
        bar.grid(row=0, column=1, padx=6, pady=(8, 0))
        pct = ctk.CTkLabel(f, text="", font=T.font(12), text_color=T.MUTED, width=40, anchor="w")
        pct.grid(row=0, column=2, padx=(0, 6), pady=(8, 0), sticky="w")
        role = ctk.CTkLabel(f, text="", font=T.font(12), text_color=T.MUTED, anchor="w")
        role.grid(row=1, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 8))
        btns = ctk.CTkFrame(f, fg_color="transparent")
        btns.grid(row=0, column=3, rowspan=2, padx=10)

        def as_rule():
            self._add_rule(name)
            self.show("App rules")

        def as_game():
            if self._add_unique(self.s.games, name):
                self._fill_games()

        def as_music():
            if self._add_unique(self.s.music_players, name):
                self._fill_players()

        T.ghost_button(btns, "Rule", as_rule, width=58, height=28).pack(side="left", padx=2)
        T.ghost_button(btns, "Game", as_game, width=58, height=28).pack(side="left", padx=2)
        T.ghost_button(btns, "Music", as_music, width=58, height=28).pack(side="left", padx=2)
        return {"frame": f, "bar": bar, "pct": pct, "role": role}

    # ----------------------------------------------------------- Schedule
    def _schedule(self, page):
        s = self.s
        c = self._card(page, "Quiet hours", "The app stays off between these times every day (24-hour time).")
        self.quiet_on = self._switch(c, "Use quiet hours", s.quiet_hours_enabled)
        r = self._row(c)
        box = ctk.CTkFrame(c, fg_color="transparent")
        box.grid(row=r, column=0, columnspan=3, sticky="w", padx=18, pady=(0, 16))
        ctk.CTkLabel(box, text="From").pack(side="left")
        self.quiet_start = ctk.CTkEntry(box, width=80, justify="center")
        self.quiet_start.insert(0, s.quiet_start)
        self.quiet_start.pack(side="left", padx=8)
        ctk.CTkLabel(box, text="to").pack(side="left")
        self.quiet_end = ctk.CTkEntry(box, width=80, justify="center")
        self.quiet_end.insert(0, s.quiet_end)
        self.quiet_end.pack(side="left", padx=8)

        c = self._card(page, "Snooze", f"Turn the app off for a while. {TRAY_MENU.capitalize()}" + (" and hotkey can" if HOTKEY_SUPPORTED else " can") + " do this too.")
        r = self._row(c)
        box = ctk.CTkFrame(c, fg_color="transparent")
        box.grid(row=r, column=0, columnspan=3, sticky="w", padx=18, pady=(10, 4))
        for text, mins in (("15 min", 15), ("1 hour", 60), ("3 hours", 180)):
            T.ghost_button(box, text, lambda m=mins: self._snooze(m), width=90).pack(side="left", padx=(0, 8))
        ctk.CTkButton(box, text="Turn back on", command=lambda: self._snooze(0)).pack(side="left", padx=(8, 0))
        self.snooze_lbl = ctk.CTkLabel(c, text="", text_color=T.MUTED, font=T.font(12))
        self.snooze_lbl.grid(row=self._row(c), column=0, columnspan=3, sticky="w", padx=18, pady=(2, 14))
        self._update_snooze()

    def _snooze(self, minutes):
        self._touched.add("snooze_until")
        self.s.snooze_until = ((datetime.now() + timedelta(minutes=minutes)).isoformat(timespec="seconds")
                               if minutes else None)
        if not minutes:   # "Turn back on" also undoes switching it off from the tray or hotkey
            self.s.enabled = True
            self._touched.add("enabled")
        self._update_snooze()

    def _update_snooze(self):
        until = self.s.snoozed(datetime.now())
        self.snooze_lbl.configure(text=f"Snoozed until {until:%H:%M}. Press Save to apply." if until
                                  else "Not snoozed.")

    # ------------------------------------------------------------ Options
    def _options(self, page):
        s = self.s
        c = self._card(page, "On/off hotkey")
        self.hotkey_on = self._switch(c, "Turn the app on and off with a key combo", s.hotkey_enabled,
                                      None if HOTKEY_SUPPORTED else HOTKEY_NOTE)
        r = self._row(c)
        box = ctk.CTkFrame(c, fg_color="transparent")
        box.grid(row=r, column=0, columnspan=3, sticky="w", padx=18, pady=(0, 16))
        self.hotkey = ctk.CTkEntry(box, width=160)
        self.hotkey.insert(0, s.hotkey)
        self.hotkey.pack(side="left")
        ctk.CTkLabel(box, text="for example ctrl+alt+m or ctrl+shift+f9", text_color=T.MUTED,
                     font=T.font(12)).pack(side="left", padx=10)

        c = self._card(page, "Startup")
        self.startup = self._switch(c, STARTUP_LABEL, self._startup_on,
                                    f"{RUNS_QUIETLY.capitalize()} when you sign in.")
        self.strict = None
        if not IS_WINDOWS and not IS_MAC:   # macOS is always "strict": it reads no levels
            self.strict = self._switch(c, "Strict mode (Linux)", s.linux_strict_meter,
                                       "Don't read loudness at all: an app counts as playing whenever its sound "
                                       "stream is running. Less precise; a paused video may keep the music down.")
        self._space(c)

        self.players_card = self._card(page, "Music players", "These apps are the music that gets lowered or paused.")
        r = self._row(self.players_card)
        bar = ctk.CTkFrame(self.players_card, fg_color="transparent")
        bar.grid(row=r, column=0, columnspan=3, sticky="w", padx=18, pady=(10, 6))
        T.ghost_button(bar, BROWSE_APP, self._browse_player, height=32).pack(side="left")
        self._players_first = self.players_card._next_row
        self._fill_players()

        c = self._card(page, "Window style",
                       f"Modern follows {OS_NAME}'s light or dark mode. Classic is the old-school grey look. "
                       "Applies the next time a window opens.")
        self.ui_style = ctk.StringVar(value="Classic" if s.ui_style == CLASSIC else "Modern")
        ctk.CTkSegmentedButton(c, values=["Modern", "Classic"], variable=self.ui_style, height=32).grid(
            row=self._row(c), column=0, columnspan=3, sticky="w", padx=18, pady=(10, 16))

        c = self._card(page, "Back up or move your settings",
                       "Export saves your settings to a file you choose. Import loads one, for example on "
                       "another computer. Only the file you pick is read or written.")
        r = self._row(c)
        box = ctk.CTkFrame(c, fg_color="transparent")
        box.grid(row=r, column=0, columnspan=3, sticky="w", padx=18, pady=(10, 16))
        T.ghost_button(box, "Export...", self._export, width=110).pack(side="left")
        T.ghost_button(box, "Import...", self._import, width=110).pack(side="left", padx=8)

        from .version import __version__
        c = self._card(page, f"Updates (you have version {__version__})",
                       "The app never checks by itself. Pressing this button is the only time it goes online: "
                       "it asks GitHub whether a newer version exists, and downloads it only if you say yes. "
                       "Downloads are checked against their published SHA-256 fingerprint.")
        r = self._row(c)
        self.update_btn = ctk.CTkButton(c, text="Check for updates", width=160, command=self._check_updates)
        self.update_btn.grid(row=r, column=0, sticky="w", padx=18, pady=(10, 16))
        self.update_lbl = ctk.CTkLabel(c, text="", text_color=T.MUTED, font=T.font(12), wraplength=380,
                                       justify="left", anchor="w")
        self.update_lbl.grid(row=r, column=1, columnspan=2, sticky="w")

        c = self._card(page, "Privacy",
                       "Works offline (except the update button above), never records audio, needs no admin "
                       "rights. Settings and a small activity log are kept in " + DATA_FOLDER + ".")
        r = self._row(c)
        T.ghost_button(c, "Open settings folder", self._open_folder).grid(row=r, column=0, sticky="w", padx=18, pady=(10, 16))

        c = self._card(page, "Start over or remove",
                       "Reset brings back the first-run setup with default settings. Uninstall puts your "
                       "music back, then removes the app, its settings, its log and its startup entry.")
        r = self._row(c)
        box = ctk.CTkFrame(c, fg_color="transparent")
        box.grid(row=r, column=0, columnspan=3, sticky="w", padx=18, pady=(10, 16))
        T.ghost_button(box, "Reset to first-run...", self._reset_first_run, width=160).pack(side="left")
        ctk.CTkButton(box, text="Uninstall...", command=self._uninstall, width=120,
                      fg_color=("#c0392b", "#a93226"), hover_color=("#a93226", "#922b21"),
                      text_color="#ffffff").pack(side="left", padx=8)

    def _fill_players(self):
        self._clear_rows(self.players_card, self._players_first)
        self._chip_list(self.players_card, self.s.music_players, self._fill_players)

    def _browse_player(self):
        path = self._ask_exe("Pick the music app's .exe")
        if path and self._add_unique(self.s.music_players, path):
            self._fill_players()

    # -------------------------------------------------------------- About
    def _about(self, page):
        from .version import UPDATE_REPO, __version__
        c = self._card(page)
        head = ctk.CTkFrame(c, fg_color="transparent")
        head.grid(row=self._row(c), column=0, columnspan=3, sticky="w", padx=18, pady=(16, 6))
        try:
            from .icons import WATCHING, make_icon
            self._about_logo = ctk.CTkImage(make_icon(WATCHING, 128), size=(56, 56))
            ctk.CTkLabel(head, image=self._about_logo, text="").pack(side="left")
        except Exception:
            pass
        t = ctk.CTkFrame(head, fg_color="transparent")
        t.pack(side="left", padx=14)
        ctk.CTkLabel(t, text="Spotify Ducker", font=T.font(18, "bold"), anchor="w").pack(anchor="w")
        ctk.CTkLabel(t, text=f"Version {__version__}", text_color=T.MUTED, anchor="w").pack(anchor="w")
        for title, text in (("What it does", ABOUT_WHAT), ("What it can access", "It reads " + ABOUT_ACCESS.split(": ", 1)[1]),
                            ("How much it uses", ABOUT_USAGE.split(": ", 1)[1][0].upper() + ABOUT_USAGE.split(": ", 1)[1][1:])):
            ctk.CTkLabel(c, text=title, font=T.font(14, "bold"), anchor="w").grid(
                row=self._row(c), column=0, columnspan=3, sticky="w", padx=18, pady=(10, 0))
            ctk.CTkLabel(c, text=text, font=T.font(13), anchor="w", justify="left", wraplength=600).grid(
                row=self._row(c), column=0, columnspan=3, sticky="w", padx=18, pady=(2, 4))
        if UPDATE_REPO:
            ctk.CTkLabel(c, text=f"Source code: github.com/{UPDATE_REPO}", text_color=T.MUTED, anchor="w").grid(
                row=self._row(c), column=0, columnspan=3, sticky="w", padx=18, pady=(8, 16))

    # ----------------------------------------------------------- Activity
    def _activity(self, page):
        from . import log
        self._log = log
        c = self._card(page, "What the app did, and why",
                       f"Newest at the bottom. Kept only on {THIS_COMPUTER}, capped at about 256 KB.")
        self.activity = ctk.CTkTextbox(c, height=380, font=ctk.CTkFont(family="Consolas", size=12),
                                       wrap="word", fg_color=("#f6f7f9", "#151a24"))
        self.activity.grid(row=self._row(c), column=0, columnspan=3, sticky="ew", padx=14, pady=(10, 6))
        r = self._row(c)
        box = ctk.CTkFrame(c, fg_color="transparent")
        box.grid(row=r, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 14))
        T.ghost_button(box, "Clear", self._clear_activity, width=80).pack(side="left")
        T.ghost_button(box, "Open log file", self._open_log).pack(side="left", padx=8)
        self._last_log = None

    def _refresh_activity(self):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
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

    # --------------------------------------------------------------- save
    def save(self):
        s = self.s
        qs, qe = self.quiet_start.get().strip(), self.quiet_end.get().strip()
        for t in (qs, qe):
            if parse_hhmm(t) is None:
                self.show("Schedule")
                messagebox.showerror("Quiet hours", f"'{t}' isn't a time like 22:00.", parent=self.win)
                return
        from .winextras import parse_hotkey
        hk = self.hotkey.get().strip().lower()
        if HOTKEY_SUPPORTED and self.hotkey_on.get() and parse_hotkey(hk) is None:
            self.show("Options")
            messagebox.showerror("Hotkey", "Use a hotkey like ctrl+alt+m: at least one of ctrl, alt, shift "
                                 "or win, plus a letter, number or F1 to F24.", parent=self.win)
            return
        s.mode = FADE if self.mode.get() == "Lower the music" else PAUSE
        s.duck_level = int(round(self.level.get()))
        s.fade_out_ms = int(round(self.fade_out.get() * 1000))
        s.fade_in_ms = int(round(self.fade_in.get() * 1000))
        s.restore_delay_s = round(float(self.restore.get()), 1)
        s.min_sound_ms = int(round(self.min_sound.get() * 1000))
        s.threshold_pct = round(float(self.threshold.get()), 1)
        s.ignore_system_sounds = self.ignore_sys.get()
        s.games_action = SHORT_TO_ACTION[self.games_action.get()]
        s.games_level = int(round(self.games_level.get()))
        s.games_auto_detect = self.games_auto.get()
        s.quiet_hours_enabled = self.quiet_on.get()
        s.quiet_start, s.quiet_end = qs, qe
        s.hotkey_enabled = self.hotkey_on.get()
        s.hotkey = hk
        s.ui_style = CLASSIC if self.ui_style.get() == "Classic" else MODERN
        if self.strict is not None:
            s.linux_strict_meter = self.strict.get()
        self.store.save_changes(s, self.base, self._touched)
        self.set_startup(self.startup.get())
        self.on_saved()
        self.close()

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass
