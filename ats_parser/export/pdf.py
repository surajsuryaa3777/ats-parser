"""PDF export through LibreOffice headless (``soffice --headless --convert-to pdf``).

Example:
    >>> from ats_parser.export.pdf import docx_to_pdf  # doctest: +SKIP
    >>> docx_to_pdf(Path("out/cv.docx"), Path("out"))  # doctest: +SKIP
    PosixPath('out/cv.pdf')
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from ats_parser.config import get_settings


class PdfExportError(RuntimeError):
    """LibreOffice is missing or the conversion failed."""


def docx_to_pdf(docx_path: Path, outdir: Path, timeout_s: int = 120) -> Path:
    """Convert one DOCX to PDF with LibreOffice; never hand-rolls PDF.

    A private LibreOffice profile dir is used so parallel calls do not collide.
    Example: ``docx_to_pdf(Path("a.docx"), Path("out")).suffix == ".pdf"``.
    """
    soffice = shutil.which(get_settings().soffice_bin)
    if soffice is None:
        raise PdfExportError(f"LibreOffice binary {get_settings().soffice_bin!r} not found")
    outdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as profile_dir:
        cmd = [
            soffice,
            f"-env:UserInstallation={Path(profile_dir).as_uri()}",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(outdir),
            str(docx_path),
        ]
        proc = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    out = outdir / f"{docx_path.stem}.pdf"
    if proc.returncode != 0 or not out.exists():
        raise PdfExportError(f"soffice failed ({proc.returncode}): {proc.stderr[-300:]}")
    return out
