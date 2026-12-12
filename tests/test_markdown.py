"""Markdown ↔ HTML conversion, list repair and dash normalisation."""

from __future__ import annotations

from support import check
from text_transform import markdown_tools as mt
from text_transform.ui import _normalize_dashes, _repair_plain_lists


def run() -> list[str]:
    md = "Заголовок\n\n**жирный** и *курсив*\n\n- пункт один\n- пункт два"
    html = mt.md_to_html(md)
    check("md→html strong", "<strong>жирный</strong>" in html, html[:120])
    check("md→html list", "<ul>" in html and "<li>" in html)

    rich = (
        '<p>Привет, <b>мир</b> и <i>курсив</i>.</p>'
        "<ul><li>раз</li><li>два</li></ul>"
        "<h2>Раздел</h2>"
        "<table><tr><td>A</td><td>B</td></tr><tr><td>1</td><td>2</td></tr></table>"
    )
    back = mt.html_to_md(rich)
    check("html→md bold", "**мир**" in back, back)
    check("html→md italic", "*курсив*" in back, back)
    check("html→md bullets", "- раз" in back and "- два" in back, back)
    check("html→md heading", "## Раздел" in back, back)
    check("html→md table", "| A | B |" in back, back)

    # Jira-style nested lists: <li><p>text</p><ol>…</ol></li>
    jira = (
        "<ol><li><p>Image alt text.</p>"
        "<ol><li><p>Я проверил меню.</p></li></ol></li>"
        "<li><p>star.svg</p><ol><li><p>Звезда выведена.</p></li></ol></li></ol>"
    )
    nested = mt.html_to_md(jira)
    check("nested list keeps marker with text", "1. Image alt text." in nested, nested)
    check("nested list has no orphan marker", "\n1.\n" not in nested, nested)
    check("nested list indented", "    1. Я проверил меню." in nested, nested)

    plain = mt.md_to_plain("**Жирный** текст и [ссылка](https://x.y)")
    check("md→plain", plain == "Жирный текст и ссылка", plain)

    broken = "1.\nImage alt text.\n\n  1.\nТекст пункта"
    repaired = _repair_plain_lists(broken)
    check("plain list repaired", "1. Image alt text." in repaired, repaired)
    check("plain nested indented", "    1. Текст пункта" in repaired, repaired)

    check("dash in prose", _normalize_dashes("a—b") == "a - b", _normalize_dashes("a—b"))
    check("spaced dash", _normalize_dashes("Текст — итог") == "Текст - итог")
    check("digit range untouched", _normalize_dashes("5–10 дней") == "5-10 дней")
    check("hyphenated words untouched", _normalize_dashes("well-known e-mail") == "well-known e-mail")

    return []
