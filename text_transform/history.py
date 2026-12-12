"""Persistent history of corrections."""

from __future__ import annotations

import json
from datetime import datetime

from . import config

MAX_ENTRIES = 200


class History:
    def __init__(self) -> None:
        self._entries: list[dict] = []
        self._load()

    def _load(self) -> None:
        try:
            if config.HISTORY_FILE.exists():
                data = json.loads(config.HISTORY_FILE.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self._entries = [e for e in data if isinstance(e, dict)][:MAX_ENTRIES]
        except Exception:
            self._entries = []

    def _save(self) -> None:
        try:
            config.ensure_dirs()
            config.HISTORY_FILE.write_text(
                json.dumps(self._entries, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    def add(self, source: str, result: str, model: str, kind: str = "fix") -> dict:
        entry = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "kind": kind,
            "source": source,
            "result": result,
            "model": model,
        }
        self._entries.insert(0, entry)
        self._entries = self._entries[:MAX_ENTRIES]
        self._save()
        return entry

    def all(self) -> list[dict]:
        return list(self._entries)

    def clear(self) -> None:
        self._entries = []
        self._save()
