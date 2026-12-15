"""Offline spell checking for Russian and English text.

Russian is checked by morphology (pymorphy3), so any inflected form of a known
word passes; English is checked against the pyspellchecker word list. Both
dictionaries live in the package dependencies and need no network access.
"""

from __future__ import annotations

import re
import threading

_WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z]+(?:[-'’][А-Яа-яЁёA-Za-z]+)*")
_RU_RE = re.compile(r"[а-яё]+(?:[-'’][а-яё]+)*")
_EXCLUDE_RE = re.compile(
    r"```.*?```|`[^`\n]*`|https?://\S+|www\.\S+",
    re.DOTALL,
)

_lock = threading.Lock()
_ready = threading.Event()
_morph = None
_english_words = None
_verdict_cache: dict[str, bool] = {}
_loading_started = False


def _load() -> None:
    global _morph, _english_words
    try:
        import pymorphy3
        from spellchecker import SpellChecker

        morph = pymorphy3.MorphAnalyzer()
        english = SpellChecker(language="en")
        with _lock:
            _morph = morph
            _english_words = english
    except Exception:
        _morph = None
        _english_words = None
    finally:
        _ready.set()


def start_loading() -> None:
    """Load dictionaries in the background; safe to call repeatedly."""
    global _loading_started
    with _lock:
        if _loading_started:
            return
        _loading_started = True
    threading.Thread(target=_load, name="spellcheck-loader", daemon=True).start()


def is_ready() -> bool:
    return _ready.is_set() and _morph is not None and _english_words is not None


def _is_known_ru(word: str) -> bool:
    parts = [part for part in re.split(r"[-'’]", word) if part]
    if not parts:
        return True
    for part in parts:
        if not _morph.parse(part)[0].is_known:
            return False
    return True


def is_known(word: str) -> bool:
    """True when the word is a known Russian form or a known English word."""
    lowered = word.lower()
    cached = _verdict_cache.get(lowered)
    if cached is not None:
        return cached

    if _RU_RE.fullmatch(lowered):
        known = _is_known_ru(lowered)
    else:
        known = lowered in _english_words

    _verdict_cache[lowered] = known
    return known


def misspelled_spans(text: str) -> list[tuple[int, int]]:
    """Return (start, end) character spans of words that look misspelled.

    Markdown code, inline code and URLs are skipped; short tokens and
    abbreviations in capitals are ignored.
    """
    if not text or not is_ready():
        return []

    excluded: list[tuple[int, int]] = [m.span() for m in _EXCLUDE_RE.finditer(text)]

    def inside_excluded(start: int, end: int) -> bool:
        return any(start < ex_end and end > ex_start for ex_start, ex_end in excluded)

    spans: list[tuple[int, int]] = []
    for match in _WORD_RE.finditer(text):
        start, end = match.span()
        word = match.group(0)
        if len(word) < 2 or word.isupper():
            continue
        if inside_excluded(start, end):
            continue
        if not is_known(word):
            spans.append((start, end))
    return spans
