"""Application configuration and filesystem paths."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "TextTransform"
APP_TITLE = "TextTransform"

CONFIG_DIR = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
CONFIG_FILE = CONFIG_DIR / "config.json"
HISTORY_FILE = CONFIG_DIR / "history.json"
LOG_FILE = CONFIG_DIR / "texttransform.log"
ICON_FILE = CONFIG_DIR / "icon.png"
CA_BUNDLE_FILE = CONFIG_DIR / "ca-bundle.pem"

SCOPES = ("GIGACHAT_API_PERS", "GIGACHAT_API_B2B", "GIGACHAT_API_CORP")

FALLBACK_MODELS = [
    "GigaChat-2",
    "GigaChat-2-Pro",
    "GigaChat-2-Max",
    "GigaChat-3-Lightning",
    "GigaChat-3-Pro",
    "GigaChat-3-Ultra",
]

DEFAULT_SYSTEM_PROMPT = (
    "Ты — внимательный редактор-корректор. Исправь в тексте пользователя "
    "орфографию, пунктуацию, грамматику, согласование и опечатки. "
    "Не меняй смысл, факты, стиль автора и структуру текста, ничего не добавляй от себя. "
    "Если во входном тексте есть разметка Markdown (заголовки, списки, жирный/курсивный шрифт, "
    "таблицы, ссылки), сохрани её в том же виде. "
    "Если текст уже написан правильно, верни его без изменений. "
    "Верни только исправленный текст: без пояснений, комментариев, вступлений и заключений."
)

DEFAULT_TRANSLATE_PROMPT = (
    "Ты — профессиональный переводчик. Переведи текст пользователя с русского языка на английский. "
    "Передавай смысл точно: ничего не добавляй, не опускай и не приукрашивай. "
    "Сохраняй тон, стиль и структуру текста. "
    "Если во входном тексте есть разметка Markdown (заголовки, списки, жирный/курсивный шрифт, "
    "таблицы, ссылки), сохрани её в том же виде. "
    "Имена собственные, названия компаний и аббревиатуры оставляй как есть, "
    "если у них нет общепринятого английского написания. "
    "Верни только перевод: без пояснений, комментариев, исходного текста и кавычек вокруг него."
)

DEFAULTS = {
    "auth_key": "",
    "scope": "GIGACHAT_API_PERS",
    "model": "GigaChat-2",
    "available_models": [],
    "system_prompt": DEFAULT_SYSTEM_PROMPT,
    "translate_prompt": DEFAULT_TRANSLATE_PROMPT,
    "keep_formatting": True,
    "highlight_changes": True,
    "normalize_dashes": True,
    "spellcheck": True,
    "custom_words": [],
    "temperature": 0.0,
    "window_geometry": "",
}


def ensure_dirs() -> None:
    """Create the folder with settings and history."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def load() -> dict:
    ensure_dirs()
    cfg = dict(DEFAULTS)
    try:
        if CONFIG_FILE.exists():
            stored = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                cfg.update({k: v for k, v in stored.items() if k in DEFAULTS})
    except Exception:
        pass

    try:
        from .secrets_store import unprotect

        cfg["auth_key"] = unprotect(cfg.get("auth_key") or "")
    except Exception:
        cfg["auth_key"] = ""
    return cfg


def save(cfg: dict) -> None:
    ensure_dirs()
    payload = {k: cfg.get(k, v) for k, v in DEFAULTS.items()}
    try:
        from .secrets_store import protect

        payload["auth_key"] = protect(payload.get("auth_key") or "")
    except Exception:
        payload["auth_key"] = ""
    CONFIG_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def resource_path(*parts: str) -> Path:
    """Resolve an asset bundled inside the package."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath(*parts)
