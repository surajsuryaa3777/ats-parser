"""CLI contract tests."""

import json
from pathlib import Path

from typer.testing import CliRunner

from ats_parser.cli import app

runner = CliRunner()


def test_help() -> None:
    res = runner.invoke(app, ["--help"])
    assert res.exit_code == 0
    assert "parse" in res.output


def test_parse_json(corpus_files: list[Path]) -> None:
    res = runner.invoke(app, ["parse", str(corpus_files[0]), "--json"])
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert data["backend"] == "heuristic" and data["extracted"]["name"]


def test_diff_json(corpus_files: list[Path]) -> None:
    res = runner.invoke(app, ["diff", str(corpus_files[0]), "--json"])
    data = json.loads(res.output)
    assert "fields parsed" in data["summary"]["heuristic"]
    assert res.exit_code in (0, 1)


def test_failure_exits_nonzero(tmp_path: Path) -> None:
    bad = tmp_path / "x.rtf"
    bad.write_text("x")
    res = runner.invoke(app, ["parse", str(bad), "--json"])
    assert res.exit_code == 1
    assert json.loads(res.output)["error"] == "UnsupportedFormatError"
