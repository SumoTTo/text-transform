"""Run every check: python tests\\run_all.py"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Keep the tests away from the real settings, history and log.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="text-transform-tests-")

import support  # noqa: E402
import test_clipboard  # noqa: E402
import test_history  # noqa: E402
import test_markdown  # noqa: E402
import test_spellcheck  # noqa: E402
import test_ui  # noqa: E402

MODULES = (test_markdown, test_clipboard, test_history, test_spellcheck, test_ui)


def main() -> int:
    total: list[str] = []
    for module in MODULES:
        print(f"\n=== {module.__name__.replace('_', ' ')} ===")
        try:
            module.run()
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL {module.__name__} crashed: {exc}")
            total.append(f"{module.__name__}: {exc}")
        total.extend(support.take())

    print("\n" + ("FAILURES: " + ", ".join(total) if total else "ALL CHECKS PASSED"))
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main())
