"""High-level operations shared by the CLI and API.

Example:
    >>> from ats_parser.service import parse_file  # doctest: +SKIP
    >>> parse_file(Path("data/corpus/r001.pdf")).extracted.name  # doctest: +SKIP
    'Maria Lopez'
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from ats_parser.config import get_settings
from ats_parser.diff import diff_resumes
from ats_parser.ingest import load_document
from ats_parser.parsers.base import enabled_backends, get_backend
from ats_parser.schema import DiffReport, ParseResult, Resume

log = logging.getLogger(__name__)


def resume_id_for(path: Path) -> str:
    """Stable id from a file name. Example: ``resume_id_for(Path("x/r001.pdf")) == "r001"``."""
    return path.stem


def parse_file(path: Path, backend: str = "heuristic") -> ParseResult:
    """Ingest and parse one file with one backend.

    Example: ``parse_file(Path("cv.docx")).backend == "heuristic"``.
    """
    doc = load_document(path)
    result = get_backend(backend).parse(doc, resume_id_for(path))
    if not get_settings().log_pii:
        log.info("parsed %s with %s", resume_id_for(path), backend)
    return result


def resolve_backends(spec: str) -> list[str]:
    """Expand ``"all"`` to enabled backends, else a comma list.

    Example: ``resolve_backends("heuristic") == ["heuristic"]``.
    """
    if spec == "all":
        return enabled_backends()
    return [b.strip() for b in spec.split(",") if b.strip()]


def load_truth(path: Path) -> Resume:
    """Load a ground-truth JSON resume. Example: ``load_truth(Path("r001.json")).name``."""
    return Resume.model_validate_json(path.read_text(encoding="utf-8"))


def default_truth_for(path: Path) -> Path | None:
    """``data/ground_truth/<stem>.json`` if it exists.

    Example: ``default_truth_for(Path("data/corpus/r001.pdf"))``.
    """
    cand = get_settings().data_dir / "ground_truth" / f"{path.stem}.json"
    return cand if cand.exists() else None


def diff_file(path: Path, truth: Resume, backends: list[str]) -> list[DiffReport]:
    """Parse with each backend and diff against truth.

    Example: ``diff_file(Path("r001.pdf"), gt, ["heuristic"])[0].fields_ok``.
    """
    out = []
    for b in backends:
        pr = parse_file(path, b)
        out.append(diff_resumes(truth, pr.extracted, pr.resume_id, backend=b))
    return out


def canonical_json(payload: Any) -> str:
    """Deterministic JSON with sorted keys.

    Example: ``canonical_json({"b": 1, "a": 2})``.
    """
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
