"""Document readers. Use :func:`load_document` for any supported file.

Example:
    >>> from ats_parser.ingest import load_document  # doctest: +SKIP
    >>> load_document(Path("resume.pdf")).kind  # doctest: +SKIP
    'pdf'
"""

from __future__ import annotations

from pathlib import Path

from ats_parser.ingest.base import DocMeta, ImageInfo, IngestedDoc, Line


class UnsupportedFormatError(ValueError):
    """Raised for file types other than DOCX, PDF and TXT."""


def load_document(path: Path) -> IngestedDoc:
    """Dispatch to the right reader by extension.

    Example: ``load_document(Path("cv.txt")).kind == "txt"``.
    """
    suffix = path.suffix.lower()
    if suffix == ".docx":
        from ats_parser.ingest.docx_reader import read_docx

        return read_docx(path)
    if suffix == ".pdf":
        from ats_parser.ingest.pdf_reader import read_pdf

        return read_pdf(path)
    if suffix in (".txt", ".text", ".md"):
        from ats_parser.ingest.txt_reader import read_txt

        return read_txt(path)
    raise UnsupportedFormatError(f"unsupported file type: {suffix or path.name}")


__all__ = ["DocMeta", "ImageInfo", "IngestedDoc", "Line", "UnsupportedFormatError", "load_document"]
