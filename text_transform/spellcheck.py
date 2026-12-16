"""Offline spell checking for Russian and English text.

Russian is checked by morphology (pymorphy3), so any inflected form of a known
word passes; English is checked against the pyspellchecker word list. Both
dictionaries live in the package dependencies and need no network access.

The module also suggests correction candidates: for an unknown Russian word it
tries every one-edit change (substitution, insertion, deletion) and keeps the
forms the morphology dictionary knows, ranked by the Russian frequency list
from pyspellchecker.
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
_RU_ALPHABET = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"

_lock = threading.Lock()
_ready = threading.Event()
_morph = None
_english_words = None
_ru_freq: dict[str, int] = {}
_custom_words: set[str] = set()
_verdict_cache: dict[str, bool] = {}
_candidate_cache: dict[str, list[str]] = {}
_loading_started = False


def _load() -> None:
    global _morph, _english_words, _ru_freq
    try:
        import pymorphy3
        from spellchecker import SpellChecker

        morph = pymorphy3.MorphAnalyzer()
        english = SpellChecker(language="en")
        russian = SpellChecker(language="ru")
        with _lock:
            _morph = morph
            _english_words = english
            _ru_freq = russian.word_frequency.dictionary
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


def set_custom_words(words) -> None:
    """Words from the user dictionary that must never be flagged."""
    global _custom_words
    _custom_words = {str(w).strip().lower() for w in (words or []) if str(w).strip()}
    _verdict_cache.clear()
    _candidate_cache.clear()


def _is_known_ru(word: str) -> bool:
    parts = [part for part in re.split(r"[-'’]", word) if part]
    if not parts:
        return True
    for part in parts:
        if not _morph.parse(part)[0].is_known:
            return False
    return True


def is_known(word: str) -> bool:
    """True when the word is known by the dictionary or the user word list."""
    lowered = word.lower()
    if lowered in _custom_words:
        return True

    cached = _verdict_cache.get(lowered)
    if cached is not None:
        return cached

    if _RU_RE.fullmatch(lowered):
        known = _is_known_ru(lowered)
    else:
        known = lowered in _english_words

    _verdict_cache[lowered] = known
    return known


def suggest_candidates(word: str, limit: int = 4) -> list[str]:
    """Return known Russian words one edit away, most frequent first."""
    lowered = word.lower()
    cached = _candidate_cache.get(lowered)
    if cached is not None:
        return cached
    if not is_ready() or not _RU_RE.fullmatch(lowered) or len(lowered) < 3:
        return []

    found: set[str] = set()

    def add(candidate: str) -> None:
        if candidate and candidate != lowered and _morph.parse(candidate)[0].is_known:
            found.add(candidate)

    for index in range(len(lowered)):
        prefix, suffix = lowered[:index], lowered[index + 1:]
        for letter in _RU_ALPHABET:
            add(prefix + letter + suffix)
    for index in range(len(lowered) + 1):
        prefix, suffix = lowered[:index], lowered[index:]
        for letter in _RU_ALPHABET:
            add(prefix + letter + suffix)
    for index in range(len(lowered)):
        add(lowered[:index] + lowered[index + 1:])

    ranked = sorted(found, key=lambda candidate: (-_ru_freq.get(candidate, 0), candidate))[:limit]
    _candidate_cache[lowered] = ranked
    return ranked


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


def build_hint(text: str) -> str:
    """Build a prompt appendix listing suspicious words and their candidates.

    Returns an empty string when the text has no flagged words, so an already
    clean text does not pay for extra instructions.
    """
    if not text or not is_ready():
        return ""

    with_candidates: list[tuple[str, list[str]]] = []
    without_candidates: list[str] = []
    seen: set[str] = set()

    for start, end in misspelled_spans(text):
        word = text[start:end]
        key = word.lower()
        if key in seen:
            continue
        seen.add(key)

        candidates = suggest_candidates(word)
        if candidates and word[:1].isupper() and word[1:].islower():
            candidates = [candidate[:1].upper() + candidate[1:] for candidate in candidates]
        if candidates:
            with_candidates.append((word, candidates))
        else:
            without_candidates.append(word)

    if not with_candidates and not without_candidates:
        return ""

    lines: list[str] = []
    for word, candidates in with_candidates[:12]:
        lines.append(f"- «{word}» — возможные варианты: {', '.join(candidates)}")
    if without_candidates:
        quoted = ", ".join(f"«{word}»" for word in without_candidates[:12])
        lines.append(
            f"- {quoted} — вариантов нет; похоже на имена собственные, бренды "
            "или термины, их не меняй"
        )

    return (
        "\n\nПроверка орфографии нашла в тексте слова, которых нет в словаре:\n"
        + "\n".join(lines)
        + "\nДля слов с вариантами выбери подходящий по смыслу и исправь. "
        "Слова без вариантов не трогай, если это не очевидная опечатка."
    )
