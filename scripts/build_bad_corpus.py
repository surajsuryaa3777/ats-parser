"""Build ``data/bad_corpus/``: 30 resumes, each with injected ATS formatting violations.

Every file starts from a clean ground-truth resume (classic layout) and gets one or more
deliberate defects. ``manifest.json`` records exactly which rule ids were injected, and
``tests/test_linter.py`` asserts the linter returns exactly those.

    uv run python scripts/build_bad_corpus.py

Example:
    >>> from scripts.build_bad_corpus import CASES
    >>> len(CASES)
    30
"""

from __future__ import annotations

import io
import json
import logging
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from docx.document import Document as DocxDocument
from docx.enum.text import WD_BREAK
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches

from ats_parser.config import DATA_DIR
from ats_parser.schema import Resume
from scripts.build_corpus import _classic, _new_doc, fmt_phone, load_ground_truth, to_pdf

log = logging.getLogger("build_bad_corpus")
OUT = DATA_DIR / "bad_corpus"
VML_NS = ' xmlns:v="urn:schemas-microsoft-com:vml"'

Mutator = Callable[[Resume], DocxDocument]


# ------------------------------------------------------------------ image helpers


def _png(width: int, height: int, draw: Callable[[pymupdf.Page], None]) -> bytes:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    page = doc.new_page(width=width, height=height)
    draw(page)
    png: bytes = page.get_pixmap(dpi=144).tobytes("png")
    doc.close()  # type: ignore[no-untyped-call]
    return png


def icon_png() -> bytes:
    """A small coloured round icon (non-text image). Example: ``len(icon_png()) > 0``."""

    def draw(p: pymupdf.Page) -> None:
        p.draw_circle((16, 16), 14, color=(0.1, 0.4, 0.8), fill=(0.2, 0.5, 0.9))

    return _png(32, 32, draw)


def photo_png() -> bytes:
    """A gradient 'headshot' placeholder (non-text image)."""

    def draw(p: pymupdf.Page) -> None:
        for i in range(60):
            g = 0.25 + i / 120
            p.draw_rect(pymupdf.Rect(0, i * 2, 100, i * 2 + 2), color=None, fill=(g, g * 0.9, 0.6))

    return _png(100, 120, draw)


def text_png(text: str) -> bytes:
    """Black text rendered on white: the classic 'text baked into an image'."""

    def draw(p: pymupdf.Page) -> None:
        p.insert_text((8, 26), text, fontsize=18, color=(0, 0, 0))

    return _png(max(200, 11 * len(text)), 40, draw)


def bar_png(level: float) -> bytes:
    """A skill-level bar (filled share = ``level``)."""

    def draw(p: pymupdf.Page) -> None:
        p.draw_rect(pymupdf.Rect(0, 0, 150, 12), color=None, fill=(0.85, 0.85, 0.85))
        p.draw_rect(pymupdf.Rect(0, 0, 150 * level, 12), color=None, fill=(0.1, 0.2, 0.5))

    return _png(150, 12, draw)


# ------------------------------------------------------------------ docx helpers


def _classic_doc(r: Resume, font: str = "Calibri") -> DocxDocument:
    d = _new_doc(font)
    _classic(d, r)
    return d


def _para_with_text(d: DocxDocument, text: str) -> int:
    for i, p in enumerate(d.paragraphs):
        if p.text == text:
            return i
    raise KeyError(text)


def _set_text(d: DocxDocument, old: str, new: str) -> None:
    p = d.paragraphs[_para_with_text(d, old)]
    for r in p.runs[1:]:
        r.text = ""
    p.runs[0].text = new


def _remove_para(d: DocxDocument, text: str) -> None:
    p = d.paragraphs[_para_with_text(d, text)]
    p._element.getparent().remove(p._element)


def _contact_line(r: Resume) -> str:
    c = r.contact
    return " | ".join(x for x in [c.email, fmt_phone(c.phone), c.location] if x)


def _insert_after_contact(
    d: DocxDocument, r: Resume, build: Callable[[DocxDocument], None]
) -> None:
    """Build new paragraphs at the end and move them right after the contact line."""
    anchor = d.paragraphs[_para_with_text(d, _contact_line(r))]._element
    before = len(d.element.body)
    build(d)
    new = list(d.element.body)[before - 1 : -1]  # body ends with sectPr
    for el in reversed(new):
        anchor.addnext(el)


