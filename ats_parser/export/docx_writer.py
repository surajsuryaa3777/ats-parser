"""ATS-safe DOCX writer driven by an export profile.

Enforced by construction: one column, no tables, no images, no text boxes, nothing in
headers/footers, one allowed font, standard headings. The writer only re-lays-out the
content it is given; it never adds or rewrites resume content.

Example:
    >>> from ats_parser.export.docx_writer import write_docx  # doctest: +SKIP
    >>> write_docx(resume, load_profile("workday"), Path("out/cv.docx"))  # doctest: +SKIP
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import docx
import phonenumbers
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from ats_parser.export.profiles import Profile, SectionName
from ats_parser.schema import Resume

FIXED_TIME = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_MONTH = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


def format_date(iso: str | None, style: str) -> str:
    """Render ``YYYY-MM`` in a profile date style; ``None`` renders as ``Present``.

    Example: ``format_date("2020-03", "slash") == "03/2020"``.
    """
    if iso is None:
        return "Present"
    y, m = iso.split("-")
    i = int(m) - 1
    if style == "mon":
        return f"{_MON[i]} {y}"
    if style == "month":
        return f"{_MONTH[i]} {y}"
    return f"{m}/{y}"


def format_phone(value: str | None) -> str:
    """E.164 to international display. Example: ``format_phone("+96566123456")``."""
    if not value:
        return ""
    try:
        num = phonenumbers.parse(value, None)
    except phonenumbers.NumberParseException:
        return value
    return str(phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.INTERNATIONAL))


def _setup(profile: Profile) -> DocxDocument:
    d = docx.Document()
    normal = d.styles["Normal"]
    normal.font.name = profile.font
    normal.font.size = Pt(profile.font_size_body)
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is not None:
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rfonts.set(qn(attr), profile.font)
    # Force every style the writer uses onto the profile font.
    for name in ("List Bullet",):
        st = d.styles[name]
        st.font.name = profile.font
    for sec in d.sections:
        m = Inches(profile.margins_in)
        sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = m
    cp = d.core_properties
    cp.created = cp.modified = cp.last_printed = FIXED_TIME
    cp.author = cp.last_modified_by = "ats-parser"
    cp.revision = 1
    return d


def _para(
    d: DocxDocument, text: str, profile: Profile, bold: bool = False, size: float | None = None
) -> None:
    p = d.add_paragraph()
    run = p.add_run(text)
    run.bold = bold
    run.font.name = profile.font
    if size:
        run.font.size = Pt(size)
    p.paragraph_format.space_after = Pt(2)


def _bullet(d: DocxDocument, text: str, profile: Profile) -> None:
    p = d.add_paragraph(style=profile.bullet_style)
    p.add_run(text).font.name = profile.font


def _section(d: DocxDocument, r: Resume, section: SectionName, profile: Profile) -> None:
    head = profile.heading(section)
    df = profile.date_format
    if section == "summary" and r.summary:
        _para(d, head, profile, bold=True, size=profile.font_size_body + 1.5)
        _para(d, r.summary, profile)
    elif section == "experience" and r.work:
        _para(d, head, profile, bold=True, size=profile.font_size_body + 1.5)
        for w in r.work:
            _para(d, w.title or "", profile, bold=True)
            _para(d, ", ".join(x for x in [w.company, w.location] if x), profile)
            if w.start_iso or w.end_iso:
                _para(d, f"{format_date(w.start_iso, df)} - {format_date(w.end_iso, df)}", profile)
            for b in w.bullets:
                _bullet(d, b, profile)
    elif section == "education" and r.education:
        _para(d, head, profile, bold=True, size=profile.font_size_body + 1.5)
        for e in r.education:
            _para(d, e.degree or "", profile, bold=True)
            _para(d, ", ".join(x for x in [e.institution, e.location] if x), profile)
            if e.start_iso and e.end_iso:
                _para(d, f"{format_date(e.start_iso, df)} - {format_date(e.end_iso, df)}", profile)
            elif e.end_iso:
                _para(d, format_date(e.end_iso, df), profile)
    elif section == "skills" and r.skills:
        _para(d, head, profile, bold=True, size=profile.font_size_body + 1.5)
        _para(d, ", ".join(r.skills), profile)
    elif section == "certifications" and r.certifications:
        _para(d, head, profile, bold=True, size=profile.font_size_body + 1.5)
        for c in r.certifications:
            bits = [
                c.name,
                *([c.issuer] if c.issuer else []),
                *([format_date(c.date_iso, df)] if c.date_iso else []),
            ]
            _para(d, ", ".join(bits), profile)
    elif section == "languages" and r.languages:
        _para(d, head, profile, bold=True, size=profile.font_size_body + 1.5)
        _para(d, ", ".join(r.languages), profile)


def build_docx(resume: Resume, profile: Profile) -> DocxDocument:
    """Build the document in memory. Example: ``build_docx(r, load_profile("bayt"))``."""
    d = _setup(profile)
    _para(d, resume.name or "", profile, bold=True, size=profile.font_size_name)
    c = resume.contact
    items = [x for x in [c.email, format_phone(c.phone), c.location, c.linkedin, c.url] if x]
    if profile.contact_layout == "single_line":
        _para(d, profile.contact_separator.join(items), profile)
    else:
        for item in items:
            _para(d, item, profile)
    for section in profile.section_order:
        _section(d, resume, section, profile)
    return d


def write_docx(resume: Resume, profile: Profile, path: Path) -> Path:
    """Write an ATS-safe DOCX. Example: ``write_docx(r, load_profile("icims"), Path("x.docx"))``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    build_docx(resume, profile).save(str(path))
    return path
