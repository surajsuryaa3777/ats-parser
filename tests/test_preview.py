"""ATS Preview tests."""

import json
import re
from pathlib import Path

from typer.testing import CliRunner

from ats_parser.cli import app
from ats_parser.ingest import load_document
from ats_parser.preview import build_preview, render_html
from ats_parser.service import load_truth
from tests.conftest import CORPUS, GT, ROOT


def test_preview_with_truth_is_self_contained_and_deterministic() -> None:
    doc = load_document(CORPUS / "r002.pdf")
    bundle = build_preview(doc, "r002", ["heuristic"], load_truth(GT / "r002.json"), "workday")
    html1 = render_html(bundle)
    html2 = render_html(
        build_preview(doc, "r002", ["heuristic"], load_truth(GT / "r002.json"), "workday")
    )
    assert html1 == html2
    assert "<style>" in html1 and "<script" not in html1
    assert not re.search(r"(src|href)=\"https?://", html1)
    assert "21/21</b> fields parsed" in html1
    assert "✅" in html1 and "Raw text seen by heuristic" in html1
    assert "guarantee" in html1 and "score" not in html1.replace("not a score", "")


def test_preview_without_truth_flags_missing_fields() -> None:
    doc = load_document(ROOT / "data" / "bad_corpus" / "b05_header_contact.docx")
    bundle = build_preview(doc, "b05", ["heuristic"])
    p = bundle.previews[0]
    assert p.diff is not None
    assert p.diff.per_field["email"].status == "mismatch"
    assert p.linter.rule_ids == ["L003"]
    html = render_html(bundle)
    assert "❌" in html and "L003" in html and "missing" in html


def test_preview_weak_status_rendered() -> None:
    from ats_parser.schema import Contact, Resume

    doc = load_document(CORPUS / "r001.docx")
    truth = load_truth(GT / "r001.json")
    truth = truth.model_copy(
        update={
            "contact": Contact(**{**truth.contact.model_dump(), "location": "Austin, Texas, USA"})
        }
    )
    p = build_preview(doc, "r001", ["heuristic"], truth).previews[0]
    assert p.diff is not None and p.diff.per_field["location"].status == "weak"
    assert isinstance(p.extracted, Resume)


def test_cli_preview(tmp_path: Path) -> None:
    out = tmp_path / "p.html"
    res = CliRunner().invoke(
        app,
        [
            "preview",
            str(CORPUS / "r003.docx"),
            "-t",
            str(GT / "r003.json"),
            "-o",
            str(out),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["summary"]["heuristic"] == "21/21 fields parsed"
    assert out.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
