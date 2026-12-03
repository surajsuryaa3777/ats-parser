"""Section-heading normalization against ``data/headings.yaml``.

Example:
    >>> from ats_parser.normalize.headings import canonical_heading
    >>> canonical_heading("PROFESSIONAL EXPERIENCE:")
    'experience'
"""

from __future__ import annotations

import re

from ats_parser.normalize.text import clean_line, fold
from ats_parser.resources import load_resources


def heading_key(text: str) -> str:
    """Folded heading text without trailing colon/punctuation.

    Example: ``heading_key("Work History :") == "work history"``.
    """
    t = fold(clean_line(text)).replace("&", "and")
    t = re.sub(r"[:\-–|•]+$", "", t).strip()
    return re.sub(r"\s+", " ", t)


def canonical_heading(text: str) -> str | None:
    """Return the canonical section for a heading line, or ``None``.

    Example: ``canonical_heading("Core Competencies") == "skills"``.
    """
    return load_resources().heading_lookup().get(heading_key(text))
