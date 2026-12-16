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

    candidates = spellcheck.suggest_candidates("перещёл")
    check("candidate found for typo", "перешёл" in candidates, candidates)
    check("name has no candidates", spellcheck.suggest_candidates("ДипСик") == [])

    spellcheck.set_custom_words(["ДипСик", "промпту"])
    check("custom words pass", spellcheck.misspelled_spans("ДипСик и промпту") == [])
    spellcheck.set_custom_words([])
    check("custom words cleared", len(spellcheck.misspelled_spans("ДипСик и промпту")) == 2)

    hint = spellcheck.build_hint("Вчера он перещёл домой.")
    check("hint names candidates", "перещёл" in hint and "перешёл" in hint, hint)
    check("hint empty for clean text", spellcheck.build_hint("Всё хорошо.") == "")
    hint_name = spellcheck.build_hint("Текст про ДипСик.")
    check("hint marks unknown names", "вариантов нет" in hint_name, hint_name)
