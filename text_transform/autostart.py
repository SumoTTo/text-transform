"""Windows autostart via the per-user Run registry key."""

from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "TextTransform"
LEGACY_VALUE = "TextFix"


def migrate_legacy() -> None:
    """Move the autostart entry left by the old TextFix name."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, LEGACY_VALUE)
    except OSError:
        return

    try:
        if not is_enabled():
            enable()
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, LEGACY_VALUE)
    except OSError:
        pass


def _pythonw() -> str:
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.exists() else exe)


def launch_command() -> str:
    """Command line that starts the app minimized to the tray, without a console."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --hidden'

    main_script = Path(__file__).resolve().parent.parent / "app.py"
    if main_script.exists():
        return f'"{_pythonw()}" "{main_script}" --hidden'
    return f'"{_pythonw()}" -m text_transform --hidden'


def is_enabled() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return bool(value)
    except OSError:
        return False


def enable() -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, launch_command())


def disable() -> None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
    except OSError:
        pass


def set_enabled(enabled: bool) -> None:
    enable() if enabled else disable()
