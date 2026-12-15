"""Offline spell checking: Russian morphology and English word list."""

from __future__ import annotations

import time

from support import check
from text_transform import spellcheck


def run() -> None:
    spellcheck.start_loading()
    for _ in range(100):
        if spellcheck.is_ready():
            break
        time.sleep(0.1)

    check("dictionary loaded", spellcheck.is_ready())
    check("correct russian passes", spellcheck.misspelled_spans("Вчера он пришёл домой.") == [])

    text = "Вчера он перещёл домой."
    spans = spellcheck.misspelled_spans(text)
    check("russian typo flagged", spans == [(9, 16)], (spans, [text[a:b] for a, b in spans]))

    check("correct english passes", spellcheck.misspelled_spans("This is a simple sentence.") == [])
    spans = spellcheck.misspelled_spans("This is a simplle sentence.")
    check("english typo flagged", len(spans) == 1, spans)

    check("code blocks skipped", spellcheck.misspelled_spans("```\nперещёл\n```") == [])
    check("inline code skipped", spellcheck.misspelled_spans("здесь `перещёл` внутри") == [])
    check("urls skipped", spellcheck.misspelled_spans("см. https://example.com/перещёл") == [])
    check("abbreviations skipped", spellcheck.misspelled_spans("API и WPE — хорошо") == [])
