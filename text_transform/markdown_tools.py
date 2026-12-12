"""Markdown to HTML (for rich clipboard) and HTML to Markdown (for rich input)."""

from __future__ import annotations

import re
from html.parser import HTMLParser

HTML_STYLE = (
    "font-family: 'Segoe UI', Calibri, Arial, sans-serif;"
    "font-size: 11pt;"
    "line-height: 1.45;"
)

SKIP_TAGS = {"style", "script", "head", "meta", "title"}


def md_to_html(markdown_text: str) -> str:
    """Render Markdown to a small styled HTML document body."""
    text = (markdown_text or "").strip()
    if not text:
        return ""

    try:
        import markdown as mdlib

        body = mdlib.markdown(
            text,
            extensions=["extra", "sane_lists", "nl2br"],
            output_format="html5",
        )
    except Exception:
        body = "<p>" + "<br>".join(_escape(line) for line in text.splitlines()) + "</p>"

    return f'<div style="{HTML_STYLE}">{body}</div>'


def md_to_plain(markdown_text: str) -> str:
    """Flatten Markdown to readable plain text (used for the text fallback)."""
    text = markdown_text or ""
    text = re.sub(r"```.*?```", lambda m: m.group(0).strip("`").strip(), text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", text, flags=re.S)
    text = re.sub(r"__(.+?)__", r"\1", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^>\s?", "", text, flags=re.M)
    text = re.sub(r"^\s*[-*+]\s+", "• ", text, flags=re.M)
    text = re.sub(r"^\s*_{3,}\s*$", "", text, flags=re.M)
    return text.strip()


def _escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


class _HtmlToMarkdown(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip_depth = 0
        self.lists: list[dict] = []
        self.href: str | None = None
        self.in_pre = False
        self.pending_li = False
        self.table_depth = 0
        self.rows: list[list[str]] = []
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.cell_sink: list[str] | None = None

    # -- helpers ---------------------------------------------------------
    def _emit(self, value: str) -> None:
        (self.cell_sink if self.cell_sink is not None else self.out).append(value)

    def _newlines(self, count: int = 1) -> None:
        if self.cell_sink is not None:
            return
        text = "".join(self.out)
        if not text:
            return
        trailing = len(text) - len(text.rstrip("\n"))
        if trailing < count:
            self.out.append("\n" * (count - trailing))

    # -- parser ----------------------------------------------------------
    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._newlines(2)
            self._emit("#" * int(tag[1]) + " ")
        elif tag == "p":
            # A paragraph right after a list marker must not break the line,
            # otherwise "1." ends up on its own line above the item text.
            if self.pending_li:
                self.pending_li = False
            elif self.lists:
                self._newlines(1)
            else:
                self._newlines(2)
        elif tag == "br":
            self._emit("\n")
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag == "u":
            self._emit("<u>")
        elif tag in ("del", "s", "strike"):
            self._emit("~~")
        elif tag == "code":
            self._emit("`")
        elif tag == "pre":
            self._newlines(2)
            self._emit("```\n")
            self.in_pre = True
        elif tag == "blockquote":
            self._newlines(2)
        elif tag in ("ul", "ol"):
            self._newlines(1 if self.lists else 2)
            self.lists.append({"kind": tag, "counter": 0})
        elif tag == "li":
            if not self.lists:
                self.lists.append({"kind": "ul", "counter": 0})
            current = self.lists[-1]
            indent = "    " * (len(self.lists) - 1)
            self._newlines(1)
            if current["kind"] == "ol":
                current["counter"] += 1
                self._emit(f"{indent}{current['counter']}. ")
            else:
                self._emit(f"{indent}- ")
            self.pending_li = True
        elif tag == "a":
            self.href = dict(attrs).get("href")
            self._emit("[")
        elif tag == "table":
            self._newlines(2)
            self.table_depth += 1
            self.rows = []
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []
            self.cell_sink = self.cell
        elif tag in ("div", "section", "article", "header", "footer"):
            self._newlines(2)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in SKIP_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "blockquote"):
            self._newlines(2)
        elif tag == "p":
            self._newlines(1 if self.lists else 2)
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag == "u":
            self._emit("</u>")
        elif tag in ("del", "s", "strike"):
            self._emit("~~")
        elif tag == "code":
            self._emit("`")
        elif tag == "pre":
            self.in_pre = False
            self._emit("\n```\n")
            self._newlines(2)
        elif tag in ("ul", "ol"):
            if self.lists:
                self.lists.pop()
            self._newlines(1 if self.lists else 2)
        elif tag == "li":
            self.pending_li = False
            self._newlines(1)
        elif tag == "a":
            href = self.href or ""
            self._emit(f"]({href})" if href else "]")
            self.href = None
        elif tag in ("td", "th"):
            cell_text = "".join(self.cell or "").strip()
            self.cell_sink = None
            self.cell = None
            if self.row is not None:
                self.row.append(cell_text)
        elif tag == "tr":
            if self.row is not None:
                self.rows.append(self.row)
            self.row = None
        elif tag == "table":
            self._flush_table()
            self.table_depth = max(0, self.table_depth - 1)
        elif tag in ("div", "section", "article", "header", "footer"):
            self._newlines(2)

    def handle_data(self, data: str) -> None:
        if self.skip_depth:
            return
        if self.in_pre:
            self._emit(data)
            return
        text = re.sub(r"\s+", " ", data)
        if text.strip():
            self.pending_li = False
        if not text.strip():
            if text and self.out and not "".join(self.out).endswith((" ", "\n")):
                self._emit(" ")
            return
        self._emit(text)

    def _flush_table(self) -> None:
        rows = [r for r in self.rows if r]
        self.rows = []
        if not rows:
            return
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        lines = ["| " + " | ".join(rows[0]) + " |", "| " + " | ".join(["---"] * width) + " |"]
        for row in rows[1:]:
            lines.append("| " + " | ".join(row) + " |")
        self.out.append("\n\n" + "\n".join(lines) + "\n\n")

    def result(self) -> str:
        text = "".join(self.out)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def html_to_md(html: str) -> str:
    parser = _HtmlToMarkdown()
    try:
        parser.feed(html or "")
        parser.close()
        return parser.result()
    except Exception:
        stripped = re.sub(r"<[^>]+>", " ", html or "")
        return re.sub(r"[ \t]{2,}", " ", stripped).strip()
