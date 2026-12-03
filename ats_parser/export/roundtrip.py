"""Export -> re-parse -> diff (self-consistency of exports).

Example:
    >>> from ats_parser.export.roundtrip import roundtrip  # doctest: +SKIP
    >>> [r.overall_accuracy for r in roundtrip(resume, "workday", Path("out"))]  # doctest: +SKIP
    [1.0, 1.0]
"""

from __future__ import annotations

from pathlib import Path

from ats_parser.diff import diff_resumes
from ats_parser.export.docx_writer import write_docx
from ats_parser.export.pdf import docx_to_pdf
from ats_parser.export.profiles import load_profile
from ats_parser.ingest import load_document
from ats_parser.parsers.base import get_backend
from ats_parser.schema import DiffReport, Resume


def export_resume(
    resume: Resume,
    profile_id: str,
    outdir: Path,
    stem: str,
    formats: tuple[str, ...] = ("docx", "pdf"),
) -> list[Path]:
    """Write the resume in the requested formats; returns the written paths.

    Example: ``export_resume(r, "greenhouse", Path("out"), "jane")``.
    """
    profile = load_profile(profile_id)
    docx_path = write_docx(resume, profile, outdir / f"{stem}.{profile_id}.docx")
    out: list[Path] = []
    if "docx" in formats:
        out.append(docx_path)
    if "pdf" in formats:
        out.append(docx_to_pdf(docx_path, outdir))
    if "docx" not in formats:
        docx_path.unlink()
    return out


def roundtrip(
    resume: Resume,
    profile_id: str,
    outdir: Path,
    stem: str = "roundtrip",
    backend: str = "heuristic",
) -> list[DiffReport]:
    """Export DOCX+PDF, re-parse each, and diff against the source resume.

    Example: ``min(r.overall_accuracy for r in roundtrip(r, "taleo", Path("out"))) >= 0.95``.
    """
    reports = []
    for path in export_resume(resume, profile_id, outdir, stem):
        parsed = get_backend(backend).parse(load_document(path), stem)
        reports.append(
            diff_resumes(resume, parsed.extracted, f"{stem}:{path.suffix[1:]}", backend=backend)
        )
    return reports
