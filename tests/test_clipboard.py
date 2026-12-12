"""Clipboard: plain text, rich HTML and the plain-only copy path."""

from __future__ import annotations

from support import check
from text_transform import clipboard, markdown_tools as mt


def run() -> None:
    saved = clipboard.get_plain_text()
    try:
        text = "1. Первый пункт\n2. Второй пункт\n\nАбзац."
        html = mt.md_to_html("1. Первый пункт\n2. Второй пункт\n\nАбзац.")

        clipboard.set_html_and_text(html, text)
        got_html = clipboard.get_html() or ""
        got_text = clipboard.get_plain_text()
        check("rich copy keeps html", "<li>" in got_html, got_html[:120])
        check("rich copy keeps text", got_text == text, repr(got_text))
        check("rich copy keeps newlines", got_text.count("\n") == 3, got_text.count("\n"))

        clipboard.set_text("только текст\nвторая строка")
        check("plain copy has no html", clipboard.get_html() is None, clipboard.get_html())
        check(
            "plain copy keeps newlines",
            clipboard.get_plain_text().count("\n") == 1,
            repr(clipboard.get_plain_text()),
        )
    finally:
        clipboard.set_text(saved)
