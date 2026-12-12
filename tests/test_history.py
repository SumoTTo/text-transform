"""Settings storage (DPAPI) and history file format."""

from __future__ import annotations

from support import check
from text_transform import config
from text_transform.history import History


def run() -> None:
    secret = "MWE1MWVmZjItZjUyNi00ZGUyLTlkZmYtZTIyMzQ1Njc4OTAw"
    cfg = config.load()
    cfg["auth_key"] = secret
    cfg["model"] = "GigaChat-3-Pro"
    cfg["normalize_dashes"] = True
    config.save(cfg)

    raw = config.CONFIG_FILE.read_text(encoding="utf-8")
    check("key is not stored in plain text", secret not in raw)
    check("key blob is marked", "dpapi:" in raw)

    reloaded = config.load()
    check("key decrypts back", reloaded["auth_key"] == secret, reloaded["auth_key"][:8])
    check("model persisted", reloaded["model"] == "GigaChat-3-Pro")
    check("dash flag persisted", reloaded["normalize_dashes"] is True)

    history = History()
    history.clear()
    history.add("исходник", "результат", "GigaChat-3-Pro", "fix")
    history.add("source", "result", "GigaChat-3-Pro", "translate")

    stored = History()
    entries = stored.all()
    check("history keeps both entries", len(entries) == 2, len(entries))
    check("history keeps kind", {e.get("kind") for e in entries} == {"fix", "translate"})
    check("history keeps model", entries[0].get("model") == "GigaChat-3-Pro")

    stored.clear()
    check("history cleared", History().all() == [])
