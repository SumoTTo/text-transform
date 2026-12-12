"""Windows-aware colour scheme: follows the AppsUseLightTheme system setting."""

from __future__ import annotations

import ctypes
from tkinter import ttk

PALETTES = {
    False: {
        "bg": "#f3f3f3",
        "surface": "#ffffff",
        "fg": "#1a1a1a",
        "muted": "#5f6670",
        "border": "#c9ccd1",
        "button": "#e8e9ec",
        "button_active": "#dcdde1",
        "selection": "#cfe3ff",
        "selection_fg": "#000000",
        "trough": "#e4e6e9",
        "tag_err": "#ffe3e3",
        "tag_fix": "#e3f5e7",
        "ok": "#1a7f37",
        "error": "#b42318",
    },
    True: {
        "bg": "#202124",
        "surface": "#2a2c30",
        "fg": "#e6e6e6",
        "muted": "#9aa0a6",
        "border": "#3c4043",
        "button": "#33363b",
        "button_active": "#41454b",
        "selection": "#2f4a6d",
        "selection_fg": "#ffffff",
        "trough": "#26282c",
        "tag_err": "#4a2b2b",
        "tag_fix": "#27402e",
        "ok": "#7bc98f",
        "error": "#f28b82",
    },
}

_state = {"dark": False}


def is_dark() -> bool:
    """True when Windows uses the dark app theme."""
    try:
        import winreg

        path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except Exception:
        return False


def set_dark(dark: bool) -> None:
    _state["dark"] = bool(dark)


def is_dark_now() -> bool:
    return _state["dark"]


def colors() -> dict:
    return PALETTES[_state["dark"]]


def muted() -> str:
    return colors()["muted"]


def error() -> str:
    return colors()["error"]


def ok() -> str:
    return colors()["ok"]


def apply_ttk(root) -> None:
    """One button shape for both modes: clam with the current palette."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    p = colors()
    style.configure(
        ".",
        background=p["bg"],
        foreground=p["fg"],
        fieldbackground=p["surface"],
        bordercolor=p["border"],
        darkcolor=p["bg"],
        lightcolor=p["bg"],
        troughcolor=p["trough"],
        selectbackground=p["selection"],
        selectforeground=p["selection_fg"],
        insertcolor=p["fg"],
        focuscolor=p["selection"],
    )
    style.configure("TFrame", background=p["bg"])
    style.configure("TLabel", background=p["bg"], foreground=p["fg"])
    style.configure("TLabelframe", background=p["bg"], bordercolor=p["border"])
    style.configure("TLabelframe.Label", background=p["bg"], foreground=p["muted"])
    style.configure("TPanedwindow", background=p["bg"])
    style.configure("Sash", background=p["border"])

    style.configure(
        "TButton",
        background=p["button"],
        foreground=p["fg"],
        bordercolor=p["border"],
        lightcolor=p["button"],
        darkcolor=p["button"],
        padding=(10, 4),
    )
    style.map(
        "TButton",
        background=[("disabled", p["bg"]), ("active", p["button_active"])],
        foreground=[("disabled", p["muted"])],
    )

    style.configure(
        "TEntry",
        fieldbackground=p["surface"],
        foreground=p["fg"],
        bordercolor=p["border"],
        insertcolor=p["fg"],
    )
    style.map("TEntry", fieldbackground=[("readonly", p["surface"])])

    style.configure("TCheckbutton", background=p["bg"], foreground=p["fg"])
    style.map(
        "TCheckbutton",
        background=[("active", p["bg"])],
        indicatorcolor=[("selected", p["selection"]), ("!selected", p["surface"])],
    )

    style.configure(
        "TCombobox",
        fieldbackground=p["surface"],
        background=p["button"],
        foreground=p["fg"],
        arrowcolor=p["fg"],
        bordercolor=p["border"],
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", p["surface"])],
        selectbackground=[("readonly", p["surface"])],
        selectforeground=[("readonly", p["fg"])],
    )

    style.configure("TNotebook", background=p["bg"], bordercolor=p["border"], tabmargins=(2, 4, 2, 0))
    style.configure("TNotebook.Tab", background=p["button"], foreground=p["muted"], padding=(12, 4))
    style.map(
        "TNotebook.Tab",
        background=[("selected", p["bg"])],
        foreground=[("selected", p["fg"])],
    )

    style.configure(
        "TScrollbar",
        background=p["button"],
        troughcolor=p["trough"],
        bordercolor=p["border"],
        arrowcolor=p["fg"],
    )
    style.map("TScrollbar", background=[("active", p["button_active"])])


def apply_option_defaults(root) -> None:
    """Defaults for classic tk widgets created later (dialogs)."""
    p = colors()
    options = {
        "*Text.background": p["surface"],
        "*Text.foreground": p["fg"],
        "*Text.insertBackground": p["fg"],
        "*Text.selectBackground": p["selection"],
        "*Text.selectForeground": p["selection_fg"],
        "*Text.highlightBackground": p["border"],
        "*Text.highlightColor": p["selection"],
        "*Listbox.background": p["surface"],
        "*Listbox.foreground": p["fg"],
        "*Listbox.selectBackground": p["selection"],
        "*Listbox.selectForeground": p["selection_fg"],
        "*Entry.background": p["surface"],
        "*Entry.foreground": p["fg"],
        "*Entry.insertBackground": p["fg"],
        "*Entry.selectBackground": p["selection"],
        "*Entry.selectForeground": p["selection_fg"],
        "*TCombobox*Listbox.background": p["surface"],
        "*TCombobox*Listbox.foreground": p["fg"],
        "*TCombobox*Listbox.selectBackground": p["selection"],
        "*TCombobox*Listbox.selectForeground": p["selection_fg"],
    }
    for key, value in options.items():
        try:
            root.option_add(key, value)
        except Exception:
            pass


def paint_tree(widget) -> None:
    """Recolour classic tk widgets (Text, Entry, Listbox) in every window."""
    p = colors()
    try:
        children = widget.winfo_children()
    except Exception:
        return

    for child in children:
        kind = child.winfo_class()
        try:
            if kind == "Text":
                child.configure(
                    background=p["surface"],
                    foreground=p["fg"],
                    insertbackground=p["fg"],
                    selectbackground=p["selection"],
                    selectforeground=p["selection_fg"],
                    highlightbackground=p["border"],
                )
            elif kind == "Listbox":
                child.configure(
                    background=p["surface"],
                    foreground=p["fg"],
                    selectbackground=p["selection"],
                    selectforeground=p["selection_fg"],
                )
            elif kind == "Entry":
                child.configure(
                    background=p["surface"],
                    foreground=p["fg"],
                    readonlybackground=p["bg"],
                    insertbackground=p["fg"],
                    selectbackground=p["selection"],
                    selectforeground=p["selection_fg"],
                )
            elif kind in ("Toplevel", "Tk"):
                child.configure(background=p["bg"])
        except Exception:
            pass
        paint_tree(child)


def apply_titlebar(window) -> None:
    """Dark caption for the window frame (Windows 10 2004+)."""
    try:
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            return
        value = ctypes.c_int(1 if _state["dark"] else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass
