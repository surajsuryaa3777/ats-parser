"""Export profiles (``data/profiles/*.yaml``), validated against the ATS-safe rules.

Example:
    >>> from ats_parser.export.profiles import load_profile
    >>> load_profile("workday").font
    'Arial'
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

import yaml
from pydantic import BaseModel, model_validator

from ats_parser.config import get_settings
from ats_parser.normalize.headings import canonical_heading
from ats_parser.resources import load_resources

SectionName = Literal["summary", "experience", "education", "skills", "certifications", "languages"]


class Profile(BaseModel):
    """One platform export profile. Construction fails if it breaks an ATS-safe rule."""

    id: str
    display_name: str
    font: str
    font_size_body: float
    font_size_name: float
    margins_in: float
    columns: Literal[1]
    tables: Literal[False]
    images: Literal[False]
    text_boxes: Literal[False]
    header_footer_content: Literal[False]
    heading_case: Literal["upper", "title"]
    date_format: Literal["mon", "month", "slash"]
    contact_layout: Literal["single_line", "stacked"]
    contact_separator: str
    bullet_style: str
    max_pages: int
    section_order: list[SectionName]
    headings: dict[SectionName, str]

    @model_validator(mode="after")
    def _check(self) -> Profile:
        res = load_resources()
        if self.font not in res.fonts.allowed:
            raise ValueError(f"font {self.font!r} not in allowed fonts {res.fonts.allowed}")
        for section, label in self.headings.items():
            if canonical_heading(label) != section:
                raise ValueError(f"heading {label!r} does not map to {section!r} in headings.yaml")
        if self.max_pages > 2:
            raise ValueError("max_pages must be <= 2")
        if self.margins_in < 0.7:
            raise ValueError("margins below 0.7in push text into header/footer zones")
        return self

    def heading(self, section: SectionName) -> str:
        """Rendered heading text. Example: ``load_profile("workday").heading("skills")``."""
        label = self.headings[section]
        return label.upper() if self.heading_case == "upper" else label


def profile_ids() -> list[str]:
    """Available profile ids. Example: ``"bayt" in profile_ids()``."""
    return sorted(p.stem for p in (get_settings().data_dir / "profiles").glob("*.yaml"))


@lru_cache(maxsize=16)
def load_profile(profile_id: str) -> Profile:
    """Load and validate a profile. Example: ``load_profile("taleo").date_format == "slash"``."""
    path = get_settings().data_dir / "profiles" / f"{profile_id}.yaml"
    if not path.exists():
        raise KeyError(f"unknown profile {profile_id!r}; known: {profile_ids()}")
    with path.open(encoding="utf-8") as fh:
        return Profile.model_validate(yaml.safe_load(fh))
