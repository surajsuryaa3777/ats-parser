"""Common ingest model shared by DOCX, PDF and TXT readers.

Example:
    >>> from ats_parser.ingest.base import Line
    >>> Line(text="EXPERIENCE", bold=True).is_caps
    True
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Region = Literal["body", "header", "footer", "table", "textbox"]
Kind = Literal["docx", "pdf", "txt"]


class Line(BaseModel):
    """One visual line / paragraph with light styling info."""

    text: str
    bold: bool = False
    size: float | None = None
    page: int = 1
    top: float | None = Field(default=None, description="Vertical position as page fraction.")
    region: Region = "body"
    style: str | None = None
    bullet: bool = False

    @property
    def is_caps(self) -> bool:
        """True when all cased letters are upper. Example: ``Line(text="SKILLS").is_caps``."""
        letters = [c for c in self.text if c.isalpha()]
        return bool(letters) and all(c.isupper() for c in letters)


class ImageInfo(BaseModel):
    """An embedded image with simple measurements."""

    width_in: float
    height_in: float
    text_like: bool = Field(description="High-contrast, mostly-blank pixels (text baked in).")
    region: Region = "body"
    page: int = 1


class DocMeta(BaseModel):
    """Structural facts used by the linter. All lists sorted for determinism."""

    page_count: int = 1
    tables: int = 0
    columns: int = 1
    text_boxes: int = 0
    images: list[ImageInfo] = Field(default_factory=list)
    fonts: list[str] = Field(default_factory=list)
    header_text: str = ""
    footer_text: str = ""
    shapes: int = 0


class IngestedDoc(BaseModel):
    """Reader output: ordered lines plus structural metadata."""

    path: str
    kind: Kind
    lines: list[Line]
    meta: DocMeta = Field(default_factory=DocMeta)
    warnings: list[str] = Field(default_factory=list)

    def parse_lines(self) -> list[Line]:
        """Lines a typical parser reads: body, tables and text boxes, not header/footer.

        Example: ``IngestedDoc(path="x", kind="txt", lines=[]).parse_lines() == []``.
        """
        return [ln for ln in self.lines if ln.region not in ("header", "footer") and ln.text]

    @property
    def text(self) -> str:
        """Plain text of all parse lines. Example: ``doc.text.splitlines()[0]``."""
        return "\n".join(ln.text for ln in self.parse_lines())
