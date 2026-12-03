"""ATS formatting linter: rules L001-L012, each with a stable ``rule_id``.

| id   | checks                                                              |
|------|---------------------------------------------------------------------|
| L001 | tables                                                              |
| L002 | multi-column layout                                                 |
| L003 | contact details in header/footer                                    |
| L004 | images / icons in content                                           |
| L005 | non-standard section heading (``data/headings.yaml``)              |
| L006 | inconsistent date formats                                           |
| L007 | missing email or phone                                              |
| L008 | skill bars / ratings                                                |
| L009 | text baked into an image                                            |
| L010 | page count > 2                                                      |
| L011 | fonts outside the allowed list                                      |
| L012 | text boxes                                                          |

Example:
    >>> from ats_parser.ingest.base import IngestedDoc, Line, DocMeta
    >>> from ats_parser.linter.rules import lint_document
    >>> doc = IngestedDoc(path="x", kind="txt", lines=[Line(text="Jane Doe")],
    ...                   meta=DocMeta(tables=1))
    >>> lint_document(doc).rule_ids
    ['L001', 'L007']
"""

from __future__ import annotations

import re
from collections.abc import Callable

from ats_parser.ingest.base import ImageInfo, IngestedDoc, Line
from ats_parser.normalize.dates import date_format_families
from ats_parser.normalize.headings import canonical_heading, heading_key
from ats_parser.normalize.phones import find_phone
from ats_parser.normalize.text import fold
from ats_parser.parsers.heuristic import EMAIL_RE, segment
from ats_parser.resources import load_resources
from ats_parser.schema import LintReport, Violation
from ats_parser.schema.resume import Severity

RULES: dict[str, tuple[Severity, str]] = {
    "L001": ("error", "Tables found; many parsers read table cells out of order or skip them."),
    "L002": ("error", "Multi-column layout; parsers may interleave the columns."),
    "L003": ("error", "Contact details are in the page header/footer, which parsers often skip."),
    "L004": ("warning", "Images or icons in the content; parsers ignore them."),
    "L005": ("warning", "Non-standard section heading; parsers may not map it to a section."),
    "L006": ("warning", "Inconsistent date formats."),
    "L007": ("error", "Missing email or phone number."),
    "L008": ("warning", "Skill bars or ratings; parsers cannot read graphical proficiency."),
    "L009": ("error", "Text baked into an image; parsers cannot read it."),
    "L010": ("warning", "More than 2 pages."),
    "L011": ("warning", "Fonts outside the ATS-safe list."),
    "L012": ("error", "Text boxes; many parsers skip their content."),
}

_RATING_TEXT = re.compile(r"\(\s*\d{1,2}\s*/\s*(5|10)\s*\)|\b\d{1,2}\s*/\s*(5|10)\b|\b\d{2,3}\s*%")
_BAR_MAX_H_IN = 0.2
_BAR_MIN_RATIO = 4.0


def _v(rule_id: str, location: str, detail: str = "") -> Violation:
    sev, msg = RULES[rule_id]
    return Violation(
        rule_id=rule_id,
        severity=sev,
        message=f"{msg}{' ' + detail if detail else ''}",
        location=location,
    )


def _is_bar(img: ImageInfo) -> bool:
    return (
        img.height_in <= _BAR_MAX_H_IN
        and img.height_in > 0
        and img.width_in / img.height_in >= _BAR_MIN_RATIO
        and not img.text_like
    )


def r_tables(doc: IngestedDoc) -> list[Violation]:
    """L001. Example: ``r_tables(doc_with_table)[0].rule_id == "L001"``."""
    n = doc.meta.tables
    return [_v("L001", "document", f"({n} table{'s' if n != 1 else ''})")] if n else []


def r_columns(doc: IngestedDoc) -> list[Violation]:
    """L002. Example: ``r_columns(two_col_doc)[0].location == "layout"``."""
    c = doc.meta.columns
    return [_v("L002", "layout", f"({c} columns)")] if c > 1 else []


def r_header_contact(doc: IngestedDoc) -> list[Violation]:
    """L003: email or phone appears in the header or footer."""
    out = []
    for where, text in (("header", doc.meta.header_text), ("footer", doc.meta.footer_text)):
        if text and (EMAIL_RE.search(text) or find_phone(text)):
            out.append(_v("L003", where))
    return out


def r_images(doc: IngestedDoc) -> list[Violation]:
    """L004: images that are neither text-images (L009) nor rating bars (L008)."""
    imgs = [i for i in doc.meta.images if not i.text_like and not _is_bar(i)]
    if not imgs:
        return []
    pages = sorted({i.page for i in imgs})
    return [_v("L004", f"page {','.join(map(str, pages))}", f"({len(imgs)} image(s))")]


