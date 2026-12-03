"""Plain-text reader.

Example:
    >>> from pathlib import Path
    >>> from ats_parser.ingest.txt_reader import read_txt
    >>> p = Path("/tmp/_ats_example.txt"); _ = p.write_text("Jane Doe\\nSKILLS\\nPython")
    >>> [ln.text for ln in read_txt(p).lines]
    ['Jane Doe', 'SKILLS', 'Python']
"""

from __future__ import annotations

from pathlib import Path

from ats_parser.ingest.base import DocMeta, IngestedDoc, Line
from ats_parser.normalize.text import clean_line, strip_bullet


def read_txt(path: Path) -> IngestedDoc:
    """Read a UTF-8 (or latin-1 fallback) text file into lines.

    Example: ``read_txt(Path("resume.txt")).kind == "txt"``.
    """
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    lines: list[Line] = []
    for raw_line in text.splitlines():
        body, bullet = strip_bullet(clean_line(raw_line))
        if body:
            lines.append(Line(text=body, bullet=bullet))
    page_count = text.count("\f") + 1
    return IngestedDoc(path=str(path), kind="txt", lines=lines, meta=DocMeta(page_count=page_count))
