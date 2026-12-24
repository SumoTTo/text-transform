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
        buttons = (app.btn_paste, app.btn_fix, app.btn_translate, app.btn_copy, app.btn_copy_close)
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
        check("result shows Копировать", visible() == ["Копировать", "Копировать и закрыть"], visible())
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

        # layout independent hotkeys.
        # On Windows/Tk some setups set bit 0x8 on every key event (seen with
        # the Russian layout), so the state below includes 0x8 on purpose;
        # Alt is 0x20000.
        calls: list[str] = []
        app.start = lambda kind="fix": calls.append(kind)
        app.copy_result = lambda plain_only=False: calls.append("copy")
        app._on_key(types.SimpleNamespace(state=0x000C, keycode=13, widget=app.input_text))
        check("Ctrl+Enter starts fix", calls == ["fix"], calls)
        calls.clear()
        app._on_key(types.SimpleNamespace(state=0x000D, keycode=67, widget=app.input_text))
        check("Ctrl+Shift+C copies", calls == ["copy"], calls)
        calls.clear()
        app._on_key(types.SimpleNamespace(state=0x2000C, keycode=67, widget=app.input_text))
        check("Ctrl+Alt+C copies plain text", calls == ["copy"], calls)
        calls.clear()
        result = app._on_key(types.SimpleNamespace(state=0x0008, keycode=81, widget=app.input_text))
        check("plain key with 0x8 bit is ignored", result is None and calls == [], (result, calls))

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

            fields = []

            def find_fields(widget) -> None:
                for child in widget.winfo_children():
                    if child.winfo_class() in ("Text", "TEntry", "TCombobox"):
                        fields.append(child)
                    find_fields(child)

            find_fields(windows[0])
            unbound = [str(f) for f in fields if not f.bind("<KeyPress>")]
            check("all settings fields have hotkey handler", not unbound, unbound)

            windows[0].grab_release()
            windows[0].destroy()

        # ttk widgets selection works through the same handler
        entry = ttk.Entry(root)
        entry.insert(0, "Привет мир")
        entry.selection_range(0, 6)
        app._copy_selection(entry)
        check("ttk entry selection copies", clipboard.get_plain_text() == "Привет", clipboard.get_plain_text())
        app._select_all(entry)
        check("ttk entry select all", app._selected_text(entry) == "Привет мир", app._selected_text(entry))

        # paste replaces the selection
        app.input_text.delete("1.0", "end")
        app.input_text.edit_reset()
        app.input_text.insert("1.0", "hello world")
        app.input_text.tag_add("sel", "1.0", "1.5")
        clipboard.set_text("X")
        app._paste_into(app.input_text)
        root.update()
        check("paste replaces selection", app.input_text.get("1.0", "end-1c") == "X world",
              app.input_text.get("1.0", "end-1c"))

        # undo removes only the paste, then the typed text
        app.input_text.delete("1.0", "end")
        app.input_text.edit_reset()
        for ch in "abc":
            app.input_text.insert("insert", ch)
        clipboard.set_text("ZZZ")
        app._paste_into(app.input_text)
        root.update()
        check("typed + pasted", app.input_text.get("1.0", "end-1c") == "abcZZZ",
              app.input_text.get("1.0", "end-1c"))
        app._edit(app.input_text, "edit_undo")
        check("undo removes paste only", app.input_text.get("1.0", "end-1c") == "abc",
              app.input_text.get("1.0", "end-1c"))
        app._edit(app.input_text, "edit_undo")
        check("second undo removes typing", app.input_text.get("1.0", "end-1c") == "",
              app.input_text.get("1.0", "end-1c"))

        # copy and close puts the result on the clipboard and hides the window
        app.output_text.delete("1.0", "end")
        app.output_text.insert("1.0", "Готовый текст")
        clipboard.set_text("")
        app.copy_and_close()
        root.update()
        check("copy and close copies text", clipboard.get_plain_text() == "Готовый текст",
              clipboard.get_plain_text())
        check("copy and close hides window", root.state() == "withdrawn", root.state())
        app.show()
        root.update()
        check("reopened window is visible", root.state() == "normal", root.state())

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
