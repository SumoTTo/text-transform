"""Build a CA bundle that trusts both public roots and the Russian Trusted Root CA."""

from __future__ import annotations

from . import config

RUSSIAN_ROOT = config.resource_path("assets", "russian_trusted_root_ca.pem")


def ensure_ca_bundle() -> str:
    """Return a path to a PEM bundle with certifi roots plus the Russian root CA."""
    target = config.CA_BUNDLE_FILE
    try:
        if target.exists() and target.stat().st_size > 1000:
            return str(target)
    except OSError:
        pass

    parts: list[str] = []
    try:
        import certifi

        parts.append(open(certifi.where(), "r", encoding="utf-8").read())
    except Exception:
        pass

    if RUSSIAN_ROOT.exists():
        parts.append(RUSSIAN_ROOT.read_text(encoding="utf-8"))

    if not parts:
        return ""

    config.ensure_dirs()
    target.write_text("\n".join(parts), encoding="utf-8")
    return str(target)
