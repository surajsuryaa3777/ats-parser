"""Date normalization to ``YYYY-MM`` (``None`` = present).

Example:
    >>> from ats_parser.normalize.dates import parse_date, parse_range
    >>> parse_date("Sept. 2019")
    '2019-09'
    >>> parse_range("03/2018 - Present")
    ('2018-03', None)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ats_parser.normalize.text import clean_line
from ats_parser.resources import load_resources

PRESENT = "present"


@dataclass(frozen=True)
class DateRange:
    """A normalized date range. ``end=None`` with ``is_present`` means current."""

    start: str | None
    end: str | None
    is_present: bool
    span: tuple[int, int]


def _month_alt() -> str:
    months = sorted(load_resources().dates.months, key=len, reverse=True)
    return "|".join(re.escape(m) for m in months)


def _single_date_regex() -> str:
    m = _month_alt()
    return (
        rf"(?:(?:{m})\.?,?\s+\d{{4}}"  # Jan 2020, Sept. 2019
        r"|(?:0?[1-9]|1[0-2])[/.]\d{4}"  # 01/2020, 1.2020
        r"|\d{4}[-/.](?:0[1-9]|1[0-2])(?!\d)"  # 2020-01
        r"|(?<![\d/.-])\d{4}(?![\d/.-]))"  # 2020
    )


def _present_regex() -> str:
    toks = sorted(load_resources().dates.present_tokens, key=len, reverse=True)
    return "|".join(re.escape(t) for t in toks)


_DATE_RE: re.Pattern[str] | None = None
_RANGE_RE: re.Pattern[str] | None = None


def _regexes() -> tuple[re.Pattern[str], re.Pattern[str]]:
    global _DATE_RE, _RANGE_RE
    if _DATE_RE is None or _RANGE_RE is None:
        single = _single_date_regex()
        present = _present_regex()
        _DATE_RE = re.compile(single, re.IGNORECASE)
        _RANGE_RE = re.compile(
            rf"(?P<start>{single})\s*(?:-|to|until|till)\s*(?P<end>{single}|{present})",
            re.IGNORECASE,
        )
    return _DATE_RE, _RANGE_RE


def parse_date(text: str | None) -> str | None:
    """Normalize one date string to ``YYYY-MM``; year-only maps to ``YYYY-01``.

    Returns ``None`` for present tokens or unparseable input.
    Example: ``parse_date("January 2021") == "2021-01"``; ``parse_date("2020-11") == "2020-11"``.
    """
    if not text:
        return None
    t = clean_line(text).casefold().strip(" .,")
    res = load_resources()
    if t in res.dates.present_tokens:
        return None
    m = re.fullmatch(r"([a-z]+)\.?,?\s+(\d{4})", t)
    if m and m.group(1) in res.dates.months:
        return f"{int(m.group(2)):04d}-{res.dates.months[m.group(1)]:02d}"
    m = re.fullmatch(r"(\d{1,2})[/.](\d{4})", t)
    if m and 1 <= int(m.group(1)) <= 12:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})", t)
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{m.group(1)}-{int(m.group(2)):02d}"
    m = re.fullmatch(r"(\d{4})", t)
    if m and 1900 <= int(m.group(1)) <= 2100:
        return f"{m.group(1)}-01"
    return None


def is_present(text: str) -> bool:
    """True if text is a 'present' token. Example: ``is_present("Current")`` -> ``True``."""
    return clean_line(text).casefold().strip(" .") in load_resources().dates.present_tokens


def find_range(text: str) -> DateRange | None:
    """Find the first date range in a line.

    Example: ``find_range("Engineer, Acme | Jan 2019 – Mar 2021").start == "2019-01"``.
    """
    _, range_re = _regexes()
    line = clean_line(text)
    m = range_re.search(line)
    if not m:
        return None
    end_txt = m.group("end")
    present = is_present(end_txt)
    return DateRange(
        start=parse_date(m.group("start")),
        end=None if present else parse_date(end_txt),
        is_present=present,
        span=m.span(),
    )


def find_dates(text: str) -> list[str]:
    """All single dates in a line, normalized, in order.

    Example: ``find_dates("Graduated June 2016") == ["2016-06"]``.
    """
    date_re, _ = _regexes()
    out: list[str] = []
    for m in date_re.finditer(clean_line(text)):
        d = parse_date(m.group(0))
        if d:
            out.append(d)
    return out


def strip_dates(text: str) -> str:
    """Remove date ranges and dates from a line.

    Example: ``strip_dates("Acme | 2019 - 2020").strip(" |") == "Acme"``.
    """
    date_re, range_re = _regexes()
    line = range_re.sub(" ", clean_line(text))
    line = date_re.sub(" ", line)
    return clean_line(line)


def date_format_families(text: str) -> list[str]:
    """Return the sorted set of date-format family ids used in ``text`` (for L006).

    Example: ``date_format_families("Jan 2020 - 03/2021") == ["mm_slash_yyyy", "month_name_year"]``.
    """
    found = {k for k, pat in load_resources().format_patterns().items() if pat.search(text)}
    return sorted(found)
