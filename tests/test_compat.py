"""The committed compatibility matrix must be reproducible."""

from ats_parser.benchmark.compat import build_matrix
from ats_parser.service import canonical_json
from tests.conftest import ROOT


def test_compatibility_matrix_reproducible() -> None:
    fresh = build_matrix(["heuristic", "tika"])
    assert canonical_json(fresh) == (ROOT / "compatibility.json").read_text(encoding="utf-8")
    for pid in fresh["profiles"]:
        tot = fresh["totals"]["heuristic"][pid]
        assert tot["fields_ok"] / tot["fields_total"] >= 0.95
