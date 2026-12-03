"""Generic text normalization helpers.

Example:
    >>> from ats_parser.normalize.text import norm_key
    >>> norm_key("  Acme, Inc. ")
    'acme inc'
"""

from __future__ import annotations

import re
import unicodedata

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s+]", re.UNICODE)
_DASHES = str.maketrans(
    {"\u2013": "-", "\u2014": "-", "\u2012": "-", "\u2212": "-", "\u00a0": " ", "\t": " "}
)
_PUA = re.compile("[\ue000-\uf8ff\u200b-\u200f\ufeff]")


def clean_line(text: str) -> str:
    """Collapse whitespace, unify dashes/nbsp and strip.

    Example: ``clean_line("a\\u00a0 \\u2013  b") == "a - b"``.
    """
    return _WS.sub(" ", _PUA.sub("", text.translate(_DASHES))).strip()


def fold(text: str) -> str:
    """Casefold and strip diacritics. Example: ``fold("Zoë") == "zoe"``."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def norm_key(text: str | None) -> str:
    """Comparison key: folded, punctuation removed, whitespace collapsed.

    Example: ``norm_key("Al-Harbi,  Ahmed") == "al harbi ahmed"``.
    """
    if not text:
        return ""
    return _WS.sub(" ", _PUNCT.sub(" ", fold(text))).strip()


BULLET_CHARS = "\u2022\u25aa\u25e6\u25cf\u25a0\u2023\u2043\u2219\u00b7*-\u2013\u2014>"
_BULLET = re.compile("^[\ue000-\uf8ff" + re.escape(BULLET_CHARS) + "]\\s*")


def strip_bullet(text: str) -> tuple[str, bool]:
    """Remove a leading bullet glyph; return ``(text, had_bullet)``.

    Example: ``strip_bullet("\u2022 Led team") == ("Led team", True)``.
    """
    m = _BULLET.match(text.lstrip())
    if m:
        return text.lstrip()[m.end() :].strip(), True
    return text, False
