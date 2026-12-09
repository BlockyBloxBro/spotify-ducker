"""Shared look for the windows: CustomTkinter, following Windows' light/dark setting,
with the logo's teal as the accent colour."""
from __future__ import annotations

import customtkinter as ctk

from .osal import UI_FONT

ACCENT = ("#0f9f8f", "#2dd4bf")
ACCENT_HOVER = ("#0b8576", "#14b8a6")
ACCENT_TEXT = ("#ffffff", "#0b1220")
CARD = ("#ffffff", "#1f2533")
PAGE = ("#f3f4f7", "#161b26")
SIDEBAR = ("#e9ebf0", "#11151e")
MUTED = ("#5b6270", "#9aa3b2")
DANGER = ("#c2413b", "#f87171")

_applied = False


def apply() -> None:
    global _applied
    if _applied:
        return
    _applied = True
    # The mouse wheel only scrolls pages; it never changes a slider (AJ found that confusing).
    ctk.CTkSlider._mouse_scroll_event = lambda self, event: None
    ctk.set_appearance_mode("system")
    ctk.set_default_color_theme("blue")
    t = ctk.ThemeManager.theme
    t["CTkButton"].update(fg_color=list(ACCENT), hover_color=list(ACCENT_HOVER), text_color=list(ACCENT_TEXT),
                          corner_radius=8)
    t["CTkSlider"].update(button_color=list(ACCENT), button_hover_color=list(ACCENT_HOVER),
                          progress_color=list(ACCENT))
    t["CTkSwitch"].update(progress_color=list(ACCENT))
    t["CTkCheckBox"].update(fg_color=list(ACCENT), hover_color=list(ACCENT_HOVER))
    t["CTkProgressBar"].update(progress_color=list(ACCENT))
    t["CTkSegmentedButton"].update(selected_color=list(ACCENT), selected_hover_color=list(ACCENT_HOVER),
                                   fg_color=["#e4e7ee", "#2a3242"], unselected_color=["#e4e7ee", "#2a3242"],
                                   unselected_hover_color=["#d5d9e2", "#343d50"],
                                   text_color=["#1f2533", "#e5e7eb"])
    t["CTkOptionMenu"].update(fg_color=["#e4e7ee", "#2a3242"], button_color=["#d5d9e2", "#343d50"],
                              button_hover_color=["#c6cbd6", "#3f4960"], text_color=["#1f2533", "#e5e7eb"])
    t["CTkFrame"].update(fg_color=list(CARD), top_fg_color=list(CARD))
    t["CTkScrollableFrame"] = t.get("CTkScrollableFrame", {})
    t["CTk"].update(fg_color=list(PAGE))
    t["CTkToplevel"].update(fg_color=list(PAGE))


def font(size=13, weight="normal"):
    return ctk.CTkFont(family=UI_FONT, size=size, weight=weight)


def ghost_button(master, text, command, **kw):
    """A quiet secondary button."""
    return ctk.CTkButton(master, text=text, command=command, fg_color=("#e4e7ee", "#2a3242"),
                         hover_color=("#d5d9e2", "#343d50"), text_color=("#1f2533", "#e5e7eb"), **kw)
