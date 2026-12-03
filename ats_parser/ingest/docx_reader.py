"""DOCX reader (python-docx + lxml) extracting text in body order plus structure facts.

Example:
    >>> from ats_parser.ingest.docx_reader import read_docx  # doctest: +SKIP
    >>> doc = read_docx(Path("resume.docx"))  # doctest: +SKIP
    >>> doc.meta.tables  # doctest: +SKIP
    0
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import docx
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn

from ats_parser.ingest.base import DocMeta, ImageInfo, IngestedDoc, Line, Region
from ats_parser.ingest.images import is_text_like
from ats_parser.normalize.text import clean_line, strip_bullet

log = logging.getLogger(__name__)

EMU_PER_INCH = 914400
_NS_WPS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
_NS_V = "urn:schemas-microsoft-com:vml"
_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_NS_WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
LINES_PER_PAGE = 48


def _para_text(p: Any) -> str:
    """Text of a w:p element, excluding nested text-box content."""
    parts: list[str] = []
    for node in p.iter(qn("w:t"), qn("w:tab"), qn("w:br")):
        if any(anc.tag == qn("w:txbxContent") for anc in node.iterancestors()):
            continue
        if node.tag == qn("w:t"):
            parts.append(node.text or "")
        else:
            parts.append(" ")
    return "".join(parts)


def _para_bold(p: Any, styles_bold: dict[str, bool]) -> bool:
    runs = [r for r in p.iter(qn("w:r")) if (r.findtext(qn("w:t")) or "").strip()]
    if not runs:
        return False
    style_el = p.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
    style_bold = (
        styles_bold.get(style_el.get(qn("w:val")), False) if style_el is not None else False
    )
    for r in runs:
        b = r.find(f"{qn('w:rPr')}/{qn('w:b')}")
        if b is None:
            if not style_bold:
                return False
        elif b.get(qn("w:val")) in ("0", "false"):
            return False
    return True


def _para_size(p: Any) -> float | None:
    for r in p.iter(qn("w:r")):
        sz = r.find(f"{qn('w:rPr')}/{qn('w:sz')}")
        if sz is not None and sz.get(qn("w:val"), "").isdigit():
            return int(sz.get(qn("w:val"))) / 2.0
    return None


def _style_name(p: Any) -> str | None:
    el = p.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
    return el.get(qn("w:val")) if el is not None else None


def _collect_fonts(document: DocxDocument) -> list[str]:
    """Fonts actually used: doc defaults, styles referenced by content (with basedOn
    chains) and direct run formatting in body, headers and footers."""
    styles_root = document.styles.element
    by_id = {st.get(qn("w:styleId")): st for st in styles_root.iter(qn("w:style"))}
    roots = [document.element.body]
    for sec in document.sections:
        for hf in (sec.header, sec.footer):
            if not hf.is_linked_to_previous:
                roots.append(hf._element)
    used: set[str] = set()
    for root in roots:
        for tag in ("w:pStyle", "w:rStyle"):
            for el in root.iter(qn(tag)):
                if el.get(qn("w:val")):
                    used.add(el.get(qn("w:val")))
    for st in styles_root.iter(qn("w:style")):
        if st.get(qn("w:default")) == "1" and st.get(qn("w:type")) in ("paragraph", "character"):
            used.add(st.get(qn("w:styleId")))
    chain: set[str] = set()
    for sid in used:
        cur = by_id.get(sid)
        while cur is not None and cur.get(qn("w:styleId")) not in chain:
            chain.add(cur.get(qn("w:styleId")))
            based = cur.find(qn("w:basedOn"))
            cur = by_id.get(based.get(qn("w:val"))) if based is not None else None
    elements = [by_id[s] for s in sorted(chain) if s in by_id]
    defaults = styles_root.find(qn("w:docDefaults"))
    if defaults is not None:
        elements.append(defaults)
    elements.extend(roots)
    fonts: set[str] = set()
    for el in elements:
        for rf in el.iter(qn("w:rFonts")):
            for attr in ("w:ascii", "w:hAnsi"):
                val = rf.get(qn(attr))
                if val:
                    fonts.add(val)
    if not fonts:
        fonts.add("Calibri")  # Word default theme font
    return sorted(fonts)


def _image_infos(document: DocxDocument, root: Any, region: Region) -> list[ImageInfo]:
    out: list[ImageInfo] = []
    part = document.part
    for drawing in root.iter(qn("w:drawing")):
        extent = drawing.find(f".//{{{_NS_WP}}}extent")
        blip = drawing.find(f".//{{{_NS_A}}}blip")
        if extent is None or blip is None:
            continue
        w = int(extent.get("cx", "0")) / EMU_PER_INCH
        h = int(extent.get("cy", "0")) / EMU_PER_INCH
        rid = blip.get(f"{{{_NS_R}}}embed")
        text_like = False
        if rid and rid in part.related_parts:
            text_like = is_text_like(part.related_parts[rid].blob)
        out.append(
            ImageInfo(
                width_in=round(w, 3), height_in=round(h, 3), text_like=text_like, region=region
            )
        )
    return out


def _count_textboxes(root: Any) -> int:
    return sum(1 for _ in root.iter(qn("w:txbxContent")))


def _count_shapes(root: Any) -> int:
    """Drawn shapes without pictures (bars, rectangles), counted for skill-bar detection."""
    n = 0
    for el in root.iter(f"{{{_NS_WPS}}}wsp", f"{{{_NS_V}}}rect", f"{{{_NS_V}}}roundrect"):
        if not list(el.iter(qn("w:txbxContent"))):
            n += 1
    return n


def read_docx(path: Path) -> IngestedDoc:
    """Read a DOCX into ordered lines (body, tables, text boxes) and structure metadata.

    Header/footer text is kept in ``meta`` and as ``header``/``footer`` lines that parsers skip.
    Example: ``read_docx(Path("r.docx")).meta.columns`` -> ``1``.
    """
    document = docx.Document(str(path))
    body = document.element.body
    styles_bold: dict[str, bool] = {}
    for st in document.styles.element.iter(qn("w:style")):
        sid = st.get(qn("w:styleId"))
        b = st.find(f"{qn('w:rPr')}/{qn('w:b')}")
        if sid:
            styles_bold[sid] = b is not None and b.get(qn("w:val")) not in ("0", "false")

    lines: list[Line] = []
    tables = 0

    def add_para(p: Any, region: Region) -> None:
        text, bullet = strip_bullet(clean_line(_para_text(p)))
        style = _style_name(p)
        if p.find(f"{qn('w:pPr')}/{qn('w:numPr')}") is not None or "list" in (style or "").lower():
            bullet = True
        if text:
            lines.append(
                Line(
                    text=text,
                    bold=_para_bold(p, styles_bold),
                    size=_para_size(p),
                    region=region,
                    style=style,
                    bullet=bullet,
                )
            )
        for tb in p.iter(qn("w:txbxContent")):
            for inner in tb.iter(qn("w:p")):
                t = clean_line(_para_text(inner))
                if t:
                    lines.append(
                        Line(
                            text=t,
                            bold=_para_bold(inner, styles_bold),
                            region="textbox",
                            style=_style_name(inner),
                        )
                    )

    def walk(el: Any, region: Region) -> None:
        nonlocal tables
        for child in el.iterchildren():
            if child.tag == qn("w:p"):
                add_para(child, region)
            elif child.tag == qn("w:tbl"):
                tables += 1
                for row in child.iter(qn("w:tr")):
                    cells = [
                        clean_line(" ".join(_para_text(p) for p in tc.iter(qn("w:p"))))
                        for tc in row.iter(qn("w:tc"))
                    ]
                    for tc in row.iter(qn("w:tc")):
                        for p in tc.iterchildren(qn("w:p")):
                            add_para(p, "table")
                    log.debug("table row with %d cells", len(cells))
            elif child.tag == qn("w:sdt"):
                content = child.find(qn("w:sdtContent"))
                if content is not None:
                    walk(content, region)

    header_parts: list[str] = []
    footer_parts: list[str] = []
    images: list[ImageInfo] = []
    columns = 1
    for sec in document.sections:
        cols = sec._sectPr.find(qn("w:cols"))
        if cols is not None and cols.get(qn("w:num"), "1").isdigit():
            columns = max(columns, int(cols.get(qn("w:num"), "1")))
        hf_parts: list[tuple[Any, list[str], Region]] = [
            (sec.header, header_parts, "header"),
            (sec.footer, footer_parts, "footer"),
        ]
        for hf, bucket, region in hf_parts:
            if hf.is_linked_to_previous:
                continue
            for p in hf._element.iter(qn("w:p")):
                t = clean_line(_para_text(p))
                if t:
                    bucket.append(t)
                    lines.append(Line(text=t, region=region))
            images.extend(_image_infos(document, hf._element, region))

    walk(body, "body")
    images.extend(_image_infos(document, body, "body"))
    textboxes = _count_textboxes(body)
    shapes = _count_shapes(body)
    page_breaks = sum(1 for br in body.iter(qn("w:br")) if br.get(qn("w:type")) == "page")
    page_breaks += sum(1 for _ in body.iter(qn("w:pageBreakBefore")))
    body_lines = sum(1 for ln in lines if ln.region != "header" and ln.region != "footer")
    est_pages = max(page_breaks + 1, -(-body_lines // LINES_PER_PAGE))
    app_pages = _app_pages(path)
    meta = DocMeta(
        page_count=max(app_pages or 1, est_pages),
        tables=tables,
        columns=columns,
        text_boxes=textboxes,
        images=images,
        fonts=_collect_fonts(document),
        header_text="\n".join(header_parts),
        footer_text="\n".join(footer_parts),
        shapes=shapes,
    )
    warnings = []
    if textboxes:
        warnings.append("text boxes present; many parsers skip their content")
    return IngestedDoc(path=str(path), kind="docx", lines=lines, meta=meta, warnings=warnings)


def _app_pages(path: Path) -> int | None:
    """Page count recorded by Word in docProps/app.xml, if any."""
    import zipfile

    try:
        with zipfile.ZipFile(path) as zf:
            if "docProps/app.xml" not in zf.namelist():
                return None
            xml = zf.read("docProps/app.xml").decode("utf-8", "replace")
    except (OSError, zipfile.BadZipFile) as exc:
        log.debug("app.xml unreadable: %s", exc)
        return None
    m = re.search(r"<Pages>(\d+)</Pages>", xml)
    return int(m.group(1)) if m and int(m.group(1)) > 0 else None
