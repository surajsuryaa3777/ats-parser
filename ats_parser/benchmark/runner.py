"""Corpus benchmark: field accuracy per backend, linter detection, determinism.

The report is deterministic (no timestamps or timings) so it can be committed and
re-checked byte for byte. Timing is measured separately by the tests.

Gate (Phase 7): every *gated* backend needs overall >= 0.95 and every required field
category >= 0.90; linter detection >= 0.95; determinism == 1.0. pyresparser is reported
but not gated: it does not extract dates, locations or per-role companies (decision
recorded 2026-12-03).

Example:
    >>> from ats_parser.benchmark.runner import GATED_BACKENDS
    >>> GATED_BACKENDS
    ('heuristic', 'tika')
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from ats_parser import __version__
from ats_parser.config import get_settings
from ats_parser.diff import REQUIRED_CATEGORIES, diff_resumes, per_category
from ats_parser.ingest import load_document
from ats_parser.linter import lint_document
from ats_parser.parsers.base import get_backend
from ats_parser.schema import DiffReport, Resume

log = logging.getLogger(__name__)

GATED_BACKENDS = ("heuristic", "tika")
OVERALL_MIN = 0.95
PER_FIELD_MIN = 0.90
LINTER_MIN = 0.95


def _digest(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def corpus_files(corpus_dir: Path) -> list[Path]:
    """Sorted DOCX/PDF files. Example: ``len(corpus_files(Path("data/corpus")))``."""
    return sorted(p for p in corpus_dir.iterdir() if p.suffix in (".docx", ".pdf"))


def bench_backend(
    backend: str, files: list[Path], truths: dict[str, Resume], check_determinism: bool = True
) -> tuple[dict[str, Any], bool]:
    """Benchmark one backend; returns (section, deterministic).

    Example: ``bench_backend("heuristic", files, truths)[0]["overall"]``.
    """
    b = get_backend(backend)
    if backend == "pyresparser":
        from ats_parser.parsers.pyresparser_backend import prefetch

        prefetch(files)
    reports: list[DiffReport] = []
    per_file: dict[str, str] = {}
    deterministic = True
    for f in files:
        doc = load_document(f)
        pr = b.parse(doc, f.stem)
        if check_determinism:
            again = b.parse(load_document(f), f.stem)
            if _digest(pr.model_dump(mode="json")) != _digest(again.model_dump(mode="json")):
                deterministic = False
                log.warning("non-deterministic output: %s %s", backend, f.name)
        rep = diff_resumes(truths[f.stem], pr.extracted, f.stem, backend=backend)
        reports.append(rep)
        per_file[f.name] = f"{rep.fields_ok}/{rep.fields_total}"
    ok = sum(r.fields_ok for r in reports)
    total = sum(r.fields_total for r in reports)
    cats = per_category(reports)
    by_format: dict[str, dict[str, Any]] = {}
    for fmt in ("docx", "pdf"):
        sub = [r for r, f in zip(reports, files, strict=True) if f.suffix == f".{fmt}"]
        s_ok, s_tot = sum(r.fields_ok for r in sub), sum(r.fields_total for r in sub)
        by_format[fmt] = {
            "ok": s_ok,
            "total": s_tot,
            "accuracy": round(s_ok / s_tot, 6) if s_tot else 0.0,
        }
    failing = sorted(
        {k for r in reports for k, v in r.per_field.items() if not v.match},
    )
    section = {
        "gated": backend in GATED_BACKENDS,
        "fields_ok": ok,
        "fields_total": total,
        "overall": round(ok / total, 6) if total else 0.0,
        "summary": f"{ok}/{total} fields parsed",
        "per_field": cats,
        "by_format": by_format,
        "files": per_file,
        "failing_field_keys": failing[:200],
    }
    return section, deterministic


def bench_linter(bad_dir: Path) -> dict[str, Any]:
    """Linter detection on the bad corpus. Example: ``bench_linter(p)["detection_rate"]``."""
    manifest = json.loads((bad_dir / "manifest.json").read_text(encoding="utf-8"))
    detected = exact = 0
    misses: dict[str, Any] = {}
    for case in manifest:
        got = lint_document(load_document(bad_dir / case["file"])).rule_ids
        expected = case["expected"]
        detected += set(expected) <= set(got)
        exact += got == expected
        if got != expected:
            misses[case["file"]] = {"expected": expected, "got": got}
    n = len(manifest)
    return {
        "files": n,
        "detection_rate": round(detected / n, 6),
        "exact_match_rate": round(exact / n, 6),
        "mismatches": misses,
    }


def run_benchmark(
    backends: list[str],
    corpus_dir: Path | None = None,
    gt_dir: Path | None = None,
    bad_dir: Path | None = None,
) -> dict[str, Any]:
    """Run the full benchmark and evaluate the gate.

    Example: ``run_benchmark(["heuristic"])["gate"]["passed"]``.
    """
    data = get_settings().data_dir
    corpus_dir = corpus_dir or data / "corpus"
    gt_dir = gt_dir or data / "ground_truth"
    bad_dir = bad_dir or data / "bad_corpus"
    files = corpus_files(corpus_dir)
    truths = {
        p.stem: Resume.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted(gt_dir.glob("*.json"))
    }
    files = [f for f in files if f.stem in truths]
    sections: dict[str, Any] = {}
    det_all = True
    for b in backends:
        section, det = bench_backend(b, files, truths)
        sections[b] = section
        det_all = det_all and det
    linter = bench_linter(bad_dir)
    reasons: list[str] = []
    for b, sec in sections.items():
        if not sec["gated"]:
            continue
        if sec["overall"] < OVERALL_MIN:
            reasons.append(f"{b}: overall {sec['overall']:.4f} < {OVERALL_MIN}")
        for cat in REQUIRED_CATEGORIES:
            acc = sec["per_field"].get(cat, {}).get("accuracy", 0.0)
            if acc < PER_FIELD_MIN:
                reasons.append(f"{b}: {cat} {acc:.4f} < {PER_FIELD_MIN}")
    if linter["detection_rate"] < LINTER_MIN:
        reasons.append(f"linter detection {linter['detection_rate']} < {LINTER_MIN}")
    if not det_all:
        reasons.append("determinism < 1.0")
    missing_gated = [b for b in GATED_BACKENDS if b not in sections]
    reasons.extend(f"{b}: gated backend not run" for b in missing_gated)
    return {
        "tool": "ats-parser",
        "version": __version__,
        "claim": "verified field-level compatibility (field counts, not a score)",
        "corpus": {
            "ground_truths": len({f.stem for f in files}),
            "files": len(files),
            "by_format": {
                fmt: sum(1 for f in files if f.suffix == f".{fmt}") for fmt in ("docx", "pdf")
            },
        },
        "required_fields": REQUIRED_CATEGORIES,
        "backends": sections,
        "linter": linter,
        "determinism": 1.0 if det_all else 0.0,
        "gate": {
            "gated_backends": list(GATED_BACKENDS),
            "overall_min": OVERALL_MIN,
            "per_field_min": PER_FIELD_MIN,
            "linter_min": LINTER_MIN,
            "passed": not reasons,
            "failures": reasons,
        },
    }
