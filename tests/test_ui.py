"""Window behaviour: button states, hotkeys, plain copy, settings tabs, theme."""

from __future__ import annotations

import types
import tkinter as tk
from tkinter import ttk

from support import check
from text_transform import clipboard, config, theme
from text_transform.ui import App, _ResizeGrip


def run() -> None:
    root = tk.Tk()
    root.geometry("1000x700+120+90")
    root.update_idletasks()
    app = App(root, config.load())
    root.update_idletasks()
    root.update()

    saved_clip = clipboard.get_plain_text()

    def visible() -> list[str]:
        buttons = (app.btn_paste, app.btn_fix, app.btn_translate, app.btn_copy)
        return [b.cget("text") for b in buttons if b.winfo_manager()]

    try:
        check("empty field shows Вставить", visible() == ["Вставить"], visible())

        app.input_text.insert("1.0", "Текст с ашипкой")
        root.update()
        check("text shows two actions", visible() == ["Исправить", "Перевести"], visible())

        kinds: list[str] = []
        app.history.add = lambda src, res, model, kind="fix": kinds.append(kind)

        app._kind = "fix"
        app.output_text.insert("1.0", "Текст с ошибкой")
        app._accum = ["Текст с ошибкой"]
        app._mode = "ui"
        app._finish_ok("Текст с ашипкой", "GigaChat-3-Pro")
        check("result shows Копировать", visible() == ["Копировать"], visible())
        check("correction highlighted", bool(app.output_text.tag_ranges("fix")))

        app.copy_result(plain_only=True)
        check("plain copy has no html", clipboard.get_html() is None)
        check("plain copy keeps text", "ошибкой" in clipboard.get_plain_text())
        check("after copy actions return", visible() == ["Исправить", "Перевести"], visible())

        app.input_text.insert("end", " ещё")
        root.update()
        app.clear_all()
        root.update()
        check("cleared field shows Вставить", visible() == ["Вставить"], visible())

        # layout independent hotkeys
        calls: list[str] = []
        app.start = lambda kind="fix": calls.append(kind)
        app.copy_result = lambda plain_only=False: calls.append("copy")
        app._on_key(types.SimpleNamespace(state=0x0004, keycode=13, widget=app.input_text))
        check("Ctrl+Enter starts fix", calls == ["fix"], calls)
        calls.clear()
        app._on_key(types.SimpleNamespace(state=0x0005, keycode=67, widget=app.input_text))
        check("Ctrl+Shift+C copies", calls == ["copy"], calls)

        # dialogs
        app.open_settings()
        root.update_idletasks()
        windows = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        check("settings window opens", bool(windows))
        if windows:
            notebooks = []

            def walk(widget) -> None:
                for child in widget.winfo_children():
                    if isinstance(child, ttk.Notebook):
                        notebooks.append(child)
                    walk(child)

            walk(windows[0])
            check("settings has notebook", bool(notebooks))
            if notebooks:
                tabs = [notebooks[0].tab(i, "text") for i in range(notebooks[0].index("end"))]
                check(
                    "four tabs",
                    tabs == ["Коррекция", "Перевод RU → EN", "Горячие клавиши", "Помощь"],
                    tabs,
                )
            grips = []

            def find_grips(widget) -> None:
                for child in widget.winfo_children():
                    if isinstance(child, _ResizeGrip):
                        grips.append(child)
                    find_grips(child)

            find_grips(windows[0])
            check("resize grips present", len(grips) >= 3, len(grips))
            if grips:
                grip = grips[0]
                target = grip._text
                before = int(target.cget("height"))
                grip._on_press(types.SimpleNamespace(y_root=0))
                grip._on_drag(types.SimpleNamespace(y_root=150))
                after = int(target.cget("height"))
                check("drag changes text height", after > before, (before, after))

            windows[0].grab_release()
            windows[0].destroy()

        # theme can switch back and forth without errors
        original = theme.is_dark()
        for dark in (True, False):
            theme.is_dark = (lambda d: (lambda: d))(dark)
            app._apply_theme()
            check(f"theme applied: dark={dark}", theme.is_dark_now() is dark)
        theme.is_dark = (lambda d: (lambda: d))(original)
        app._apply_theme()
    finally:
        clipboard.set_text(saved_clip)
        root.destroy()
