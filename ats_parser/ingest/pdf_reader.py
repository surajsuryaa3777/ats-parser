"""PDF reader: PyMuPDF for text lines, fonts and images; pdfplumber for tables and columns.

Example:
    >>> from ats_parser.ingest.pdf_reader import read_pdf  # doctest: +SKIP
    >>> read_pdf(Path("resume.pdf")).meta.page_count  # doctest: +SKIP
    1
"""

from __future__ import annotations

import itertools
import logging
import re
import statistics
from pathlib import Path
from typing import Any

import pdfplumber
import pymupdf as fitz

from ats_parser.ingest.base import DocMeta, ImageInfo, IngestedDoc, Line, Region
from ats_parser.ingest.images import is_text_like
from ats_parser.normalize.dates import find_range, strip_dates
from ats_parser.normalize.text import clean_line, strip_bullet

log = logging.getLogger(__name__)

HEADER_FRAC = 0.06
FOOTER_FRAC = 0.94
_SUBSET = re.compile(r"^[A-Z]{6}\+")


def _region(top: float) -> Region:
    if top < HEADER_FRAC:
        return "header"
    if top > FOOTER_FRAC:
        return "footer"
    return "body"


def _font_name(base: str) -> str:
    name = _SUBSET.sub("", base)
    name = re.sub(
        r"[-,](Bold|Italic|BoldItalic|Regular|Oblique|BoldOblique|Roman)$",
        "",
        name,
        flags=re.IGNORECASE,
    )
    name = re.sub(r"(MT|PS|PSMT)$", "", name)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).strip()


WRAP_FRAC = 0.82


def _text_fonts(page: Any) -> set[str]:
    """Fonts used for letters/digits (symbol-only fallback fonts for bullets are ignored)."""
    out: set[str] = set()
    for block in page.get_text("dict").get("blocks", []):
        for ln in block.get("lines", []):
            for span in ln.get("spans", []):
                if any(c.isalnum() for c in span.get("text", "")):
                    out.add(_font_name(str(span.get("font", ""))))
    return out


def _page_lines(page: Any, pno: int) -> list[Line]:
    """Lines of one page; a line ending near the right margin is joined with the next line
    of the same block (soft-wrapped paragraph)."""
    height = float(page.rect.height) or 1.0
    width = float(page.rect.width) or 1.0
    out: list[Line] = []
    wrap_open = False
    pending_bullet: float | None = None
    data = page.get_text("dict")
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        wrap_open = False
        for ln in block.get("lines", []):
            spans = [s for s in ln.get("spans", []) if s.get("text", "").strip()]
            if not spans:
                continue
            raw = "".join(s["text"] for s in ln["spans"])
            body, bullet = strip_bullet(raw)
            text = clean_line(body)
            if not text:
                if bullet:
                    pending_bullet = round(float(ln["bbox"][1]) / height, 4)
                continue
            if (
                pending_bullet is not None
                and abs(pending_bullet - float(ln["bbox"][1]) / height) < 0.003
            ):
                bullet = True
            pending_bullet = None
            bold = all(
                (s.get("flags", 0) & 16) or "bold" in s.get("font", "").lower() for s in spans
            )
            size = round(max(float(s.get("size", 0)) for s in spans), 1)
            top = round(float(ln["bbox"][1]) / height, 4)
            ends_near_margin = float(ln["bbox"][2]) / width > WRAP_FRAC
            if (
                wrap_open
                and out
                and out[-1].region == _region(top)
                and out[-1].bold == bool(bold)
                and abs((out[-1].size or 0) - size) < 0.6
                and not bullet
            ):
                prev = out[-1]
                out[-1] = prev.model_copy(
                    update={"text": clean_line(prev.text + " " + text), "bold": prev.bold and bold}
                )
                wrap_open = ends_near_margin
                continue
            wrap_open = ends_near_margin
            if (
                out
                and out[-1].page == pno
                and out[-1].top is not None
                and abs(out[-1].top - top) < 0.003
                and out[-1].region == _region(top)
            ):
                prev = out[-1]
                out[-1] = prev.model_copy(
                    update={"text": clean_line(prev.text + " " + text), "bold": prev.bold and bold}
                )
                continue
            out.append(
                Line(
                    text=text,
                    bold=bold,
                    size=size,
                    page=pno,
                    top=top,
                    region=_region(top),
                    bullet=bullet,
                )
            )
    return out


