"""Backend registry, pyresparser plumbing (fake runner), tika text path, commercial stubs."""

import json
import sys
from pathlib import Path

import pytest

from ats_parser.config import get_settings
from ats_parser.diff import diff_resumes
from ats_parser.ingest import load_document
from ats_parser.parsers import pyresparser_backend as prb
from ats_parser.parsers.base import available_backends, enabled_backends, get_backend
from ats_parser.parsers.heuristic import parse_resume
from ats_parser.parsers.tika_backend import text_to_doc
from ats_parser.service import load_truth
from tests.conftest import CORPUS, GT

FAKE_RUNNER = """
import json, sys
for p in sys.argv[1:]:
    print(json.dumps({"path": p, "ok": True, "data": {
        "name": "Maria Lopez", "email": "maria.lopez@example.com",
        "mobile_number": "512-555-0142", "skills": ["Go", "Python", "Go"],
        "designation": ["Senior Software Engineer", "Software Engineer"],
        "degree": ["Bachelor of Science in Computer Science"], "college_name": None}}))
"""


@pytest.fixture
def fake_pyresparser(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = tmp_path / "runner.py"
    runner.write_text(FAKE_RUNNER)
    monkeypatch.setattr(prb, "RUNNER", runner)
    monkeypatch.setattr(get_settings(), "pyresparser_python", Path(sys.executable))
    prb._CACHE.clear()


def test_registry() -> None:
    assert set(available_backends()) >= {
        "heuristic",
        "pyresparser",
        "tika",
        "textkernel",
        "daxtra",
        "rchilli",
    }
    assert enabled_backends()[0] == "heuristic"


def test_commercial_stubs_are_noops_without_keys() -> None:
    doc = load_document(CORPUS / "r001.docx")
    for name in ("textkernel", "daxtra", "rchilli"):
        b = get_backend(name)
        assert not b.is_available()
        res = b.parse(doc, "r001")
        assert res.extracted.name is None and "API key not set" in res.warnings[0]


def test_pyresparser_mapping_and_diff(fake_pyresparser: None) -> None:
    doc = load_document(CORPUS / "r001.pdf")
    res = get_backend("pyresparser").parse(doc, "r001")
    r = res.extracted
    assert r.contact.phone == "+15125550142"
    assert r.skills == ["Go", "Python"]
    assert [w.title for w in r.work] == ["Senior Software Engineer", "Software Engineer"]
    rep = diff_resumes(load_truth(GT / "r001.json"), r, "r001", backend="pyresparser")
    assert rep.per_field["name"].match and rep.per_field["work[0].title"].match
    assert not rep.per_field["work[0].start"].match  # pyresparser has no dates
    assert rep.fields_ok < rep.fields_total


def test_pyresparser_failure_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = tmp_path / "r.py"
    runner.write_text(
        "import json,sys\nfor p in sys.argv[1:]: print(json.dumps({'path': p, 'ok': False, "
        "'error': 'Boom'}))\n"
    )
    monkeypatch.setattr(prb, "RUNNER", runner)
    monkeypatch.setattr(get_settings(), "pyresparser_python", Path(sys.executable))
    prb._CACHE.clear()
    res = get_backend("pyresparser").parse(load_document(CORPUS / "r002.pdf"), "r002")
    assert res.warnings == ["pyresparser failed: Boom"]


def test_cli_cross_backend_diff(fake_pyresparser: None) -> None:
    from typer.testing import CliRunner

    from ats_parser.cli import app

    res = CliRunner().invoke(
        app, ["diff", str(CORPUS / "r001.pdf"), "-b", "heuristic,pyresparser", "--json"]
    )
    data = json.loads(res.output)
    assert set(data["backends"]) == {"heuristic", "pyresparser"}
    assert data["summary"]["heuristic"] == "17/17 fields parsed"
    assert data["per_category"]["pyresparser"]["work.start"]["accuracy"] == 0.0


def test_tika_text_path_uses_heuristic_fields() -> None:
    text = "Jane Doe\njane@example.com | +1 415 555 0132 | Austin, TX\n\nSKILLS\nGo, Python\n"
    resume, _, _ = parse_resume(text_to_doc(text, "cv.pdf"))
    assert resume.name == "Jane Doe" and resume.skills == ["Go", "Python"]
