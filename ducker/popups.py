"""Small windows: Quick levels (opened from the tray) and the first-run setup."""
from __future__ import annotations

import os
from tkinter import filedialog

import customtkinter as ctk

from . import ui_theme as T
from .settings import FADE, IGNORE, PAUSE, AppRule, normalize_name

MAIN = "All other apps (main level)"
GAMES = "Games"


class QuickLevels:
    """Pick an app and slide how low the music goes while it plays. Saves as you slide."""

    def __init__(self, root, store, get_snapshot, icon_image=None):
        T.apply()
        self.store = store
        self.win = ctk.CTkToplevel(root)
        self.win.title("Quick levels")
        self.win.resizable(False, False)
        self.win.attributes("-topmost", True)
        w, h = 380, 250
        x = self.win.winfo_screenwidth() - w - 24
        y = self.win.winfo_screenheight() - h - 90  # just above the taskbar, near the tray
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        if icon_image is not None:
            self.win.after(250, lambda: self.win.iconphoto(False, icon_image))
        self.win.bind("<Escape>", lambda e: self.close())
        self._save_job = None

        s = store.current
        targets = [MAIN, GAMES]
        targets += [r.app for r in sorted(s.rules, key=lambda r: r.app.lower())]
        for row in sorted(get_snapshot(), key=lambda r: -r.peak):
            if (not s.is_music_player(row.name) and not row.role.startswith("Ignored")
                    and row.name.lower() not in [t.lower() for t in targets]):
                targets.append(row.name)

        card = ctk.CTkFrame(self.win, corner_radius=12)
        card.pack(fill="both", expand=True, padx=12, pady=12)
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(card, text="Quick levels", font=T.font(16, "bold"), anchor="w").grid(
            row=0, column=0, sticky="w", padx=16, pady=(12, 0))
        ctk.CTkLabel(card, text="How low the music goes while this plays:", font=T.font(12),
                     text_color=T.MUTED, anchor="w").grid(row=1, column=0, sticky="w", padx=16)
        self.target = ctk.StringVar(value=targets[0])
        ctk.CTkOptionMenu(card, values=targets, variable=self.target, command=lambda _: self._load(),
                          dynamic_resizing=False, width=320).grid(row=2, column=0, sticky="ew", padx=16, pady=(10, 6))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.grid(row=3, column=0, sticky="ew", padx=16)
        row.grid_columnconfigure(0, weight=1)
        self.slider = ctk.CTkSlider(row, from_=0, to=100, number_of_steps=20, command=self._changed)
        self.slider.grid(row=0, column=0, sticky="ew")
        self.value = ctk.CTkLabel(row, text="", width=60, font=T.font(15, "bold"), anchor="e")
        self.value.grid(row=0, column=1)
        self.note = ctk.CTkLabel(card, text="", font=T.font(11), text_color=T.MUTED, anchor="w",
                                 wraplength=330, justify="left")
        self.note.grid(row=4, column=0, sticky="w", padx=16, pady=(4, 0))
        ctk.CTkButton(card, text="Done", width=90, command=self.close).grid(row=5, column=0, sticky="e",
                                                                             padx=16, pady=(6, 12))
        self._load()
        self.win.after(150, self.win.focus_force)

    def _current_level(self):
        s, t = self.store.current, self.target.get()
        if t == MAIN:
            return s.duck_level, "Saved as you slide."
        if t == GAMES:
            note = "Saved as you slide."
            if s.games_action != FADE:
                note = "Games are set to pause or ignore; sliding switches them to lowering."
            return s.games_level, note
        rule = s.rule_for(t)
        if rule is None:
            return s.duck_level, "This app uses the main level now. Sliding gives it its own level."
        if rule.action in (PAUSE, IGNORE):
            return (rule.level if rule.level is not None else s.duck_level,
                    f"This app is set to {rule.action} the music; sliding switches it to lowering.")
        return (rule.level if rule.level is not None else s.duck_level), "Saved as you slide."

    def _load(self):
        level, note = self._current_level()
        self.slider.set(level)
        self.value.configure(text=f"{level}%")
        self.note.configure(text=note)

    def _changed(self, v):
        self.value.configure(text=f"{int(round(v))}%")
        if self._save_job:
            self.win.after_cancel(self._save_job)
        self._save_job = self.win.after(300, self._save)

    def _save(self):
        self._save_job = None
        level, t = int(round(self.slider.get())), self.target.get()

        def apply(s):
            if t == MAIN:
                s.duck_level = level
            elif t == GAMES:
                s.games_level, s.games_action = level, FADE
            else:
                rule = s.rule_for(t)
                if rule is None:
                    s.rules.append(AppRule(app=t, action=FADE, level=level))
                else:
                    rule.level, rule.action = level, FADE

        self.store.update(apply)
        self.note.configure(text="Saved.")

    def close(self):
        if self._save_job:
            self.win.after_cancel(self._save_job)
            self._save()
        try:
            self.win.destroy()
        except Exception:
            pass


