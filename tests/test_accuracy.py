"""Accuracy gate (Phase 7). Every number in report.json is re-derived here.

- overall >= 0.95 and per_field >= 0.90 for every required field, for every gated backend
- linter detection rate >= 0.95 on the 30-file bad corpus
- determinism == 1.0, and a fresh benchmark run is byte-identical to the committed report
- < 2 s per resume (heuristic backend, ingest included)

pyresparser is benchmarked and reported but not gated (decision of 2026-12-03): it does not
extract dates, locations or per-role companies.
"""

import json
import time
from pathlib import Path
from typing import Any

import pytest

from ats_parser.benchmark import GATED_BACKENDS, run_benchmark
from ats_parser.benchmark.runner import corpus_files
from ats_parser.diff import REQUIRED_CATEGORIES
from ats_parser.service import canonical_json, parse_file
from tests.conftest import CORPUS, ROOT

REPORT = ROOT / "report.json"
ALL_BACKENDS = ["heuristic", "tika", "pyresparser"]


@pytest.fixture(scope="module")
def committed() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(REPORT.read_text(encoding="utf-8"))
    return data


@pytest.fixture(scope="module")
def fresh() -> dict[str, Any]:
    return run_benchmark(ALL_BACKENDS)


def test_corpus_size(committed: dict[str, Any]) -> None:
    assert committed["corpus"]["ground_truths"] == 50
    assert committed["corpus"]["by_format"] == {"docx": 50, "pdf": 50}


def test_gated_backends_meet_thresholds(fresh: dict[str, Any]) -> None:
    for b in GATED_BACKENDS:
        sec = fresh["backends"][b]
        assert sec["overall"] >= 0.95, (b, sec["overall"])
        for cat in REQUIRED_CATEGORIES:
            assert sec["per_field"][cat]["accuracy"] >= 0.90, (b, cat, sec["per_field"][cat])
    assert fresh["gate"]["passed"], fresh["gate"]["failures"]


def test_linter_detection_rate(fresh: dict[str, Any]) -> None:
    assert fresh["linter"]["detection_rate"] >= 0.95


def test_determinism(fresh: dict[str, Any]) -> None:
    assert fresh["determinism"] == 1.0


def test_committed_report_is_reproducible(fresh: dict[str, Any]) -> None:
    assert canonical_json(fresh) == REPORT.read_text(encoding="utf-8")


def test_pyresparser_is_reported_not_gated(committed: dict[str, Any]) -> None:
    sec = committed["backends"]["pyresparser"]
    assert sec["gated"] is False
    assert "pyresparser" not in committed["gate"]["gated_backends"]


def test_under_two_seconds_per_resume() -> None:
    files: list[Path] = corpus_files(CORPUS)
    parse_file(files[0])  # warm-up: model/resource loading is a one-off cost
    worst = 0.0
    t_all = time.perf_counter()
    for f in files:
        t0 = time.perf_counter()
        parse_file(f)
        worst = max(worst, time.perf_counter() - t0)
    mean = (time.perf_counter() - t_all) / len(files)
    assert worst < 2.0 and mean < 2.0, (worst, mean)
