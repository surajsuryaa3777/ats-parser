"""Compatibility matrix: export profile x field, measured by export -> re-parse -> diff.

For each ground truth and each profile, the resume is exported to DOCX and to PDF
(LibreOffice, one batch call) and re-parsed by each backend. Cells are field-level
accuracies. This measures how reliably ats-parser's own exports are read back by the
bundled parsers; it says nothing about any vendor's ATS.

Example:
    >>> from ats_parser.benchmark.compat import build_matrix  # doctest: +SKIP
    >>> build_matrix(["heuristic"])["matrix"]["heuristic"]["workday"]["name"]  # doctest: +SKIP
    1.0
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ats_parser.config import get_settings
from ats_parser.diff import REQUIRED_CATEGORIES, diff_resumes, per_category
from ats_parser.export.docx_writer import write_docx
from ats_parser.export.profiles import load_profile, profile_ids
from ats_parser.ingest import load_document
from ats_parser.parsers.base import get_backend
from ats_parser.schema import DiffReport, Resume


def _batch_pdf(docx_files: list[Path], outdir: Path, chunk: int = 40) -> None:
    """Convert in chunks (one LibreOffice start per chunk); retry any file that is missing."""
    soffice = shutil.which(get_settings().soffice_bin)
    if soffice is None:
        raise RuntimeError("LibreOffice not found")

    def run(files: list[Path]) -> None:
        with tempfile.TemporaryDirectory() as prof:
            subprocess.run(
                [
                    soffice,
                    f"-env:UserInstallation={Path(prof).as_uri()}",
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(outdir),
                    *map(str, files),
                ],
                check=False,
                capture_output=True,
                timeout=1800,
            )

    for i in range(0, len(docx_files), chunk):
        run(docx_files[i : i + chunk])
    missing = [p for p in docx_files if not (outdir / f"{p.stem}.pdf").exists()]
    for p in missing:
        run([p])
    still = [p.name for p in docx_files if not (outdir / f"{p.stem}.pdf").exists()]
    if still:
        raise RuntimeError(f"LibreOffice failed to convert: {still[:5]}")


def build_matrix(backends: list[str], gt_dir: Path | None = None) -> dict[str, Any]:
    """Compute the profile x field matrix for the given backends.

    Example: ``build_matrix(["heuristic"])["profiles"]``.
    """
    gt_dir = gt_dir or get_settings().data_dir / "ground_truth"
    truths = {
        p.stem: Resume.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted(gt_dir.glob("*.json"))
    }
    profiles = profile_ids()
    out: dict[str, Any] = {b: {} for b in backends}
    totals: dict[str, Any] = {b: {} for b in backends}
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        docx_files: list[tuple[str, str, Path]] = []
        for pid in profiles:
            prof = load_profile(pid)
            for rid, resume in truths.items():
                path = write_docx(resume, prof, tmpdir / f"{rid}.{pid}.docx")
                docx_files.append((pid, rid, path))
        _batch_pdf([p for _, _, p in docx_files], tmpdir)
        for b in backends:
            backend = get_backend(b)
            for pid in profiles:
                reps: list[DiffReport] = []
                for p_id, rid, path in docx_files:
                    if p_id != pid:
                        continue
                    for f in (path, path.with_suffix(".pdf")):
                        pr = backend.parse(load_document(f), rid)
                        reps.append(diff_resumes(truths[rid], pr.extracted, rid, backend=b))
                cats = per_category(reps)
                out[b][pid] = {c: cats[c]["accuracy"] for c in REQUIRED_CATEGORIES if c in cats}
                ok = sum(r.fields_ok for r in reps)
                tot = sum(r.fields_total for r in reps)
                totals[b][pid] = {
                    "fields_ok": ok,
                    "fields_total": tot,
                    "summary": f"{ok}/{tot} fields parsed",
                }
    return {
        "what": "export -> re-parse -> diff, per profile and field (DOCX + PDF)",
        "ground_truths": len(truths),
        "profiles": profiles,
        "fields": REQUIRED_CATEGORIES,
        "matrix": out,
        "totals": totals,
    }


def matrix_markdown(data: dict[str, Any], backend: str) -> str:
    """Render one backend's matrix as a Markdown table (percentages).

    Example: ``matrix_markdown(build_matrix(["heuristic"]), "heuristic")``.
    """
    fields = data["fields"]
    head = "| Profile | " + " | ".join(fields) + " | Fields parsed |"
    sep = "|" + "---|" * (len(fields) + 2)
    rows = [head, sep]
    for pid in data["profiles"]:
        cells = [f"{data['matrix'][backend][pid].get(f, 0.0) * 100:.0f}%" for f in fields]
        rows.append(
            f"| {pid} | " + " | ".join(cells) + f" | {data['totals'][backend][pid]['summary']} |"
        )
    return "\n".join(rows) + "\n"
