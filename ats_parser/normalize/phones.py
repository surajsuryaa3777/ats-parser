"""Phone extraction and E.164 normalization (via ``phonenumbers``).

Example:
    >>> from ats_parser.normalize.phones import normalize_phone
    >>> normalize_phone("+971 50 123 4567")
    '+971501234567'
"""

from __future__ import annotations

import re

import phonenumbers

from ats_parser.resources import load_resources

_CANDIDATE = re.compile(r"(?:\+|00)?\(?\d[\d\s().\-]{6,}\d")


def normalize_phone(text: str | None) -> str | None:
    """Normalize a phone number to E.164; returns ``None`` if invalid.

    Example: ``normalize_phone("(415) 555-0132") == "+14155550132"``.
    """
    if not text:
        return None
    raw = text.strip()
    if raw.startswith("00"):
        raw = "+" + raw[2:]
    cfg = load_resources().phones
    regions = [None] if raw.startswith("+") else cfg.fallback_regions
    for region in regions:
        try:
            num = phonenumbers.parse(raw, region)
        except phonenumbers.NumberParseException:
            continue
        if phonenumbers.is_possible_number(num):
            return str(phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164))
    return None


def find_phone(text: str) -> str | None:
    """Find the first plausible phone number in free text, normalized to E.164.

    Dates and year ranges are not mistaken for phones.
    Example: ``find_phone("Tel: +966 55 123 4567 | Riyadh") == "+966551234567"``.
    """
    for m in _CANDIDATE.finditer(text):
        cand = m.group(0)
        digits = re.sub(r"\D", "", cand)
        if len(digits) < 8 or re.fullmatch(r"(19|20)\d{2}\s*-\s*(19|20)\d{2}", cand.strip()):
            continue
        norm = normalize_phone(cand)
        if norm:
            return norm
    return None
