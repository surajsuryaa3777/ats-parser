"""Normalizer tests."""

import pytest

from ats_parser.normalize import canonical_heading, normalize_name, normalize_phone, parse_date
from ats_parser.normalize.dates import date_format_families, find_range
from ats_parser.normalize.phones import find_phone
from ats_parser.normalize.text import clean_line, norm_key, strip_bullet


@pytest.mark.parametrize(
    ("raw", "iso"),
    [
        ("Jan 2020", "2020-01"),
        ("September 2019", "2019-09"),
        ("Sept. 2019", "2019-09"),
        ("03/2018", "2018-03"),
        ("2021-11", "2021-11"),
        ("2016", "2016-01"),
        ("Present", None),
        ("garbage", None),
    ],
)
def test_parse_date(raw: str, iso: str | None) -> None:
    assert parse_date(raw) == iso


def test_find_range_variants() -> None:
    r = find_range("Engineer | Acme | 01/2020 - Present")
    assert r is not None and (r.start, r.end, r.is_present) == ("2020-01", None, True)
    r = find_range("Analyst, May 2016 to December 2019")
    assert r is not None and (r.start, r.end) == ("2016-05", "2019-12")
    r = find_range("London | 2019-09 – 2021-03")
    assert r is not None and (r.start, r.end) == ("2019-09", "2021-03")
    assert find_range("No dates here") is None


def test_date_format_families() -> None:
    assert date_format_families("Jan 2020 - 03/2021") == ["mm_slash_yyyy", "month_name_year"]
    assert date_format_families("Jan 2020 - Mar 2021") == ["month_name_year"]


@pytest.mark.parametrize(
    ("raw", "e164"),
    [
        ("+971 50 123 4567", "+971501234567"),
        ("(512) 555-0142", "+15125550142"),
        ("00966 55 123 4567", "+966551234567"),
        ("+44 20 7946 0958", "+442079460958"),
    ],
)
def test_normalize_phone(raw: str, e164: str) -> None:
    assert normalize_phone(raw) == e164


def test_find_phone_ignores_year_ranges() -> None:
    assert find_phone("2018 - 2020") is None
    assert find_phone("Tel: +965 6612 3456 | Salmiya") == "+96566123456"


def test_names() -> None:
    assert normalize_name("OMAR BIN KHALID AL-MANSOORI") == "Omar bin Khalid Al-Mansoori"
    assert normalize_name("james o'connor") == "James O'Connor"
    assert normalize_name("Chen Wei") == "Chen Wei"


def test_headings() -> None:
    assert canonical_heading("PROFESSIONAL EXPERIENCE") == "experience"
    assert canonical_heading("Academic Background:") == "education"
    assert canonical_heading("My Journey") is None


def test_text_helpers() -> None:
    assert clean_line("a  –  b") == "a - b"
    assert norm_key("Acme, Inc.") == "acme inc"
    assert strip_bullet("• Led team") == ("Led team", True)
    assert strip_bullet("Al-Harbi") == ("Al-Harbi", False)
