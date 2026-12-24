"""Tkinter user interface: main window, settings and history."""

from __future__ import annotations

import difflib
import os
import queue
import re
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import config, markdown_tools, spellcheck, theme
from .clipboard import get_html, get_plain_text, set_html_and_text, set_text
from .gigachat import Client, GigaChatError
from .history import History



TEXT_OPTS = dict(
    wrap="word",
    undo=True,
    font=("Segoe UI", 11),
    relief="flat",
    padx=10,
    pady=8,
    spacing1=2,
    spacing3=2,
)

_TOKEN_RE = re.compile(r"\S+\s*")

SHORTCUTS_TEXT = (
    "Ctrl+Enter — исправить текст\n"
    "Ctrl+Shift+C — копировать результат с форматированием\n"
    "Ctrl+Alt+C — копировать только текстом, без форматирования\n"
    "Ctrl+A — выделить всё\n"
    "Ctrl+C / Ctrl+X / Ctrl+V — копировать / вырезать / вставить\n"
    "Ctrl+Z / Ctrl+Y — отменить / повторить"
)

HELP_TEXT = (
    "Где хранятся данные\n\n"
    f"{config.CONFIG_DIR}\n\n"
    "config.json — ключ авторизации (зашифрован средствами Windows), модель, "
    "промпты и настройки окна.\n"
    "history.json — история: дата, тип (правка или перевод), исходный текст, "
    "результат, модель. Обычный JSON: открывается любым текстовым редактором, "
    "файл можно просто переслать.\n"
    "texttransform.log — журнал ошибок.\n"
    "ca-bundle.pem — корневые сертификаты для TLS.\n"
    "icon.png — иконка в трее.\n\n"
    "Установка на другой машине\n\n"
    "1. Установить Python 3.10 или новее, при установке отметить "
    "«Add Python to PATH».\n"
    "2. Скопировать папку приложения целиком.\n"
    "3. В папке выполнить: python -m pip install -r requirements.txt\n"
    "4. Запустить run.bat.\n"
    "5. Открыть настройки из меню трея и ввести Authorization Key заново: "
    "переносить config.json бессмысленно, ключ зашифрован и привязан "
    "к учётной записи Windows.\n"
    "6. Включить «Запускать с Windows» в меню трея.\n\n"
    "Историю можно перенести отдельно — достаточно скопировать history.json."
)


_LIST_MARKER_RE = re.compile(r"^(\s*)(\d+[.)]|[-\u2013\u2014\u2022*])\s*$")


def _repair_plain_lists(text: str) -> str:
    """Rebuild lists whose marker sits on its own line, as Jira copies them."""
    if not text:
        return text
    lines = text.split("\n")
    out: list[str] = []
    index = 0
    while index < len(lines):
        match = _LIST_MARKER_RE.match(lines[index])
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if match and following.strip() and not _LIST_MARKER_RE.match(following):
            indent = "    " * (len(match.group(1)) // 2)
            out.append(f"{indent}{match.group(2)} {following.strip()}")
            index += 2
            continue
        out.append(lines[index])
        index += 1
    return "\n".join(out)


_DASH_RE = re.compile(r"[\s\u00a0]*[\u2010\u2011\u2012\u2013\u2014\u2015][\s\u00a0]*")


def _normalize_dashes(text: str) -> str:
    """Replace long dashes with a short hyphen, keeping single spaces.

    Digit ranges keep a tight hyphen (5-10), prose gets spaced one (a - b).
    """
    text = re.sub(r"(?<=\d)\s*[\u2010\u2011\u2012\u2013\u2014\u2015]\s*(?=\d)", "-", text)
    return _DASH_RE.sub(" - ", text)


def _tokenize(text: str) -> list[tuple[str, int]]:
    """Split text into word-plus-trailing-space chunks, keeping char offsets."""
    return [(m.group(0), m.start()) for m in _TOKEN_RE.finditer(text)]


def _span(tokens: list[tuple[str, int]], start: int, end: int) -> tuple[int, int]:
    first = tokens[start][1]
    last_text, last_start = tokens[end - 1]
    return first, last_start + len(last_text.rstrip())


class _ResizeGrip(tk.Label):
    """Corner handle that resizes a Text widget by dragging."""

    def __init__(self, text_widget: tk.Text, min_lines: int = 2, max_lines: int = 25) -> None:
        super().__init__(
            text_widget,
            text="◢",
            cursor="size_nw_se",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 8),
        )
        self._text = text_widget
        self._min = min_lines
        self._max = max_lines
        self._start_y = 0
        self._start_lines = 0
        self.apply_colors()
        self.place(relx=1.0, rely=1.0, anchor="se")
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)

    def apply_colors(self) -> None:
        palette = theme.colors()
        try:
            self.configure(background=palette["surface"], foreground=palette["muted"])
        except Exception:
            pass

    def _on_press(self, event) -> None:
        self._start_y = event.y_root
        self._start_lines = int(self._text.cget("height"))

    def _on_drag(self, event) -> None:
        linespace = tkfont.Font(font=self._text.cget("font")).metrics("linespace") or 18
        delta = event.y_root - self._start_y
        lines = self._start_lines + round(delta / linespace)
        lines = max(self._min, min(self._max, lines))
        if lines != int(self._text.cget("height")):
            self._text.configure(height=lines)


