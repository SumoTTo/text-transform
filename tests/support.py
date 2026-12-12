"""Tiny assertion helper shared by the test modules."""

from __future__ import annotations

_results: list[str] = []


def check(name: str, condition: bool, detail: object = "") -> None:
    if condition:
        print(f"OK   {name}")
    else:
        _results.append(name)
        print(f"FAIL {name}  {detail}")


def take() -> list[str]:
    """Return the failures collected since the previous call."""
    global _results
    collected, _results = _results, []
    return collected