KNOWN_PLAYERS = [("Spotify", "Spotify"), ("Apple Music", "AppleMusic"), ("iTunes", "iTunes"),
                 ("YouTube Music (desktop app)", "YouTube Music")]


class FirstRunSetup:
    """Three quick steps: lower or pause, which music app, start with Windows."""

    def __init__(self, root, store, set_startup, on_done, icon_image=None):
        T.apply()
        self.store, self.set_startup, self.on_done = store, set_startup, on_done
        self.s = store.copy()
        self.win = ctk.CTkToplevel(root)
        self.win.title("Welcome to Spotify Ducker")
        self.win.geometry("560x470")
        self.win.resizable(False, False)
        if icon_image is not None:
            self.win.after(250, lambda: self.win.iconphoto(False, icon_image))
        self.win.protocol("WM_DELETE_WINDOW", self.finish)

        top = ctk.CTkFrame(self.win, fg_color="transparent")
        top.pack(fill="x", padx=24, pady=(20, 0))
        try:
            from .icons import WATCHING, make_icon
            self._logo = ctk.CTkImage(make_icon(WATCHING, 96), size=(44, 44))
            ctk.CTkLabel(top, image=self._logo, text="").pack(side="left")
        except Exception:
            pass
        txt = ctk.CTkFrame(top, fg_color="transparent")
        txt.pack(side="left", padx=12)
        ctk.CTkLabel(txt, text="Welcome!", font=T.font(20, "bold"), anchor="w").pack(anchor="w")
        self.step_lbl = ctk.CTkLabel(txt, text="", text_color=T.MUTED, anchor="w")
        self.step_lbl.pack(anchor="w")

        self.body = ctk.CTkFrame(self.win, corner_radius=12)
        self.body.pack(fill="both", expand=True, padx=24, pady=16)
        nav = ctk.CTkFrame(self.win, fg_color="transparent")
        nav.pack(fill="x", padx=24, pady=(0, 20))
        self.back_btn = T.ghost_button(nav, "Back", lambda: self.go(self.step - 1), width=90)
        self.back_btn.pack(side="left")
        self.next_btn = ctk.CTkButton(nav, text="Next", width=120, command=lambda: self.go(self.step + 1))
        self.next_btn.pack(side="right")

        self.mode = ctk.StringVar(value="Lower the music" if self.s.mode == FADE else "Pause the music")
        self.level = ctk.IntVar(value=self.s.duck_level)
        self.players = {proc: ctk.BooleanVar(value=self.s.is_music_player(proc)) for _, proc in KNOWN_PLAYERS}
        self.extra_players = [p for p in self.s.music_players
                              if p.lower() not in [k.lower() for _, k in KNOWN_PLAYERS]]
        self.startup = ctk.BooleanVar(value=True)
        self.step = 0
        self.go(0)

    def _clear(self):
        for w in self.body.winfo_children():
            w.destroy()

    def _title(self, text, hint):
        ctk.CTkLabel(self.body, text=text, font=T.font(16, "bold"), anchor="w").pack(anchor="w", padx=20, pady=(18, 0))
        ctk.CTkLabel(self.body, text=hint, font=T.font(12), text_color=T.MUTED, anchor="w", justify="left",
                     wraplength=460).pack(anchor="w", padx=20, pady=(2, 12))

    def go(self, step):
        if step > 2:
            self.finish()
            return
        self.step = max(0, step)
        self._clear()
        self.step_lbl.configure(text=f"Step {self.step + 1} of 3. You can change all of this later.")
        self.back_btn.configure(state="normal" if self.step else "disabled")
        self.next_btn.configure(text="Finish" if self.step == 2 else "Next")
        [self._step_mode, self._step_player, self._step_startup][self.step]()

    def _step_mode(self):
        self._title("When another app plays sound...",
                    "For example a video in your browser, a call, or a game.")
        ctk.CTkSegmentedButton(self.body, values=["Lower the music", "Pause the music"], variable=self.mode,
                               height=36, command=lambda _: self.go(0)).pack(anchor="w", padx=20)
        if self.mode.get() == "Lower the music":
            row = ctk.CTkFrame(self.body, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=(22, 0))
            ctk.CTkLabel(row, text="Lower it to").pack(side="left")
            val = ctk.CTkLabel(row, text=f"{self.level.get()}%", width=50, font=T.font(13, "bold"))
            ctk.CTkSlider(row, from_=0, to=100, number_of_steps=20, variable=self.level,
                          command=lambda v: val.configure(text=f"{int(v)}%")).pack(side="left", fill="x",
                                                                                     expand=True, padx=10)
            val.pack(side="left")
        else:
            ctk.CTkLabel(self.body, text="The music pauses, then plays again a few seconds after the other "
                         "sound stops. If you pause it yourself, it stays paused.", text_color=T.MUTED,
                         wraplength=460, justify="left").pack(anchor="w", padx=20, pady=(22, 0))

    def _step_player(self):
        self._title("Which music app do you use?",
                    "The app lowers or pauses only these. Pick all that apply.")
        for label, proc in KNOWN_PLAYERS:
            ctk.CTkCheckBox(self.body, text=label, variable=self.players[proc]).pack(anchor="w", padx=20, pady=5)
        for extra in self.extra_players:
            ctk.CTkLabel(self.body, text=f"+ {extra}", anchor="w").pack(anchor="w", padx=24, pady=2)
        T.ghost_button(self.body, "Another app... (browse for .exe)", self._browse).pack(anchor="w", padx=20, pady=(10, 0))

    def _browse(self):
        path = filedialog.askopenfilename(parent=self.win, title="Pick the music app's .exe",
                                          initialdir=os.environ.get("ProgramFiles", os.path.expanduser("~")),
                                          filetypes=[("Programs", "*.exe")])
        name = normalize_name(path) if path else ""
        if name and name.lower() not in [p.lower() for p in self.extra_players]:
            self.extra_players.append(name)
            self.go(1)

    def _step_startup(self):
        self._title("Almost done",
                    "Spotify Ducker lives by the clock. Right-click the icon for Quick levels, Snooze and "
                    f"Settings. Press {self.s.hotkey} any time to turn it on or off.")
        ctk.CTkSwitch(self.body, text="Start with Windows (recommended)", variable=self.startup).pack(
            anchor="w", padx=20, pady=6)
        ctk.CTkLabel(self.body, text="Tip: open Settings and press 'Play test sound' to see it work.",
                     text_color=T.MUTED).pack(anchor="w", padx=20, pady=(16, 0))

    def finish(self):
        s = self.s
        s.mode = FADE if self.mode.get() == "Lower the music" else PAUSE
        s.duck_level = int(self.level.get())
        chosen = [proc for _, proc in KNOWN_PLAYERS if self.players[proc].get()] + self.extra_players
        s.music_players = chosen or ["Spotify"]
        s.setup_done = True
        self.store.replace(s)
        self.set_startup(bool(self.startup.get()))
        try:
            self.win.destroy()
        except Exception:
            pass
        self.on_done()