def _heading_candidates(doc: IngestedDoc) -> list[tuple[int, Line]]:
    res = load_resources()
    examples = {fold(x) for x in res.nonstandard_examples}
    out = []
    lines = doc.parse_lines()
    for idx, ln in enumerate(lines):
        if idx == 0 or ln.bullet or ln.region != "body":
            continue
        text = ln.text.strip()
        key = heading_key(text)
        if key in examples:
            out.append((idx, ln))
            continue
        words = text.rstrip(":").split()
        if not 1 <= len(words) <= 5 or any(c.isdigit() for c in text) or "@" in text:
            continue
        if not re.fullmatch(r"[A-Za-z&' /:\-]+", text):
            continue
        styled = (ln.style or "").lower().startswith("heading")
        caps = ln.is_caps and len(key) > 4
        colon = text.endswith(":") and len(words) <= 4
        if (styled or caps or colon) and idx + 1 < len(lines):
            out.append((idx, ln))
    return out


def r_headings(doc: IngestedDoc) -> list[Violation]:
    """L005: heading-like lines that do not map to a canonical section."""
    out = []
    for idx, ln in _heading_candidates(doc):
        if canonical_heading(ln.text) is None:
            out.append(_v("L005", f"line {idx + 1}", f"('{ln.text}')"))
    return out


def r_dates(doc: IngestedDoc) -> list[Violation]:
    """L006: more than one date-format family in the document."""
    fams = date_format_families(doc.text)
    return [_v("L006", "document", f"({', '.join(fams)})")] if len(fams) > 1 else []


def r_contact(doc: IngestedDoc) -> list[Violation]:
    """L007: no email or no phone anywhere (header/footer included; L003 covers placement)."""
    full = "\n".join(ln.text for ln in doc.lines)
    missing = []
    if not EMAIL_RE.search(full):
        missing.append("email")
    if not any(find_phone(EMAIL_RE.sub(" ", ln.text)) for ln in doc.lines):
        missing.append("phone")
    return [_v("L007", "contact", f"(missing {' and '.join(missing)})")] if missing else []


def r_ratings(doc: IngestedDoc) -> list[Violation]:
    """L008: rating glyphs, x/5 scores or percentages in skills, or bar-shaped images."""
    markers = load_resources().lexicon.rating_markers
    out: list[Violation] = []
    sec = segment(doc.parse_lines())
    skills_lines = {id(x) for x in sec.by_name.get("skills", [])}
    for idx, ln in enumerate(doc.parse_lines()):
        glyphs = sum(ln.text.count(m) for m in markers)
        scored = id(ln) in skills_lines and _RATING_TEXT.search(ln.text)
        if glyphs >= 3 or scored:
            out.append(_v("L008", f"line {idx + 1}"))
            break
    bars = [i for i in doc.meta.images if _is_bar(i)]
    if not out and (bars or doc.meta.shapes >= 3):
        out.append(_v("L008", "graphics", f"({len(bars) + doc.meta.shapes} bar graphic(s))"))
    return out


def r_text_images(doc: IngestedDoc) -> list[Violation]:
    """L009: images whose pixels look like rendered text."""
    imgs = [i for i in doc.meta.images if i.text_like]
    if not imgs:
        return []
    return [_v("L009", f"page {','.join(map(str, sorted({i.page for i in imgs})))}")]


def r_pages(doc: IngestedDoc) -> list[Violation]:
    """L010: page count above 2."""
    n = doc.meta.page_count
    return [_v("L010", "document", f"({n} pages)")] if n > 2 else []


def normalize_font(name: str) -> str:
    """Map a font name (incl. PDF substitutes) to its canonical family.

    Example: ``normalize_font("Liberation Sans") == "Arial"``.
    """
    fonts = load_resources().fonts
    key = name.strip().casefold()
    if key in fonts.aliases:
        return fonts.aliases[key]
    for allowed in fonts.allowed:
        if key == allowed.casefold() or key.replace(" ", "") == allowed.casefold().replace(" ", ""):
            return allowed
    return name


def r_fonts(doc: IngestedDoc) -> list[Violation]:
    """L011: any font outside the allowed set (symbol fonts for bullets are ignored)."""
    allowed = set(load_resources().fonts.allowed) | {"Symbol"}
    bad = sorted({normalize_font(f) for f in doc.meta.fonts} - allowed)
    return [_v("L011", "fonts", f"({', '.join(bad)})")] if bad else []


def r_textboxes(doc: IngestedDoc) -> list[Violation]:
    """L012: text boxes present."""
    n = doc.meta.text_boxes
    return [_v("L012", "document", f"({n} text box(es))")] if n else []


ALL_RULES: list[Callable[[IngestedDoc], list[Violation]]] = [
    r_tables,
    r_columns,
    r_header_contact,
    r_images,
    r_headings,
    r_dates,
    r_contact,
    r_ratings,
    r_text_images,
    r_pages,
    r_fonts,
    r_textboxes,
]


def lint_document(doc: IngestedDoc) -> LintReport:
    """Run all rules; violations are sorted by rule id then location (deterministic).

    Example: ``lint_document(load_document(Path("cv.docx"))).rule_ids``.
    """
    found: list[Violation] = []
    for rule in ALL_RULES:
        found.extend(rule(doc))
    found.sort(key=lambda v: (v.rule_id, v.location, v.message))
    return LintReport(violations=found)
