"""Typed access to ``data/headings.yaml`` (headings, date formats, fonts, lexicons).

Example:
    >>> from ats_parser.resources import load_resources
    >>> "experience" in load_resources().sections
    True
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from ats_parser.config import DATA_DIR


class DateConfig(BaseModel):
    """Date parsing configuration."""

    present_tokens: list[str]
    range_separators: list[str]
    months: dict[str, int]
    formats: dict[str, str]


class PhoneConfig(BaseModel):
    """Phone parsing configuration."""

    default_region: str
    fallback_regions: list[str]


class FontConfig(BaseModel):
    """Allowed fonts and PDF substitute aliases."""

    allowed: list[str]
    aliases: dict[str, str] = Field(default_factory=dict)


class Lexicon(BaseModel):
    """Keyword lists used by heuristics."""

    job_title_keywords: list[str]
    company_suffixes: list[str]
    degree_keywords: list[str]
    rating_markers: list[str]
    institution_keywords: list[str]
    contact_labels: list[str]
    geo: dict[str, list[str]]

    def geo_terms(self) -> frozenset[str]:
        """All geo terms, casefolded.

        Example: ``"dubai" in load_resources().lexicon.geo_terms()``.
        """
        return frozenset(t.casefold() for terms in self.geo.values() for t in terms)


class Resources(BaseModel):
    """Everything loaded from ``headings.yaml``."""

    sections: dict[str, list[str]]
    nonstandard_examples: list[str]
    dates: DateConfig
    phones: PhoneConfig
    fonts: FontConfig
    lexicon: Lexicon

    def heading_lookup(self) -> dict[str, str]:
        """Map every heading synonym (casefolded) to its canonical section.

        Example: ``load_resources().heading_lookup()["work history"] == "experience"``.
        """
        return {syn.casefold(): canon for canon, syns in self.sections.items() for syn in syns}

    def format_patterns(self) -> dict[str, re.Pattern[str]]:
        """Compiled date-format family regexes, keyed by stable id.

        Example: ``"mm_slash_yyyy" in load_resources().format_patterns()``.
        """
        return {k: re.compile(v) for k, v in sorted(self.dates.formats.items())}


@lru_cache(maxsize=4)
def load_resources(path: Path | None = None) -> Resources:
    """Load and validate ``headings.yaml`` (cached).

    Example: ``load_resources().fonts.allowed[0] == "Arial"``.
    """
    target = path or (DATA_DIR / "headings.yaml")
    with target.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return Resources.model_validate(raw)