def _two_columns(d: DocxDocument) -> None:
    sect = d.sections[0]._sectPr
    cols = sect.find(qn("w:cols"))
    if cols is None:
        cols = parse_xml(f"<w:cols {nsdecls('w')}/>")
        sect.append(cols)
    cols.set(qn("w:num"), "2")
    cols.set(qn("w:space"), "720")
    # Real two-column resumes fill both columns: break to column 2 before EDUCATION.
    edu = d.paragraphs[_para_with_text(d, "EDUCATION")]
    edu.insert_paragraph_before().add_run().add_break(WD_BREAK.COLUMN)


# ------------------------------------------------------------------ mutators


def m_table(r: Resume) -> DocxDocument:
    """L001: skills laid out in a bordered table."""
    d = _classic_doc(r.model_copy(update={"skills": []}))
    d.add_paragraph().add_run("SKILLS").bold = True
    skills = [*r.skills, "", "", ""][:4]
    t = d.add_table(rows=2, cols=2)
    t.style = "Table Grid"
    for i, s in enumerate(skills):
        t.cell(i // 2, i % 2).text = s
    return d


def m_columns(r: Resume) -> DocxDocument:
    """L002: two-column section layout."""
    d = _classic_doc(r)
    _two_columns(d)
    for i in range(6):
        d.add_paragraph(f"Volunteer mentor, community coding club, cohort {i + 1}")
    return d


def m_header_contact(r: Resume) -> DocxDocument:
    """L003: email and phone moved into the page header."""
    c = r.contact
    body = r.model_copy(update={"contact": c.model_copy(update={"email": None, "phone": None})})
    d = _classic_doc(body)
    hdr = d.sections[0].header
    hdr.is_linked_to_previous = False
    hdr.paragraphs[0].text = f"{c.email} | {fmt_phone(c.phone)}"
    return d


def m_icons(r: Resume) -> DocxDocument:
    """L004: small icons next to the contact line."""
    d = _classic_doc(r)

    def build(doc: DocxDocument) -> None:
        p = doc.add_paragraph()
        for _ in range(3):
            p.add_run().add_picture(io.BytesIO(icon_png()), width=Inches(0.2))

    _insert_after_contact(d, r, build)
    return d


def m_photo(r: Resume) -> DocxDocument:
    """L004: a headshot photo."""
    d = _classic_doc(r)

    def build(doc: DocxDocument) -> None:
        doc.add_paragraph().add_run().add_picture(io.BytesIO(photo_png()), width=Inches(1.0))

    _insert_after_contact(d, r, build)
    return d


def m_creative_headings(r: Resume) -> DocxDocument:
    """L005: creative headings instead of EXPERIENCE / SKILLS."""
    d = _classic_doc(r)
    _set_text(d, "EXPERIENCE", "MY JOURNEY")
    _set_text(d, "SKILLS", "MY TOOLBOX")
    return d


def m_creative_heading_one(r: Resume) -> DocxDocument:
    """L005: one creative heading (education)."""
    d = _classic_doc(r)
    _set_text(d, "EDUCATION", "WHERE I LEARNED")
    return d


def m_mixed_dates(r: Resume) -> DocxDocument:
    """L006: second role uses MM/YYYY while the rest use 'Mon YYYY'."""
    d = _classic_doc(r)
    w = r.work[1]
    old = d.paragraphs[[p.text for p in d.paragraphs].index(w.title or "") + 2].text
    sy, sm = (w.start_iso or "2000-01").split("-")
    ey, em = (w.end_iso or "2000-01").split("-")
    _set_text(d, old, f"{sm}/{sy} - {em}/{ey}")
    return d


def m_no_phone(r: Resume) -> DocxDocument:
    """L007: phone number omitted."""
    return _classic_doc(
        r.model_copy(update={"contact": r.contact.model_copy(update={"phone": None})})
    )


def m_no_email(r: Resume) -> DocxDocument:
    """L007: email omitted."""
    return _classic_doc(
        r.model_copy(update={"contact": r.contact.model_copy(update={"email": None})})
    )


def m_rating_dots(r: Resume) -> DocxDocument:
    """L008: dot ratings on skills."""
    d = _classic_doc(r.model_copy(update={"skills": []}))
    d.add_paragraph().add_run("SKILLS").bold = True
    for i, s in enumerate(r.skills[:4]):
        d.add_paragraph(f"{s} " + "●" * (5 - i % 2) + "○" * (i % 2))
    return d


def m_rating_scores(r: Resume) -> DocxDocument:
    """L008: numeric self-ratings in the skills section."""
    d = _classic_doc(r.model_copy(update={"skills": []}))
    d.add_paragraph().add_run("SKILLS").bold = True
    d.add_paragraph(", ".join(f"{s} ({5 - i % 2}/5)" for i, s in enumerate(r.skills[:4])))
    return d


def m_rating_bars(r: Resume) -> DocxDocument:
    """L008: graphical skill bars (thin images)."""
    d = _classic_doc(r.model_copy(update={"skills": []}))
    d.add_paragraph().add_run("SKILLS").bold = True
    for i, s in enumerate(r.skills[:4]):
        p = d.add_paragraph(f"{s} ")
        p.add_run().add_picture(io.BytesIO(bar_png(0.9 - 0.15 * i)), width=Inches(1.25))
    return d


def m_text_image(r: Resume) -> DocxDocument:
    """L009: a certification line pasted as an image."""
    d = _classic_doc(r)
    d.add_paragraph().add_run("CERTIFICATIONS").bold = True
    d.add_paragraph().add_run().add_picture(
        io.BytesIO(text_png("Certified Scrum Master, Scrum Alliance, 2021")), width=Inches(4.5)
    )
    return d


def m_long(r: Resume) -> DocxDocument:
    """L010: padded to more than two pages."""
    d = _classic_doc(r)
    for k in range(2):
        d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        d.add_paragraph().add_run("PROJECTS").bold = True
        for i in range(8):
            d.add_paragraph(
                f"Internal tooling project {k * 8 + i + 1}: automated reporting.",
                style="List Bullet",
            )
    return d


def m_font(r: Resume) -> DocxDocument:
    """L011: decorative font for the whole document."""
    return _classic_doc(r, font="Comic Sans MS")


def m_textbox(r: Resume) -> DocxDocument:
    """L012: summary placed inside a text box."""
    d = _classic_doc(r)
    p = d.add_paragraph()
    xml = (
        f'<w:r {nsdecls("w") + VML_NS}><w:pict><v:shape style="width:400pt;height:40pt">'
        f"<v:textbox><w:txbxContent><w:p><w:r><w:t>Open to relocation across the GCC.</w:t>"
        f"</w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict></w:r>"
    )
    p._p.append(parse_xml(xml))
    return d


def m_table_icons_font(r: Resume) -> DocxDocument:
    """L001 + L004 + L011."""
    d = m_table(r)
    for st in ("Normal",):
        d.styles[st].font.name = "Papyrus"

    def build(doc: DocxDocument) -> None:
        doc.add_paragraph().add_run().add_picture(io.BytesIO(icon_png()), width=Inches(0.2))

    _insert_after_contact(d, r, build)
    return d


def m_header_dates_textbox(r: Resume) -> DocxDocument:
    """L003 + L006 + L012."""
    d = m_header_contact(r)
    w = r.work[1]
    old = d.paragraphs[[p.text for p in d.paragraphs].index(w.title or "") + 2].text
    sy, sm = (w.start_iso or "2000-01").split("-")
    ey, em = (w.end_iso or "2000-01").split("-")
    _set_text(d, old, f"{sm}/{sy} - {em}/{ey}")
    p = d.add_paragraph()
    p._p.append(
        parse_xml(
            f'<w:r {nsdecls("w") + VML_NS}><w:pict><v:shape style="width:300pt;height:30pt">'
            f"<v:textbox><w:txbxContent><w:p><w:r><w:t>References on request.</w:t></w:r></w:p>"
            f"</w:txbxContent></v:textbox></v:shape></w:pict></w:r>"
        )
    )
    return d


def m_columns_ratings(r: Resume) -> DocxDocument:
    """L002 + L008."""
    d = m_rating_dots(r)
    _two_columns(d)
    for i in range(6):
        d.add_paragraph(f"Volunteer mentor, community coding club, cohort {i + 1}")
    return d


def m_heading_noemail(r: Resume) -> DocxDocument:
    """L005 + L007."""
    d = m_no_email(r)
    _set_text(d, "SKILLS", "SUPERPOWERS")
    return d


@dataclass(frozen=True)
class Case:
    """One bad-corpus file."""

    name: str
    gt: str
    mutate: Mutator
    fmt: str  # "docx" | "pdf" | "txt"
    expected: tuple[str, ...]


CASES: list[Case] = [
    Case("b01_table", "r001", m_table, "docx", ("L001",)),
    Case("b02_table", "r004", m_table, "pdf", ("L001",)),
    Case("b03_columns", "r007", m_columns, "docx", ("L002",)),
    Case("b04_columns", "r008", m_columns, "pdf", ("L002",)),
    Case("b05_header_contact", "r003", m_header_contact, "docx", ("L003",)),
    Case("b06_header_contact", "r006", m_header_contact, "pdf", ("L003",)),
    Case("b07_icons", "r002", m_icons, "docx", ("L004",)),
    Case("b08_icons", "r009", m_icons, "pdf", ("L004",)),
    Case("b09_photo", "r005", m_photo, "docx", ("L004",)),
    Case("b10_headings", "r001", m_creative_headings, "docx", ("L005",)),
    Case("b11_headings", "r010", m_creative_headings, "pdf", ("L005",)),
    Case("b12_heading_one", "r004", m_creative_heading_one, "txt", ("L005",)),
    Case("b13_mixed_dates", "r002", m_mixed_dates, "docx", ("L006",)),
    Case("b14_mixed_dates", "r005", m_mixed_dates, "pdf", ("L006",)),
    Case("b15_no_phone", "r007", m_no_phone, "docx", ("L007",)),
    Case("b16_no_email", "r008", m_no_email, "txt", ("L007",)),
    Case("b17_rating_dots", "r003", m_rating_dots, "docx", ("L008",)),
    Case("b18_rating_scores", "r006", m_rating_scores, "pdf", ("L008",)),
    Case("b19_rating_bars", "r009", m_rating_bars, "docx", ("L008",)),
    Case("b20_text_image", "r010", m_text_image, "docx", ("L009",)),
    Case("b21_text_image", "r001", m_text_image, "pdf", ("L009",)),
    Case("b22_long", "r002", m_long, "docx", ("L010",)),
    Case("b23_long", "r003", m_long, "pdf", ("L010",)),
    Case("b24_font", "r004", m_font, "docx", ("L011",)),
    Case("b25_font", "r005", m_font, "pdf", ("L011",)),
    Case("b26_textbox", "r006", m_textbox, "docx", ("L012",)),
    Case("b27_table_icons_font", "r007", m_table_icons_font, "docx", ("L001", "L004", "L011")),
    Case(
        "b28_header_dates_textbox", "r008", m_header_dates_textbox, "docx", ("L003", "L006", "L012")
    ),
    Case("b29_columns_ratings", "r009", m_columns_ratings, "pdf", ("L002", "L008")),
    Case("b30_heading_noemail", "r010", m_heading_noemail, "docx", ("L005", "L007")),
]


def _docx_to_txt(path: Path) -> str:
    import docx

    return "\n".join(p.text for p in docx.Document(str(path)).paragraphs) + "\n"


def build(out_dir: Path = OUT) -> list[dict[str, object]]:
    """Build all cases and write ``manifest.json``. Example: ``len(build()) == 30``."""
    gts = load_ground_truth()
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        pdf_jobs: list[Path] = []
        for case in CASES:
            doc = case.mutate(gts[case.gt])
            src = tmpdir / f"{case.name}.docx"
            doc.save(str(src))
            target = out_dir / f"{case.name}.{case.fmt}"
            if case.fmt == "docx":
                shutil.copyfile(src, target)
            elif case.fmt == "txt":
                target.write_text(_docx_to_txt(src), encoding="utf-8")
            else:
                pdf_jobs.append(src)
            manifest.append(
                {
                    "file": target.name,
                    "ground_truth": case.gt,
                    "expected": sorted(case.expected),
                    "note": (case.mutate.__doc__ or "").strip(),
                }
            )
        to_pdf(pdf_jobs, tmpdir)
        for src in pdf_jobs:
            shutil.copyfile(src.with_suffix(".pdf"), out_dir / src.with_suffix(".pdf").name)
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    log.info("built %d bad-corpus files", len(build()))
