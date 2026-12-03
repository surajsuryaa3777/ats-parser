"""Linter tests: the bad corpus must yield exactly its injected violations."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ats_parser.cli import app
from ats_parser.ingest import load_document
from ats_parser.ingest.base import DocMeta, ImageInfo, IngestedDoc, Line
from ats_parser.linter import RULES, lint_document
from ats_parser.linter.rules import normalize_font
from tests.conftest import ROOT

BAD = ROOT / "data" / "bad_corpus"
MANIFEST = json.loads((BAD / "manifest.json").read_text())


def test_manifest_has_30_files_covering_all_rules() -> None:
    assert len(MANIFEST) == 30
    covered = {r for case in MANIFEST for r in case["expected"]}
    assert covered == set(RULES)
    assert all(case["expected"] for case in MANIFEST)


@pytest.mark.parametrize("case", MANIFEST, ids=[c["file"] for c in MANIFEST])
def test_bad_corpus_exact(case: dict[str, object]) -> None:
    report = lint_document(load_document(BAD / str(case["file"])))
    assert report.rule_ids == case["expected"]


def test_detection_rate() -> None:
    hits = 0
    for case in MANIFEST:
        got = set(lint_document(load_document(BAD / case["file"])).rule_ids)
        hits += set(case["expected"]) <= got
    assert hits / len(MANIFEST) >= 0.95


def test_clean_corpus_has_no_violations(corpus_files: list[Path]) -> None:
    for f in corpus_files:
        assert lint_document(load_document(f)).violations == [], f.name


def test_lint_is_deterministic() -> None:
    f = BAD / "b27_table_icons_font.docx"
    a = lint_document(load_document(f)).model_dump_json()
    assert a == lint_document(load_document(f)).model_dump_json()


def _doc(**meta: object) -> IngestedDoc:
    lines = [Line(text="Jane Doe"), Line(text="jane@example.com | +1 415 555 0132")]
    return IngestedDoc(path="x", kind="docx", lines=lines, meta=DocMeta.model_validate(meta))


def test_unit_rules() -> None:
    assert lint_document(_doc()).rule_ids == []
    assert lint_document(_doc(page_count=3)).rule_ids == ["L010"]
    assert lint_document(_doc(text_boxes=1)).rule_ids == ["L012"]
    assert lint_document(_doc(fonts=["Liberation Sans", "Papyrus"])).rule_ids == ["L011"]
    img = ImageInfo(width_in=0.2, height_in=0.2, text_like=False)
    bar = ImageInfo(width_in=1.25, height_in=0.1, text_like=False)
    txt = ImageInfo(width_in=4.0, height_in=0.4, text_like=True)
    assert lint_document(_doc(images=[img])).rule_ids == ["L004"]
    assert lint_document(_doc(images=[bar])).rule_ids == ["L008"]
    assert lint_document(_doc(images=[txt])).rule_ids == ["L009"]
    assert normalize_font("Carlito") == "Calibri"


def test_cli_lint_json() -> None:
    res = CliRunner().invoke(app, ["lint", str(BAD / "b01_table.docx"), "--json"])
    assert res.exit_code == 1
    assert json.loads(res.output)["rule_ids"] == ["L001"]
