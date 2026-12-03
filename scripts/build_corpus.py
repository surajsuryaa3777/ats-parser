"""Build the benchmark corpus: DOCX (python-docx) + PDF (LibreOffice) from ground-truth JSON.

Each ground truth is rendered with one of several single-column layouts, chosen
deterministically from its id, so the corpus covers different heading wordings,
date formats and title/company orderings. Run from the repo root:

    uv run python scripts/build_corpus.py            # all ground truths
    uv run python scripts/build_corpus.py --no-pdf   # DOCX only

Example:
    >>> from scripts.build_corpus import template_for
    >>> template_for("r001")
    'classic'
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import subprocess
from collections.abc import Callable
from pathlib import Path

import docx
import phonenumbers
from docx.document import Document as DocxDocument
from docx.shared import Inches, Pt

from ats_parser.config import DATA_DIR
from ats_parser.schema import Resume

log = logging.getLogger("build_corpus")

GT_DIR = DATA_DIR / "ground_truth"
OUT_DIR = DATA_DIR / "corpus"
FIXED_TIME = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS_LONG = [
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
TEMPLATES = ["classic", "compact", "company_first", "title_at"]
# r011+ also rotate through a fifth layout the parser was not developed against.
TEMPLATES_EXT = [*TEMPLATES, "paren"]


def template_for(resume_id: str) -> str:
    """Pick a layout deterministically. Example: ``template_for("r002") == "compact"``."""
    n = int("".join(c for c in resume_id if c.isdigit()) or "0")
    if n > 10:
        return TEMPLATES_EXT[(n - 1) % len(TEMPLATES_EXT)]
    return TEMPLATES[(n - 1) % len(TEMPLATES)]


def fmt_date(iso: str | None, style: str) -> str:
    """Render ``YYYY-MM`` (``None`` = Present) in a template style.

    Example: ``fmt_date("2020-03", "mon") == "Mar 2020"``; ``fmt_date(None, "slash") == "Present"``.
    """
    if iso is None:
        return "Present"
    y, m = iso.split("-")
    mi = int(m)
    if style == "mon":
        return f"{MONTHS[mi - 1]} {y}"
    if style == "month":
        return f"{MONTHS_LONG[mi - 1]} {y}"
    if style == "slash":
        return f"{m}/{y}"
    return iso


def fmt_phone(e164: str | None) -> str:
    """International display format.

    Example: ``fmt_phone("+971501234567") == "+971 50 123 4567"``.
    """
    if not e164:
        return ""
    num = phonenumbers.parse(e164, None)
    return str(phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.INTERNATIONAL))


def _new_doc(font: str = "Calibri") -> DocxDocument:
    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name = font
    style.font.size = Pt(10.5)
    for sec in d.sections:
        sec.left_margin = sec.right_margin = Inches(0.8)
        sec.top_margin = sec.bottom_margin = Inches(0.8)
    cp = d.core_properties
    cp.created = cp.modified = cp.last_printed = FIXED_TIME
    cp.author = cp.last_modified_by = "ats-parser corpus"
    cp.revision = 1
    return d


def _p(d: DocxDocument, text: str, bold: bool = False, size: float | None = None) -> None:
    para = d.add_paragraph()
    run = para.add_run(text)
    run.bold = bold
    if size:
        run.font.size = Pt(size)
    para.paragraph_format.space_after = Pt(2)


def _bullets(d: DocxDocument, items: list[str]) -> None:
    for b in items:
        d.add_paragraph(b, style="List Bullet")


def _heading(d: DocxDocument, text: str, caps: bool = True) -> None:
    _p(d, text.upper() if caps else text, bold=True, size=12)


def _sections_tail(
    d: DocxDocument,
    r: Resume,
    names: dict[str, str],
    caps: bool,
    skills_inline: bool,
    date_style: str = "mon",
) -> None:
    if r.skills:
        _heading(d, names["skills"], caps)
        if skills_inline:
            _p(d, ", ".join(r.skills))
        else:
            _bullets(d, r.skills)
    if r.certifications:
        _heading(d, names["certifications"], caps)
        for c in r.certifications:
            bits = (
                [c.name]
                + ([c.issuer] if c.issuer else [])
                + ([fmt_date(c.date_iso, date_style)] if c.date_iso else [])
            )
            _p(d, ", ".join(bits))
    if r.languages:
        _heading(d, names["languages"], caps)
        _p(d, ", ".join(r.languages))


def _classic(d: DocxDocument, r: Resume) -> None:
    _p(d, r.name or "", bold=True, size=18)
    c = r.contact
    _p(d, " | ".join(x for x in [c.email, fmt_phone(c.phone), c.location] if x))
    if r.summary:
        _heading(d, "Summary")
        _p(d, r.summary)
    _heading(d, "Experience")
    for w in r.work:
        _p(d, w.title or "", bold=True)
        _p(d, ", ".join(x for x in [w.company, w.location] if x))
        _p(d, f"{fmt_date(w.start_iso, 'mon')} – {fmt_date(w.end_iso, 'mon')}")
        _bullets(d, w.bullets)
    _heading(d, "Education")
    for e in r.education:
        _p(d, e.degree or "", bold=True)
        _p(d, ", ".join(x for x in [e.institution, e.location] if x))
        _p(d, f"{fmt_date(e.start_iso, 'mon')} – {fmt_date(e.end_iso, 'mon')}")
    _sections_tail(
        d,
        r,
        {"skills": "Skills", "certifications": "Certifications", "languages": "Languages"},
        True,
        True,
    )


def _compact(d: DocxDocument, r: Resume) -> None:
    _p(d, r.name or "", bold=True, size=18)
    c = r.contact
    for x in [c.email, fmt_phone(c.phone), c.location]:
        if x:
            _p(d, x)
    if r.summary:
        _heading(d, "Professional Summary")
        _p(d, r.summary)
    _heading(d, "Work Experience")
    for w in r.work:
        dates = f"{fmt_date(w.start_iso, 'slash')} - {fmt_date(w.end_iso, 'slash')}"
        _p(d, " | ".join(x for x in [w.title, w.company, w.location, dates] if x), bold=True)
        _bullets(d, w.bullets)
    _heading(d, "Education")
    for e in r.education:
        dates = f"{fmt_date(e.start_iso, 'slash')} - {fmt_date(e.end_iso, 'slash')}"
        _p(d, " | ".join(x for x in [e.degree, e.institution, e.location, dates] if x))
    _sections_tail(
        d,
        r,
        {
            "skills": "Skills",
            "certifications": "Licenses and Certifications",
            "languages": "Languages",
        },
        True,
        False,
        "slash",
    )


def _company_first(d: DocxDocument, r: Resume) -> None:
    _p(d, r.name or "", bold=True, size=18)
    c = r.contact
    _p(d, " · ".join(x for x in [c.location, fmt_phone(c.phone), c.email] if x))
    if r.summary:
        _heading(d, "Profile", caps=False)
        _p(d, r.summary)
    _heading(d, "Professional Experience", caps=False)
    prev: str | None = None
    for w in r.work:
        if w.company != prev:
            _p(d, " — ".join(x for x in [w.company, w.location] if x), bold=True)
            prev = w.company
        _p(d, f"{w.title}, {fmt_date(w.start_iso, 'month')} to {fmt_date(w.end_iso, 'month')}")
        _bullets(d, w.bullets)
    _heading(d, "Education", caps=False)
    for e in r.education:
        _p(d, " — ".join(x for x in [e.institution, e.location] if x), bold=True)
        _p(d, f"{e.degree}, {fmt_date(e.start_iso, 'month')} to {fmt_date(e.end_iso, 'month')}")
    _sections_tail(
        d,
        r,
        {"skills": "Core Skills", "certifications": "Certifications", "languages": "Languages"},
        False,
        True,
    )


def _title_at(d: DocxDocument, r: Resume) -> None:
    _p(d, r.name or "", bold=True, size=18)
    c = r.contact
    _p(d, f"Email: {c.email}" if c.email else "")
    _p(d, f"Phone: {fmt_phone(c.phone)}" if c.phone else "")
    _p(d, f"Address: {c.location}" if c.location else "")
    if r.summary:
        _heading(d, "Career Summary")
        _p(d, r.summary)
    _heading(d, "Employment History")
    for w in r.work:
        _p(d, f"{w.title} at {w.company}", bold=True)
        loc = f"{w.location} | " if w.location else ""
        _p(d, f"{loc}{fmt_date(w.start_iso, 'iso')} – {fmt_date(w.end_iso, 'iso')}")
        _bullets(d, w.bullets)
    _heading(d, "Academic Background")
    for e in r.education:
        _p(d, f"{e.degree}, {e.institution}", bold=True)
        loc = f"{e.location} | " if e.location else ""
        _p(d, f"{loc}{fmt_date(e.start_iso, 'iso')} – {fmt_date(e.end_iso, 'iso')}")
    _sections_tail(
        d,
        r,
        {
            "skills": "Technical Skills",
            "certifications": "Certifications",
            "languages": "Languages",
        },
        True,
        True,
        "iso",
    )


def _paren(d: DocxDocument, r: Resume) -> None:
    _p(d, r.name or "", bold=True, size=18)
    c = r.contact
    if c.phone:
        _p(d, f"Mobile: {fmt_phone(c.phone)}")
    if c.email:
        _p(d, f"E-mail: {c.email}")
    if c.location:
        _p(d, f"Location: {c.location}")
    if r.summary:
        _heading(d, "Career Objective", caps=False)
        _p(d, r.summary)
    _heading(d, "Work History", caps=False)
    for w in r.work:
        _p(d, " | ".join(x for x in [w.company, w.location] if x), bold=True)
        _p(d, f"{w.title} ({fmt_date(w.start_iso, 'mon')} – {fmt_date(w.end_iso, 'mon')})")
        _bullets(d, w.bullets)
    _heading(d, "Qualifications", caps=False)
    for e in r.education:
        _p(
            d,
            f"{e.degree} ({fmt_date(e.start_iso, 'mon')} – {fmt_date(e.end_iso, 'mon')})",
            bold=True,
        )
        _p(d, ", ".join(x for x in [e.institution, e.location] if x))
    _sections_tail(
        d,
        r,
        {"skills": "Key Skills", "certifications": "Certificates", "languages": "Language Skills"},
        False,
        False,
    )


RENDERERS: dict[str, Callable[[DocxDocument, Resume], None]] = {
    "classic": _classic,
    "compact": _compact,
    "company_first": _company_first,
    "title_at": _title_at,
    "paren": _paren,
}


def render_docx(resume: Resume, template: str, path: Path) -> None:
    """Render a resume to DOCX with a named template.

    Example: ``render_docx(Resume(name="A B"), "classic", Path("/tmp/a.docx"))``.
    """
    d = _new_doc()
    RENDERERS[template](d, resume)
    path.parent.mkdir(parents=True, exist_ok=True)
    d.save(str(path))


def to_pdf(docx_paths: list[Path], outdir: Path, soffice: str = "soffice") -> None:
    """Convert DOCX files to PDF with LibreOffice headless (never hand-rolled).

    Example: ``to_pdf([Path("a.docx")], Path("out"))``.
    """
    if not docx_paths:
        return
    cmd = [
        soffice,
        "--headless",
        "--convert-to",
        "pdf",
        "--outdir",
        str(outdir),
        *[str(p) for p in docx_paths],
    ]
    subprocess.run(cmd, check=True, capture_output=True, timeout=600)


def load_ground_truth(gt_dir: Path = GT_DIR) -> dict[str, Resume]:
    """Load all ground-truth resumes keyed by id. Example: ``"r001" in load_ground_truth()``."""
    return {
        p.stem: Resume.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted(gt_dir.glob("*.json"))
    }


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-pdf", action="store_true")
    ap.add_argument("--only", nargs="*", default=None, help="Resume ids to build.")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    gts = load_ground_truth()
    built: list[Path] = []
    for rid, resume in gts.items():
        if args.only and rid not in args.only:
            continue
        path = OUT_DIR / f"{rid}.docx"
        render_docx(resume, template_for(rid), path)
        built.append(path)
    log.info("built %d DOCX", len(built))
    if not args.no_pdf:
        to_pdf(built, OUT_DIR)
        log.info("converted %d PDF", len(built))


if __name__ == "__main__":
    main()
