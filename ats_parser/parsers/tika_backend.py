"""Apache Tika backend (optional, ``ATS_ENABLE_TIKA``).

Tika's text extraction feeds the heuristic field extractor, which isolates how much
accuracy depends on the text extractor. Requires the ``tika`` extra and Java; run
``scripts/setup_tika.sh`` to fetch the server jar into ``.tika/``.

Example:
    >>> from ats_parser.parsers.tika_backend import text_to_doc
    >>> [ln.text for ln in text_to_doc("Jane Doe\\n\\n\\u2022 Built APIs", "x.pdf").lines]
    ['Jane Doe', 'Built APIs']
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from ats_parser.config import get_settings
from ats_parser.ingest.base import IngestedDoc, Line
from ats_parser.normalize.text import clean_line, strip_bullet
from ats_parser.parsers.base import ParserBackend, register
from ats_parser.parsers.heuristic import parse_resume
from ats_parser.schema import ParseResult, Resume

log = logging.getLogger(__name__)


def text_to_doc(text: str, path: str) -> IngestedDoc:
    """Turn Tika plain text into an :class:`IngestedDoc` (no layout metadata).

    Example: ``text_to_doc("A\\nB", "x.docx").kind == "docx"``.
    """
    lines: list[Line] = []
    for raw in text.splitlines():
        body, bullet = strip_bullet(clean_line(raw))
        if body:
            lines.append(Line(text=body, bullet=bullet))
    suffix = Path(path).suffix.lower().lstrip(".")
    kind: Any = suffix if suffix in ("docx", "pdf", "txt") else "txt"
    return IngestedDoc(path=path, kind=kind, lines=lines)


def _tika_parser() -> Any:
    jar = get_settings().tika_server_jar
    if jar and Path(jar).exists():
        # tika-python expects a URL and a sibling .md5 file (written by setup_tika.sh)
        os.environ.setdefault("TIKA_SERVER_JAR", Path(jar).resolve().as_uri())
        os.environ.setdefault("TIKA_PATH", str(Path(jar).resolve().parent))
        os.environ.setdefault("TIKA_LOG_PATH", str(Path(jar).resolve().parent))
    from tika import parser

    return parser


@register("tika")
class TikaBackend(ParserBackend):
    """Apache Tika text + heuristic fields."""

    name = "tika"

    def is_available(self) -> bool:
        """True if ``tika-python`` is importable."""
        try:
            import tika  # noqa: F401
        except ImportError:
            return False
        return True

    def parse(self, doc: IngestedDoc, resume_id: str) -> ParseResult:
        """Extract text with Tika, then fields heuristically. Example: ``b.parse(doc, "r1")``."""
        try:
            parsed = _tika_parser().from_file(doc.path)
        except (ImportError, OSError, RuntimeError) as exc:
            msg = f"tika failed: {type(exc).__name__}: {exc}"
            log.warning(msg)
            return ParseResult(
                resume_id=resume_id, backend=self.name, extracted=Resume(), warnings=[msg]
            )
        tdoc = text_to_doc(str(parsed.get("content") or ""), doc.path)
        resume, conf, warnings = parse_resume(tdoc)
        return ParseResult(
            resume_id=resume_id,
            backend=self.name,
            extracted=resume,
            confidence=conf,
            raw_text=tdoc.text,
            warnings=warnings,
        )
