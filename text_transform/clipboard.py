"""Windows clipboard access: plain text, rich HTML (CF_HTML) and formatted copy."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

CF_UNICODETEXT = 13
CF_TEXT = 1
GMEM_MOVEABLE = 0x0002

user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.restype = wintypes.BOOL
user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
user32.RegisterClipboardFormatW.restype = wintypes.UINT
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE
user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
user32.IsClipboardFormatAvailable.restype = wintypes.BOOL

kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]


def _open(retries: int = 12) -> bool:
    for _ in range(retries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.05)
    return False


def _read_block(fmt: int) -> bytes | None:
    handle = user32.GetClipboardData(fmt)
    if not handle:
        return None
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        return None
    try:
        size = kernel32.GlobalSize(handle)
        if not size:
            return None
        return ctypes.string_at(ptr, size)
    finally:
        kernel32.GlobalUnlock(handle)


def get_plain_text() -> str:
    fmt = CF_UNICODETEXT
    if not user32.IsClipboardFormatAvailable(fmt):
        fmt = CF_TEXT
        if not user32.IsClipboardFormatAvailable(fmt):
            return ""
    if not _open():
        return ""
    try:
        data = _read_block(fmt)
    finally:
        user32.CloseClipboard()
    if not data:
        return ""
    if fmt == CF_UNICODETEXT:
        return data.decode("utf-16-le", errors="replace").split("\x00", 1)[0]
    return data.decode("cp1251", errors="replace").split("\x00", 1)[0]


def get_html() -> str | None:
    """Return the HTML fragment carried by the clipboard, if any."""
    fmt = user32.RegisterClipboardFormatW("HTML Format")
    if not fmt or not user32.IsClipboardFormatAvailable(fmt):
        return None
    if not _open():
        return None
    try:
        data = _read_block(fmt)
    finally:
        user32.CloseClipboard()
    if not data:
        return None

    try:
        header_end = data.find(b"<html")
        header = data[: max(header_end, 0)].decode("ascii", errors="replace")
        values = {}
        for line in header.splitlines():
            if ":" in line:
                key, _, value = line.partition(":")
                values[key.strip().lower()] = value.strip()
        start = int(values.get("startfragment", "0"))
        end = int(values.get("endfragment", "0"))
        if end > start >= 0:
            return data[start:end].decode("utf-8", errors="replace")
    except Exception:
        pass

    decoded = data.decode("utf-8", errors="replace")
    if "<!--StartFragment-->" in decoded:
        part = decoded.split("<!--StartFragment-->", 1)[1]
        return part.split("<!--EndFragment-->", 1)[0]
    return None


def _build_cf_html(fragment: str) -> bytes:
    pre = "<html><body><!--StartFragment-->"
    post = "<!--EndFragment--></body></html>"
    header = (
        "Version:1.0\r\n"
        "StartHTML:{sh}\r\n"
        "EndHTML:{eh}\r\n"
        "StartFragment:{sf}\r\n"
        "EndFragment:{ef}\r\n"
    )
    zeros = header.format(sh="0000000000", eh="0000000000", sf="0000000000", ef="0000000000")
    base = len(zeros.encode("utf-8"))
    start_frag = base + len(pre.encode("utf-8"))
    end_frag = start_frag + len(fragment.encode("utf-8"))
    end_html = end_frag + len(post.encode("utf-8"))
    head = header.format(
        sh=f"{base:010d}",
        eh=f"{end_html:010d}",
        sf=f"{start_frag:010d}",
        ef=f"{end_frag:010d}",
    )
    return (head + pre + fragment + post).encode("utf-8")


def _alloc(data: bytes) -> int:
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data) + 1)
    if not handle:
        return 0
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        kernel32.GlobalFree(handle)
        return 0
    try:
        ctypes.memmove(ptr, data, len(data))
    finally:
        kernel32.GlobalUnlock(handle)
    return handle


def set_html_and_text(html: str, text: str) -> None:
    """Put rich text and its plain-text fallback on the clipboard."""
    html_format = user32.RegisterClipboardFormatW("HTML Format")
    if not _open():
        raise RuntimeError("Не удалось открыть буфер обмена")

    handles: list[int] = []
    try:
        user32.EmptyClipboard()

        if html and html_format:
            handle = _alloc(_build_cf_html(html))
            if handle:
                user32.SetClipboardData(html_format, handle)
                handles.append(handle)

        payload = (text or "").encode("utf-16-le") + b"\x00\x00"
        handle = _alloc(payload)
        if handle:
            user32.SetClipboardData(CF_UNICODETEXT, handle)
            handles.append(handle)
    finally:
        user32.CloseClipboard()


def set_text(text: str) -> None:
    set_html_and_text("", text)
