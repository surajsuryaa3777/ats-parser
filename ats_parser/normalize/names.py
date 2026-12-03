"""Person-name normalization.

Example:
    >>> from ats_parser.normalize.names import normalize_name
    >>> normalize_name("  MOHAMMED  bin  RASHID ")
    'Mohammed bin Rashid'
"""

from __future__ import annotations

from ats_parser.normalize.text import clean_line

_LOWER_PARTICLES = {"bin", "bint", "ibn", "al", "el", "de", "van", "von", "da", "di", "abu", "der"}


def _cap(token: str) -> str:
    if "-" in token:
        return "-".join(_cap(t) for t in token.split("-"))
    if "'" in token:
        head, _, tail = token.partition("'")
        return _cap(head) + "'" + _cap(tail) if tail else _cap(head) + "'"
    return token[:1].upper() + token[1:].lower()


def normalize_name(text: str | None) -> str | None:
    """Collapse whitespace and fix casing only when the name is all-upper or all-lower.

    Particles (bin, al, van...) stay lowercase unless first. Mixed-case input is kept.
    Example: ``normalize_name("AL-HARBI, AHMED")`` -> ``"Al-Harbi, Ahmed"``.
    """
    if not text:
        return None
    name = clean_line(text)
    if not name:
        return None
    if name.isupper() or name.islower():
        parts = name.split(" ")
        out = []
        for i, p in enumerate(parts):
            out.append(p.lower() if i > 0 and p.lower() in _LOWER_PARTICLES else _cap(p))
        name = " ".join(out)
    return name
