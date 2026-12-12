"""Application entry point: single instance guard, tray icon and window wiring."""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import tkinter as tk
from ctypes import wintypes

from . import autostart, config
from .ui import App

MUTEX_NAME = "Local\\TextTransformSingleInstance"
SW_RESTORE = 9


def _setup_logging() -> None:
    config.ensure_dirs()
    logging.basicConfig(
        filename=str(config.LOG_FILE),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    sys.excepthook = lambda exc_type, exc, tb: logging.exception("unhandled", exc_info=(exc_type, exc, tb))


def _acquire_mutex():
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    already_running = kernel32.GetLastError() == 183
    return handle, already_running


def _signal_existing() -> bool:
    """Bring the already running window to the front instead of starting twice."""
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            if buffer.value == config.APP_TITLE:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(callback, 0)
    if not found:
        return False

    hwnd = found[0]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.ShowWindow(hwnd, 5)
    user32.SetForegroundWindow(hwnd)
    return True


def _build_icon_image():
    from PIL import Image, ImageDraw, ImageFont

    if config.ICON_FILE.exists():
        try:
            return Image.open(config.ICON_FILE).convert("RGBA")
        except Exception:
            pass

    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([2, 2, 61, 61], radius=14, fill="#1f6feb")
    font = None
    for name in ("arialbd.ttf", "segoeuib.ttf", "Segoe UI Bold.ttf"):
        try:
            font = ImageFont.truetype(name, 40)
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    draw.text((32, 34), "T", font=font, fill="white", anchor="mm")

    config.ensure_dirs()
    try:
        image.save(config.ICON_FILE)
    except Exception:
        pass
    return image


def main() -> None:
    _setup_logging()
    autostart.migrate_legacy()
    hidden = "--hidden" in sys.argv

    handle, already_running = _acquire_mutex()
    if already_running:
        _signal_existing()
        return

    cfg = config.load()

    root = tk.Tk()
    if hidden:
        root.withdraw()

    app = App(root, cfg)

    try:
        image = _build_icon_image()
        root.iconphoto(True, tk.PhotoImage(file=str(config.ICON_FILE)))
    except Exception:
        image = None

    tray = None
    try:
        import pystray

        def on_open(_icon=None, _item=None) -> None:
            root.after(0, app.show)

        def on_clipboard(_icon=None, _item=None) -> None:
            root.after(0, lambda: app.start_clipboard_fix("fix"))

        def on_clipboard_translate(_icon=None, _item=None) -> None:
            root.after(0, lambda: app.start_clipboard_fix("translate"))

        def on_history(_icon=None, _item=None) -> None:
            root.after(0, lambda: (app.show(), app.open_history()))

        def on_settings(_icon=None, _item=None) -> None:
            root.after(0, lambda: (app.show(), app.open_settings()))

        def on_autostart(icon, _item=None) -> None:
            autostart.set_enabled(not autostart.is_enabled())
            icon.update_menu()

        def on_quit(icon, _item=None) -> None:
            root.after(0, app.quit)
            icon.stop()

        menu = pystray.Menu(
            pystray.MenuItem("Открыть", on_open, default=True),
            pystray.MenuItem("Исправить текст из буфера", on_clipboard),
            pystray.MenuItem("Перевести текст из буфера", on_clipboard_translate),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("История", on_history),
            pystray.MenuItem("Настройки", on_settings),
            pystray.MenuItem(
                "Запускать с Windows",
                on_autostart,
                checked=lambda _item: autostart.is_enabled(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Выход", on_quit),
        )

        tray = pystray.Icon("text-transform", image, config.APP_TITLE, menu)
        app.tray = tray
        tray.run_detached()
    except Exception as exc:  # noqa: BLE001
        logging.warning("tray unavailable: %s", exc)

    if not hidden:
        root.deiconify()

    try:
        root.mainloop()
    finally:
        try:
            if tray is not None:
                tray.stop()
        except Exception:
            pass