class App:
    def __init__(self, root: tk.Tk, cfg: dict) -> None:
        self.root = root
        self.cfg = cfg
        self.history = History()
        self.queue: queue.Queue = queue.Queue()
        self._busy = False
        self._mode = "ui"
        self._kind = "fix"
        self._accum: list[str] = []
        self.tray = None

        self._build()
        self.root.after(60, self._drain)

    # ------------------------------------------------------------------ build

    def _build(self) -> None:
        root = self.root
        theme.set_dark(theme.is_dark())
        theme.apply_ttk(root)
        theme.apply_option_defaults(root)

        root.title(config.APP_TITLE)
        root.minsize(760, 540)
        root.geometry(self.cfg.get("window_geometry") or "980x700")
        root.protocol("WM_DELETE_WINDOW", self.hide)

        self.model_var = tk.StringVar(value=self.cfg.get("model") or "GigaChat-2")
        self.keep_formatting = tk.BooleanVar(value=bool(self.cfg.get("keep_formatting", True)))
        self.highlight_var = tk.BooleanVar(value=bool(self.cfg.get("highlight_changes", True)))
        self.status_var = tk.StringVar(value="")
        self._status_job = None
        self._status_kind = "info"
        self._spell_jobs: dict[str, str] = {}
        self._primary_state = "paste"

        outer = ttk.Frame(root, padding=(12, 10, 12, 10))
        outer.pack(fill="both", expand=True)

        # --- single button row, packed before the panes so it never clips --
        bottom = ttk.Frame(outer)
        bottom.pack(side="bottom", fill="x", pady=(10, 0))

        row = ttk.Frame(bottom)
        row.pack(fill="x")

        ttk.Button(row, text="Очистить", command=self.clear_all).pack(side="left")

        # Right hand side: one action group per state (paste / fix+translate / copy).
        self.btn_copy = ttk.Button(row, text="Копировать", command=self.copy_result)
        self.btn_copy_close = ttk.Button(row, text="Копировать и закрыть", command=self.copy_and_close)
        self.btn_translate = ttk.Button(row, text="Перевести", command=lambda: self.start("translate"))
        self.btn_fix = ttk.Button(row, text="Исправить", command=lambda: self.start("fix"))
        self.btn_paste = ttk.Button(row, text="Вставить", command=self.paste_from_clipboard)
        self.btn_copy_close.pack(side="right")
        self.btn_copy.pack(side="right", padx=(0, 6))
        self.btn_translate.pack(side="right", padx=(0, 6))
        self.btn_fix.pack(side="right", padx=(0, 6))
        self.btn_paste.pack(side="right")
        self.primary_button = self.btn_paste  # kept for callers that tweak one button
        self._set_state("paste")

        frame_bg = ttk.Style().lookup("TFrame", "background") or "#f0f0f0"
        self.status_label = tk.Entry(
            bottom,
            textvariable=self.status_var,
            state="readonly",
            readonlybackground=frame_bg,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            justify="right",
            fg=theme.muted(),
            font=("Segoe UI", 9),
        )
        self.status_label.pack(fill="x", pady=(8, 0))

        # --- panes -------------------------------------------------------
        panes = ttk.Panedwindow(outer, orient="vertical")
        panes.pack(fill="both", expand=True)

        in_frame = ttk.LabelFrame(panes, text=" Исходный текст ", padding=8)
        out_frame = ttk.LabelFrame(panes, text=" Готовый текст ", padding=8)
        panes.add(in_frame, weight=1)
        panes.add(out_frame, weight=1)

        self.input_text = self._text_area(in_frame, height=8)
        self.output_text = self._text_area(out_frame, height=8)
        self._configure_tags()
        spellcheck.set_custom_words(self.cfg.get("custom_words") or [])

        # Bind by virtual key code so the hotkeys work with any keyboard layout.
        for widget in (root, self.input_text, self.output_text, self.status_label):
            widget.bind("<KeyPress>", self._on_key)

        self.input_text.bind("<<Modified>>", self._on_input_modified)
        self.output_text.bind("<<Modified>>", self._on_output_modified)
        spellcheck.start_loading()
        self.root.after(400, self._poll_spell_ready)

        theme.paint_tree(self.root)
        theme.apply_titlebar(self.root)
        self._configure_tags()
        self.root.after(250, self.input_text.focus_set)
        self.root.after(4000, self._watch_theme)

    # ---------------------------------------------------------------- theme

    def _configure_tags(self) -> None:
        palette = theme.colors()
        self.input_text.tag_configure("err", background=palette["tag_err"])
        self.output_text.tag_configure("fix", background=palette["tag_fix"])
        for widget in (self.input_text, self.output_text):
            widget.tag_configure("spell", underline=True, foreground=palette["error"])

    def _apply_theme(self) -> None:
        theme.set_dark(theme.is_dark())
        theme.apply_ttk(self.root)
        theme.apply_option_defaults(self.root)

        try:
            self.root.configure(background=theme.colors()["bg"])
        except Exception:
            pass
        theme.paint_tree(self.root)
        theme.apply_titlebar(self.root)

        for window in self.root.winfo_children():
            if isinstance(window, tk.Toplevel):
                theme.paint_tree(window)
                theme.apply_titlebar(window)

        self._refresh_grips()
        self._configure_tags()
        color = theme.error() if self._status_kind == "error" else theme.muted()
        self.status_label.configure(fg=color)

    def _refresh_grips(self, widget=None) -> None:
        widget = widget or self.root
        try:
            children = widget.winfo_children()
        except Exception:
            return
        for child in children:
            if isinstance(child, _ResizeGrip):
                child.apply_colors()
            self._refresh_grips(child)

    def _watch_theme(self) -> None:
        try:
            if theme.is_dark() != theme.is_dark_now():
                self._apply_theme()
        except Exception:
            pass
        self.root.after(4000, self._watch_theme)

    def _text_area(self, parent, height: int) -> tk.Text:
        wrapper = ttk.Frame(parent)
        wrapper.pack(fill="both", expand=True)
        widget = tk.Text(wrapper, height=height, **TEXT_OPTS)
        scroll = ttk.Scrollbar(wrapper, orient="vertical", command=widget.yview)
        widget.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        widget.pack(side="left", fill="both", expand=True)
        return widget

    # ----------------------------------------------------------------- status

    @staticmethod
    def _alt_held() -> bool:
        """Whether Alt is physically down right now (authoritative on Windows)."""
        try:
            import ctypes

            return bool(ctypes.windll.user32.GetKeyState(0x12) & 0x8000)
        except Exception:
            return False

    def _on_key(self, event) -> str | None:
        """Layout independent shortcuts.

        Tk binds standard editing actions to latin keysyms, so with a Russian
        layout Ctrl+C/V/X/A/Z stop working. Handlers below use Windows virtual
        key codes, which depend on the physical key only.

        Note: some machines report bit 0x8 on every key event (NumLock and
        friends), so Alt must not be detected by that bit; it shows up as
        0x20000 in Tk state and is also read straight from GetKeyState.
        """
        ctrl = bool(event.state & 0x0004)
        shift = bool(event.state & 0x0001)
        alt = bool(event.state & 0x20000) or self._alt_held()

        if alt:
            if ctrl and not shift and event.keycode == 67:  # Ctrl+Alt+C
                self.copy_result(plain_only=True)
                return "break"
            return None

        widget = event.widget
        vk = event.keycode

        if ctrl and shift and vk == 67:  # Ctrl+Shift+C — copy corrected text
            self.copy_result()
            return "break"

        if not ctrl or shift:
            return None

        if vk == 13:  # Enter
            self.start_fix()
            return "break"
        if vk == 67:  # C
            self._copy_selection(widget)
            return "break"
        if vk == 86:  # V
            self._paste_into(widget)
            return "break"
        if vk == 88:  # X
            self._cut_from(widget)
            return "break"
        if vk == 65:  # A
            self._select_all(widget)
            return "break"
        if vk == 90:  # Z
            self._edit(widget, "edit_undo")
            return "break"
        if vk == 89:  # Y
            self._edit(widget, "edit_redo")
            return "break"
        return None

    # -- editing helpers --------------------------------------------------
    @staticmethod
    def _selected_text(widget) -> str:
        try:
            return widget.get("sel.first", "sel.last")
        except Exception:
            pass
        # ttk.Entry / ttk.Combobox: read the selection through Tcl indices
        try:
            text = widget.get()
            start = int(widget.tk.call(widget._w, "index", "sel.first"))
            end = int(widget.tk.call(widget._w, "index", "sel.last"))
            if 0 <= start < end:
                return text[start:end]
        except Exception:
            pass
        return ""

    def _copy_selection(self, widget) -> None:
        text = self._selected_text(widget)
        if not text:
            return
        try:
            set_text(text)
            self._status("Скопировано", "ok")
        except Exception as exc:  # noqa: BLE001
            self._status(f"Не удалось скопировать: {exc}", "error")

    def _delete_selection(self, widget) -> bool:
        """Remove the selected fragment, if any; the caret stays where it was."""
        try:
            if isinstance(widget, tk.Text):
                if not widget.tag_ranges("sel"):
                    return False
                start = widget.index("sel.first")
                widget.delete("sel.first", "sel.last")
                widget.mark_set("insert", start)
                return True
            if widget.selection_present():
                try:
                    start = widget.index("sel.first")
                    end = widget.index("sel.last")
                except Exception:
                    start = int(widget.tk.call(widget._w, "index", "sel.first"))
                    end = int(widget.tk.call(widget._w, "index", "sel.last"))
                widget.delete(start, end)
                try:
                    widget.icursor(start)
                except Exception:
                    pass
                return True
        except Exception:
            pass
        return False

    def _paste_into(self, widget) -> None:
        try:
            if str(widget.cget("state")) in ("readonly", "disabled"):
                return
        except Exception:
            return

        # The text field understands structure: paste rich content as Markdown.
        text = self._clipboard_source() if widget is self.input_text else get_plain_text()
        if not text:
            return
        try:
            widget.edit_separator()
        except Exception:
            pass
        try:
            # A selection is replaced, like in any editor.
            self._delete_selection(widget)
            widget.insert("insert", text)
        except Exception:
            pass
        try:
            widget.edit_separator()
        except Exception:
            pass

    def _cut_from(self, widget) -> None:
        text = self._selected_text(widget)
        if not text:
            return
        try:
            set_text(text)
            if str(widget.cget("state")) in ("readonly", "disabled"):
                return
            try:
                widget.edit_separator()
            except Exception:
                pass
            try:
                widget.delete("sel.first", "sel.last")
            except Exception:
                start = int(widget.tk.call(widget._w, "index", "sel.first"))
                end = int(widget.tk.call(widget._w, "index", "sel.last"))
                widget.delete(start, end)
            try:
                widget.edit_separator()
            except Exception:
                pass
        except Exception:
            pass

    @staticmethod
    def _select_all(widget) -> None:
        try:
            if isinstance(widget, tk.Text):
                widget.tag_add("sel", "1.0", "end-1c")
            else:
                widget.selection_range(0, "end")
                widget.icursor("end")
        except Exception:
            pass

    @staticmethod
    def _edit(widget, command: str) -> None:
        try:
            if command == "edit_undo":
                # Tk's own <<Undo>> binding puts separators around undo, so the
                # top of the stack is not merged with later edits.
                try:
                    widget.edit_separator()
                except Exception:
                    pass
                widget.edit_undo()
                try:
                    widget.edit_separator()
                except Exception:
                    pass
            else:
                getattr(widget, command)()
        except Exception:
            pass

    def _bind_hotkeys(self, widget) -> None:
        """Attach the layout independent key handler to every editable field."""
        try:
            children = widget.winfo_children()
        except Exception:
            return
        for child in children:
            if child.winfo_class() in ("Text", "Entry", "TEntry", "TCombobox"):
                child.bind("<KeyPress>", self._on_key)
            self._bind_hotkeys(child)

    def _status(self, message: str, kind: str = "info") -> None:
        """Neutral text stays grey and fades away; errors stay red."""
        self._status_kind = "error" if kind == "error" else "info"
        color = theme.error() if kind == "error" else theme.muted()
        self.status_var.set(message)
        self.status_label.configure(fg=color)

        if self._status_job is not None:
            try:
                self.root.after_cancel(self._status_job)
            except Exception:
                pass
            self._status_job = None

        if message and kind != "error":
            self._status_job = self.root.after(5000, self._clear_status)

    def _clear_status(self) -> None:
        self._status_job = None
        self.status_var.set("")

    def _on_input_modified(self, _event=None) -> None:
        """Source text changed: the previous result no longer matches it."""
        try:
            if not self.input_text.edit_modified():
                return
            self.input_text.edit_modified(False)
        except Exception:
            return

        try:
            self.input_text.tag_remove("err", "1.0", "end")
        except Exception:
            pass

        self._reset_state()
        self._schedule_spell(self.input_text)

    def _on_output_modified(self, _event=None) -> None:
        try:
            if not self.output_text.edit_modified():
                return
            self.output_text.edit_modified(False)
        except Exception:
            return
        self._schedule_spell(self.output_text)

    def _schedule_spell(self, widget) -> None:
        if not self.cfg.get("spellcheck", True):
            return
        key = str(widget)
        job = self._spell_jobs.get(key)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        self._spell_jobs[key] = self.root.after(350, lambda: self._spellcheck_widget(widget))

    def _poll_spell_ready(self) -> None:
        if spellcheck.is_ready():
            self._spellcheck_widget(self.input_text)
            self._spellcheck_widget(self.output_text)
        else:
            self.root.after(400, self._poll_spell_ready)

    def _spellcheck_widget(self, widget) -> None:
        try:
            if not self.cfg.get("spellcheck", True) or not spellcheck.is_ready():
                widget.tag_remove("spell", "1.0", "end")
                return
            text = widget.get("1.0", "end-1c")
            spans = spellcheck.misspelled_spans(text)
            widget.tag_remove("spell", "1.0", "end")
            for start, end in spans:
                widget.tag_add("spell", f"1.0+{start}c", f"1.0+{end}c")
        except Exception:
            pass

    def _set_state(self, state: str) -> None:
        """Swap the right hand buttons: paste / fix+translate / copy."""
        self._primary_state = state
        if self._busy:
            return
        for button in (self.btn_paste, self.btn_fix, self.btn_translate, self.btn_copy, self.btn_copy_close):
            button.pack_forget()
        if state == "copy":
            self.btn_copy_close.pack(side="right")
            self.btn_copy.pack(side="right", padx=(0, 6))
        elif state == "actions":
            self.btn_translate.pack(side="right", padx=(0, 6))
            self.btn_fix.pack(side="right", padx=(0, 6))
        else:
            self.btn_paste.pack(side="right")

    def _reset_state(self) -> None:
        """Pick the state that matches the current input."""
        if self._busy:
            return
        has_text = bool(self.input_text.get("1.0", "end-1c").strip())
        self._set_state("actions" if has_text else "paste")

    def _set_busy(self, busy: bool, action: str = "fix") -> None:
        self._busy = busy
        if busy:
            for button in (self.btn_paste, self.btn_fix, self.btn_translate, self.btn_copy, self.btn_copy_close):
                button.configure(state="disabled")
            target = self.btn_translate if action == "translate" else self.btn_fix
            target.configure(text="Перевожу…" if action == "translate" else "Исправляю…")
        else:
            self.btn_fix.configure(text="Исправить", state="normal")
            self.btn_translate.configure(text="Перевести", state="normal")
            self.btn_paste.configure(state="normal")
            self.btn_copy.configure(state="normal")
            self.btn_copy_close.configure(state="normal")
            self._set_state(self._primary_state)

    # --------------------------------------------------------------- actions

    def _prompt_for(self, kind: str) -> str:
        if kind == "translate":
            return self.cfg.get("translate_prompt") or config.DEFAULT_TRANSLATE_PROMPT
        return self.cfg.get("system_prompt") or config.DEFAULT_SYSTEM_PROMPT

    def start(self, kind: str = "fix") -> None:
        if self._busy:
            return

        source = self.input_text.get("1.0", "end-1c").strip()
        if not source:
            self._status("Введите текст", "error")
            return
        if not (self.cfg.get("auth_key") or "").strip():
            self._status("Не задан ключ авторизации — Настройки в меню трея", "error")
            self.open_settings()
            return

        self._kind = kind
        self._mode = "ui"
        self._accum = []
        self.output_text.delete("1.0", "end")
        self._clear_tags()
        self._status("")
        self._set_busy(True, kind)

        self._launch(
            [
                {"role": "system", "content": self._prompt_for(kind)},
                {"role": "user", "content": source},
            ],
            source,
            kind,
        )

    def start_fix(self) -> None:
        self.start("fix")

    def start_clipboard_fix(self, kind: str = "fix") -> None:
        """Tray action: take clipboard text, process it, put the result back."""
        if self._busy:
            self.notify("Уже идёт обработка")
            return

        source = self._clipboard_source()
        if not source.strip():
            self.notify("В буфере нет текста")
            return
        if not (self.cfg.get("auth_key") or "").strip():
            self.notify("Не задан ключ авторизации")
            self.show()
            self.open_settings()
            return

        self.input_text.delete("1.0", "end")
        self.input_text.insert("1.0", source)
        try:
            self.input_text.edit_reset()
        except Exception:
            pass
        self._kind = kind
        self._mode = "clip"
        self._accum = []
        self.output_text.delete("1.0", "end")
        self._clear_tags()
        self._status("")
        self._set_busy(True, kind)

        self._launch(
            [
                {"role": "system", "content": self._prompt_for(kind)},
                {"role": "user", "content": source},
            ],
            source,
            kind,
        )

    def _clipboard_source(self) -> str:
        html = get_html()
        if html and any(
            tag in html.lower()
            for tag in ("<b", "<strong", "<ul", "<ol", "<li", "<h1", "<h2", "<h3", "<table", "<blockquote")
        ):
            converted = markdown_tools.html_to_md(html).strip()
            if converted:
                return converted
        return _repair_plain_lists(get_plain_text()).strip()

    def _launch(self, messages: list[dict], source: str, kind: str = "fix") -> None:
        model = self.model_var.get().strip() or "GigaChat"
        thread = threading.Thread(
            target=self._worker, args=(messages, source, model, kind), daemon=True
        )
        thread.start()

    def _worker(self, messages: list[dict], source: str, model: str, kind: str = "fix") -> None:
        # Spell check runs in the worker thread: generating candidates for a
        # couple of words takes a fraction of a second and must not freeze UI.
        if kind == "fix":
            try:
                hint = spellcheck.build_hint(source)
            except Exception:
                hint = ""
            if hint:
                messages = [dict(message) for message in messages]
                messages[0]["content"] = messages[0]["content"] + hint
        client = Client(
            auth_key=self.cfg.get("auth_key", ""),
            scope=self.cfg.get("scope", "GIGACHAT_API_PERS"),
            model=model,
        )
        try:
            for delta in client.chat_stream(messages, temperature=float(self.cfg.get("temperature", 0))):
                self.queue.put(("delta", delta))
            self.queue.put(("done", source, model))
        except GigaChatError as exc:
            self.queue.put(("error", str(exc), source, model))
        except Exception as exc:  # noqa: BLE001
            self.queue.put(("error", f"Непредвиденная ошибка: {exc}", source, model))

    def _drain(self) -> None:
        try:
            while True:
                item = self.queue.get_nowait()
                kind = item[0]
                if kind == "delta":
                    chunk = item[1]
                    self._accum.append(chunk)
                    self.output_text.insert("end", chunk)
                    self.output_text.see("end")
                elif kind == "done":
                    self._finish_ok(item[1], item[2])
                elif kind == "error":
                    self._finish_error(item[1])
        except queue.Empty:
            pass
        self.root.after(60, self._drain)

    def _finish_ok(self, source: str, model: str) -> None:
        self._set_busy(False)
        result = "".join(self._accum).strip()
        if not result:
            self._status("Модель вернула пустой ответ", "error")
            self._reset_state()
            return

        result = self._finalize_text(result)
        self.history.add(source, result, model, self._kind)

        # Diff highlighting makes sense only when the language is the same.
        if self._kind == "fix" and self.highlight_var.get():
            self._highlight(source, result)

        try:
            self.output_text.edit_reset()
        except Exception:
            pass

        if self._mode == "clip":
            self._copy_payload(result)
            self.notify("Перевод в буфере обмена" if self._kind == "translate" else "Исправленный текст в буфере обмена")
            self.hide()
            return

        self._set_state("copy")

    def _finish_error(self, message: str) -> None:
        self._set_busy(False)
        self._reset_state()
        self._status(message, "error")
        if self._mode == "clip":
            self.notify("Ошибка: " + message[:120])

    # ------------------------------------------------------------ highlight

    def _finalize_text(self, text: str) -> str:
        """Post-process the model answer before it is shown or saved."""
        if not self.cfg.get("normalize_dashes", True):
            return text
        cleaned = _normalize_dashes(text)
        if cleaned == text:
            return text
        try:
            self.output_text.delete("1.0", "end")
            self.output_text.insert("1.0", cleaned)
            self._accum = [cleaned]
        except Exception:
            pass
        return cleaned

    def _highlight(self, source: str, result: str) -> None:
        """Mark replaced fragments: red in the source, green in the result."""
        self._clear_tags()
        src = _tokenize(source)
        res = _tokenize(result)
        if not src or not res or len(src) + len(res) > 6000:
            return
        try:
            matcher = difflib.SequenceMatcher(
                None, [t[0] for t in src], [t[0] for t in res], autojunk=False
            )
            for tag, i1, i2, j1, j2 in matcher.get_opcodes():
                if tag in ("replace", "delete") and i2 > i1:
                    start, end = _span(src, i1, i2)
                    self.input_text.tag_add("err", f"1.0+{start}c", f"1.0+{end}c")
                if tag in ("replace", "insert") and j2 > j1:
                    start, end = _span(res, j1, j2)
                    self.output_text.tag_add("fix", f"1.0+{start}c", f"1.0+{end}c")
        except Exception:
            pass

    def _clear_tags(self) -> None:
        for widget, tag in ((self.input_text, "err"), (self.output_text, "fix")):
            try:
                widget.tag_remove(tag, "1.0", "end")
            except Exception:
                pass

    # ------------------------------------------------------------------ copy

    def _copy_payload(self, markdown_text: str, plain_only: bool = False) -> None:
        try:
            if self.keep_formatting.get() and not plain_only:
                html = markdown_tools.md_to_html(markdown_text)
                set_html_and_text(html, markdown_tools.md_to_plain(markdown_text))
            else:
                set_text(markdown_tools.md_to_plain(markdown_text))
        except Exception as exc:  # noqa: BLE001
            self._status(f"Не удалось скопировать: {exc}", "error")

    def copy_result(self, plain_only: bool = False) -> None:
        text = self.output_text.get("1.0", "end-1c").strip()
        if not text:
            self._status("Нечего копировать", "error")
            return
        self._copy_payload(text, plain_only=plain_only)
        self._status("Скопировано", "ok")
        # Copying finishes the round: offer the actions again for the same text.
        self._set_state("actions")

    def copy_and_close(self) -> None:
        text = self.output_text.get("1.0", "end-1c").strip()
        if not text:
            self._status("Нечего копировать", "error")
            return
        self._copy_payload(text)
        self.hide()

    def paste_from_clipboard(self) -> None:
        source = self._clipboard_source()
        if not source:
            self._status("В буфере нет текста", "error")
            return
        self.input_text.delete("1.0", "end")
        self.input_text.insert("1.0", source)
        try:
            self.input_text.edit_reset()
        except Exception:
            pass

    def clear_all(self, silent: bool = False) -> None:
        self._clear_tags()
        self.input_text.delete("1.0", "end")
        self.output_text.delete("1.0", "end")
        for widget in (self.input_text, self.output_text):
            try:
                widget.edit_reset()
            except Exception:
                pass
        self._reset_state()
        self._status("")

    # -------------------------------------------------------------- settings

    def _model_choices(self) -> list[str]:
        return list(self.cfg.get("available_models") or config.FALLBACK_MODELS)

    def _open_data_folder(self) -> None:
        try:
            config.ensure_dirs()
            os.startfile(str(config.CONFIG_DIR))
        except Exception as exc:  # noqa: BLE001
            self._status(f"Не удалось открыть папку: {exc}", "error")

    def open_settings(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("Настройки")
        win.transient(self.root)
        self._center_window(win, 760, 690)
        win.grab_set()

        frame = ttk.Frame(win, padding=14)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Authorization Key из личного кабинета GigaChat API").pack(anchor="w")
        key_row = ttk.Frame(frame)
        key_row.pack(fill="x", pady=(4, 12))

        key_var = tk.StringVar(value=self.cfg.get("auth_key", ""))
        key_entry = ttk.Entry(key_row, textvariable=key_var, show="•")
        key_entry.pack(side="left", fill="x", expand=True)

        show_var = tk.BooleanVar(value=False)

        def toggle_show() -> None:
            key_entry.configure(show="" if show_var.get() else "•")

        ttk.Checkbutton(key_row, text="показать", variable=show_var, command=toggle_show).pack(side="left", padx=8)

        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(0, 12))
        ttk.Label(row, text="Область доступа:").pack(side="left")
        scope_var = tk.StringVar(value=self.cfg.get("scope", "GIGACHAT_API_PERS"))
        ttk.Combobox(row, textvariable=scope_var, values=config.SCOPES, state="readonly", width=20).pack(
            side="left", padx=(6, 18)
        )
        ttk.Label(row, text="Модель:").pack(side="left")
        model_var = tk.StringVar(value=self.model_var.get())
        model_combo = ttk.Combobox(
            row, textvariable=model_var, values=self._model_choices(), width=20
        )
        model_combo.pack(side="left", padx=6)

        notebook = ttk.Notebook(frame)

        # --- correction tab ----------------------------------------------
        tab_fix = ttk.Frame(notebook, padding=8)
        notebook.add(tab_fix, text="Коррекция")

        format_var = tk.BooleanVar(value=bool(self.cfg.get("keep_formatting", True)))
        highlight_var = tk.BooleanVar(value=bool(self.cfg.get("highlight_changes", True)))
        dash_var = tk.BooleanVar(value=bool(self.cfg.get("normalize_dashes", True)))
        spell_var = tk.BooleanVar(value=bool(self.cfg.get("spellcheck", True)))
        opts = ttk.Frame(tab_fix)
        opts.pack(fill="x", pady=(0, 8))
        opts.columnconfigure(0, weight=1)
        opts.columnconfigure(1, weight=1)
        ttk.Checkbutton(
            opts,
            text="Копировать с сохранением форматирования",
            variable=format_var,
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))
        ttk.Checkbutton(
            opts,
            text="Подсвечивать правки",
            variable=highlight_var,
        ).grid(row=0, column=1, sticky="w", pady=(0, 4))
        ttk.Checkbutton(
            opts,
            text="Заменять длинные тире на дефис",
            variable=dash_var,
        ).grid(row=1, column=0, sticky="w")
        ttk.Checkbutton(
            opts,
            text="Проверять орфографию",
            variable=spell_var,
        ).grid(row=1, column=1, sticky="w")

        ttk.Label(tab_fix, text="Свои слова (по одному в строке)").pack(anchor="w")
        custom_box = tk.Text(tab_fix, height=3, wrap="word", font=("Segoe UI", 10), relief="solid", borderwidth=1)
        custom_box.pack(fill="x", pady=(4, 8))
        _ResizeGrip(custom_box, 2, 10)
        custom_box.insert("1.0", "\n".join(self.cfg.get("custom_words") or []))

        ttk.Label(tab_fix, text="Системный промпт").pack(anchor="w")
        prompt_box = tk.Text(tab_fix, height=7, wrap="word", font=("Segoe UI", 10), relief="solid", borderwidth=1)
        prompt_box.pack(fill="x", pady=(4, 0))
        _ResizeGrip(prompt_box, 3, 24)
        prompt_box.insert("1.0", self.cfg.get("system_prompt") or config.DEFAULT_SYSTEM_PROMPT)

        # --- translation tab ----------------------------------------------
        tab_tr = ttk.Frame(notebook, padding=8)
        notebook.add(tab_tr, text="Перевод RU → EN")

        ttk.Label(
            tab_tr,
            text="Направление перевода зашито: русский → английский.",
            foreground=theme.muted(),
        ).pack(anchor="w", pady=(0, 6))
        translate_box = tk.Text(tab_tr, height=10, wrap="word", font=("Segoe UI", 10), relief="solid", borderwidth=1)
        translate_box.pack(fill="x")
        _ResizeGrip(translate_box, 3, 24)
        translate_box.insert("1.0", self.cfg.get("translate_prompt") or config.DEFAULT_TRANSLATE_PROMPT)

        # --- shortcuts tab ------------------------------------------------
        tab_keys = ttk.Frame(notebook, padding=8)
        notebook.add(tab_keys, text="Горячие клавиши")

        info_bg = ttk.Style().lookup("TFrame", "background") or "#f0f0f0"
        keys_box = tk.Text(
            tab_keys,
            wrap="none",
            font=("Segoe UI", 9),
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            background=info_bg,
            fg=theme.muted(),
        )
        keys_box.pack(fill="both", expand=True)
        keys_box.insert("1.0", SHORTCUTS_TEXT)
        keys_box.configure(state="disabled")

        # --- help tab -----------------------------------------------------
        tab_help = ttk.Frame(notebook, padding=8)
        notebook.add(tab_help, text="Помощь")

        ttk.Button(
            tab_help,
            text="Открыть папку с данными",
            command=self._open_data_folder,
        ).pack(side="bottom", anchor="w", pady=(8, 0))

        help_wrap = ttk.Frame(tab_help)
        help_wrap.pack(fill="both", expand=True)
        help_box = tk.Text(
            help_wrap,
            wrap="word",
            font=("Segoe UI", 9),
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            background=info_bg,
            fg=theme.muted(),
        )
        help_scroll = ttk.Scrollbar(help_wrap, orient="vertical", command=help_box.yview)
        help_box.configure(yscrollcommand=help_scroll.set)
        help_scroll.pack(side="right", fill="y")
        help_box.pack(side="left", fill="both", expand=True)
        help_box.insert("1.0", HELP_TEXT)
        help_box.configure(state="disabled")

        buttons = ttk.Frame(frame)
        buttons.pack(side="bottom", fill="x", pady=(8, 0))

        result_var = tk.StringVar(value="")
        result_label = ttk.Label(frame, textvariable=result_var, foreground=theme.muted(), wraplength=700, justify="left")
        result_label.pack(side="bottom", anchor="w", pady=(0, 6))

        # The notebook is packed last: an expanding widget takes the leftover
        # room only after everything else has been placed.
        notebook.pack(fill="both", expand=True)

        def test_connection() -> None:
            result_var.set("Проверяю подключение…")
            result_label.configure(foreground=theme.muted())
            client = Client(auth_key=key_var.get().strip(), scope=scope_var.get(), model=model_var.get())

            def run() -> None:
                ok, message, names = client.check()
                self.root.after(0, lambda: _show_result(ok, message, names))

            def _show_result(ok: bool, message: str, names: list[str]) -> None:
                chat_models = [n for n in names if "embedding" not in n.lower()]
                if ok and chat_models:
                    self.cfg["available_models"] = chat_models
                    model_combo.configure(values=chat_models)
                    if model_var.get() not in chat_models:
                        model_var.set(chat_models[0])
                    config.save(self.cfg)
                result_label.configure(foreground=theme.ok() if ok else theme.error())
                result_var.set(message)

            threading.Thread(target=run, daemon=True).start()

        def save() -> None:
            self.cfg["auth_key"] = key_var.get().strip()
            self.cfg["scope"] = scope_var.get()
            self.cfg["model"] = model_var.get().strip() or "GigaChat"
            self.cfg["system_prompt"] = prompt_box.get("1.0", "end-1c").strip() or config.DEFAULT_SYSTEM_PROMPT
            self.cfg["translate_prompt"] = (
                translate_box.get("1.0", "end-1c").strip() or config.DEFAULT_TRANSLATE_PROMPT
            )
            self.cfg["keep_formatting"] = bool(format_var.get())
            self.cfg["highlight_changes"] = bool(highlight_var.get())
            self.cfg["normalize_dashes"] = bool(dash_var.get())
            self.cfg["spellcheck"] = bool(spell_var.get())
            raw_words = custom_box.get("1.0", "end-1c")
            words = [w.strip() for w in re.split(r"[\s,;]+", raw_words) if w.strip()]
            self.cfg["custom_words"] = words
            spellcheck.set_custom_words(words)
            if self.cfg["spellcheck"]:
                self._schedule_spell(self.input_text)
                self._schedule_spell(self.output_text)
            else:
                for widget in (self.input_text, self.output_text):
                    widget.tag_remove("spell", "1.0", "end")
            self.keep_formatting.set(bool(format_var.get()))
            self.highlight_var.set(bool(highlight_var.get()))
            if not self.cfg["highlight_changes"]:
                self._clear_tags()
            config.save(self.cfg)
            self.model_var.set(self.cfg["model"])
            self._status("Настройки сохранены", "ok")
            win.destroy()

        ttk.Button(buttons, text="Проверить подключение", command=test_connection).pack(side="left")
        ttk.Button(buttons, text="Сохранить", command=save).pack(side="right")
        ttk.Button(buttons, text="Отмена", command=win.destroy).pack(side="right", padx=6)

        self._bind_hotkeys(win)

        self._apply_theme()

    # --------------------------------------------------------------- history

    def open_history(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("История")
        win.transient(self.root)
        self._center_window(win, 760, 520)

        frame = ttk.Frame(win, padding=12)
        frame.pack(fill="both", expand=True)

        listbox = tk.Listbox(frame, font=("Segoe UI", 10), activestyle="none", selectmode="browse")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=listbox.yview)
        listbox.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        listbox.pack(side="left", fill="both", expand=True)

        entries: list[dict] = []

        def refresh() -> None:
            listbox.delete(0, "end")
            entries.clear()
            for entry in self.history.all():
                preview = " ".join((entry.get("result") or "").split())[:80]
                stamp = (entry.get("ts") or "")[:16].replace("T", " ")
                kind = "перевод" if entry.get("kind") == "translate" else "правка"
                listbox.insert("end", f"{stamp}  ·  {kind}  ·  {entry.get('model', '')}  ·  {preview}")
                entries.append(entry)
            if not entries:
                listbox.insert("end", "История пуста")

        def selected() -> dict | None:
            selection = listbox.curselection()
            if not selection or not entries:
                return None
            index = selection[0]
            return entries[index] if index < len(entries) else None

        def copy_selected() -> None:
            entry = selected()
            if entry:
                self._copy_payload(entry.get("result", ""))
                self._status("Скопировано из истории", "ok")

        def load_selected() -> None:
            entry = selected()
            if entry:
                self.input_text.delete("1.0", "end")
                self.input_text.insert("1.0", entry.get("source", ""))
                self.output_text.delete("1.0", "end")
                self.output_text.insert("1.0", entry.get("result", ""))
                self._status("Загружено из истории", "ok")
                win.destroy()

        def clear_history() -> None:
            self.history.clear()
            refresh()

        tools = ttk.Frame(win, padding=(12, 0, 12, 12))
        tools.pack(fill="x")
        ttk.Button(tools, text="Скопировать результат", command=copy_selected).pack(side="left")
        ttk.Button(tools, text="Загрузить в поля", command=load_selected).pack(side="left", padx=6)
        ttk.Button(tools, text="Очистить историю", command=clear_history).pack(side="left", padx=6)
        ttk.Button(tools, text="Закрыть", command=win.destroy).pack(side="right")

        listbox.bind("<Double-Button-1>", lambda _e: load_selected())

        def on_list_key(event):
            # Layout independent Ctrl+C
            if event.state & 0x0004 and event.keycode == 67:
                copy_selected()
                return "break"
            return None

        listbox.bind("<KeyPress>", on_list_key)
        refresh()
        self._apply_theme()

    # ----------------------------------------------------------- tray bridge

    def _center_window(self, win: tk.Toplevel, width: int, height: int) -> None:
        """Open a dialog in the middle of the app window, or of the screen."""
        win.update_idletasks()
        screen_w = win.winfo_screenwidth()
        screen_h = win.winfo_screenheight()
        if self.root.winfo_viewable():
            px, py = self.root.winfo_rootx(), self.root.winfo_rooty()
            pw, ph = self.root.winfo_width(), self.root.winfo_height()
        else:
            px, py, pw, ph = 0, 0, screen_w, screen_h
        x = max(0, min(px + (pw - width) // 2, screen_w - width))
        y = max(0, min(py + (ph - height) // 2, screen_h - height))
        win.geometry(f"{width}x{height}+{x}+{y}")

    def notify(self, message: str) -> None:
        if self.tray is not None:
            try:
                self.tray.notify(message, config.APP_NAME)
            except Exception:
                pass

    def hide(self) -> None:
        self._remember_geometry()
        self.root.withdraw()

    def show(self) -> None:
        # Every opening starts from a clean sheet with the caret in the input.
        if not self._busy:
            self.clear_all(silent=True)
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.input_text.focus_set()

    def _remember_geometry(self) -> None:
        try:
            if self.root.state() == "normal":
                self.cfg["window_geometry"] = self.root.geometry()
                config.save(self.cfg)
        except Exception:
            pass

    def quit(self) -> None:
        self._remember_geometry()
        try:
            self.root.destroy()
        except Exception:
            pass