def _columns(pdf: Any) -> int:
    """Detect a second text column: many left-aligned, non-date text segments starting at
    the same x position in the middle band of the page (30-70% of the width)."""
    best = 1
    for page in pdf.pages:
        words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
        if not words:
            continue
        width = float(page.width)
        rows: dict[int, list[dict[str, Any]]] = {}
        for w in words:
            rows.setdefault(round(float(w["top"])), []).append(w)
        starts: list[int] = []
        for row in rows.values():
            row.sort(key=lambda w: float(w["x0"]))
            segments: list[list[dict[str, Any]]] = [[row[0]]]
            for a, b in itertools.pairwise(row):
                if float(b["x0"]) - float(a["x1"]) > 0.04 * width:
                    segments.append([])
                segments[-1].append(b)
            for seg in segments:
                x0 = float(seg[0]["x0"])
                text = " ".join(str(w["text"]) for w in seg)
                if (
                    0.3 * width <= x0 <= 0.7 * width
                    and strip_dates(text)
                    and find_range(text) is None
                ):
                    starts.append(round(x0))
        if len(starts) >= 6:
            mode = statistics.mode(starts)
            aligned = sum(1 for x in starts if abs(x - mode) <= 2)
            if aligned >= 6:
                best = max(best, 2)
    return best


def _tables(pdf: Any) -> int:
    n = 0
    for page in pdf.pages:
        for t in page.find_tables():
            rows = t.extract()
            if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
                n += 1
    return n


def read_pdf(path: Path) -> IngestedDoc:
    """Read a PDF into ordered lines and structure metadata.

    Example: ``read_pdf(Path("r.pdf")).lines[0].text`` -> ``"Jane Doe"``.
    """
    lines: list[Line] = []
    images: list[ImageInfo] = []
    fonts: set[str] = set()
    with fitz.open(str(path)) as doc:  # type: ignore[no-untyped-call]
        page_count = doc.page_count
        for pno, page in enumerate(doc, start=1):
            lines.extend(_page_lines(page, pno))
            fonts.update(_text_fonts(page))
            height = float(page.rect.height) or 1.0
            for img in page.get_images(full=True):
                xref = img[0]
                rects = page.get_image_rects(xref)
                if not rects:
                    continue
                r = rects[0]
                try:
                    blob = doc.extract_image(xref).get("image", b"")
                except (RuntimeError, ValueError) as exc:
                    log.debug("image extract failed: %s", exc)
                    blob = b""
                images.append(
                    ImageInfo(
                        width_in=round(float(r.width) / 72, 3),
                        height_in=round(float(r.height) / 72, 3),
                        text_like=is_text_like(blob) if blob else False,
                        region=_region(float(r.y0) / height),
                        page=pno,
                    )
                )
    with pdfplumber.open(str(path)) as pdf:
        columns = _columns(pdf)
        tables = _tables(pdf)
    meta = DocMeta(
        page_count=page_count,
        tables=tables,
        columns=columns,
        images=images,
        fonts=sorted(fonts),
        header_text="\n".join(ln.text for ln in lines if ln.region == "header"),
        footer_text="\n".join(ln.text for ln in lines if ln.region == "footer"),
    )
    warnings = []
    if not any(ln.text for ln in lines):
        warnings.append("no extractable text layer (scanned or image-only PDF)")
    return IngestedDoc(path=str(path), kind="pdf", lines=lines, meta=meta, warnings=warnings)
