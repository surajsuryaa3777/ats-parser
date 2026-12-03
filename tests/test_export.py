"""Export profiles, ATS-safe writer, LibreOffice PDF and round-trip self-consistency."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from ats_parser.cli import app
from ats_parser.export import load_profile, profile_ids, roundtrip, write_docx
from ats_parser.export.profiles import Profile
from ats_parser.ingest import load_document
from ats_parser.linter import lint_document
from ats_parser.service import load_truth
from tests.conftest import GT

PROFILES = ["bayt", "greenhouse", "icims", "linkedin", "taleo", "workday"]


def test_all_six_profiles_load() -> None:
    assert profile_ids() == PROFILES
    for pid in PROFILES:
        p = load_profile(pid)
        assert p.columns == 1 and p.tables is False and p.max_pages <= 2


def test_profile_rejects_unsafe_settings() -> None:
    raw = load_profile("workday").model_dump()
    with pytest.raises(ValidationError):
        Profile.model_validate({**raw, "font": "Comic Sans MS"})
    with pytest.raises(ValidationError):
        Profile.model_validate({**raw, "headings": {**raw["headings"], "experience": "My Journey"}})
    with pytest.raises(ValidationError):
        Profile.model_validate({**raw, "columns": 2})


@pytest.mark.parametrize("pid", PROFILES)
def test_roundtrip_self_consistency(pid: str, tmp_path: Path) -> None:
    """Export -> re-parse -> diff must reach >= 95% for DOCX and PDF."""
    for rid in ("r002", "r006"):
        reports = roundtrip(load_truth(GT / f"{rid}.json"), pid, tmp_path, rid)
        assert len(reports) == 2
        ok = sum(r.fields_ok for r in reports)
        total = sum(r.fields_total for r in reports)
        assert ok / total >= 0.95, [r.per_field for r in reports if r.fields_ok < r.fields_total]
        for path in tmp_path.glob(f"{rid}.{pid}.*"):
            assert lint_document(load_document(path)).violations == [], path.name


@pytest.mark.parametrize("pid", PROFILES)
def test_writer_does_not_add_content(pid: str, tmp_path: Path) -> None:
    """Every word in an export comes from the source resume, a heading, or a date word."""
    import re

    r = load_truth(GT / "r003.json")
    profile = load_profile(pid)
    path = write_docx(r, profile, tmp_path / "x.docx")

    def words(s: str) -> set[str]:
        return set(re.findall(r"[a-z]+", s.lower()))

    allowed = words(r.model_dump_json()) | words(" ".join(profile.headings.values()))
    allowed |= words(
        "present january february march april may june july august september "
        "october november december jan feb mar apr jun jul aug sep oct nov dec"
    )
    assert words(load_document(path).text) <= allowed


def test_cli_export_verify(tmp_path: Path) -> None:
    res = CliRunner().invoke(
        app,
        [
            "export",
            str(GT / "r004.json"),
            "-p",
            "taleo",
            "-f",
            "docx",
            "-o",
            str(tmp_path),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert data["files"][0]["roundtrip"] == "17/17 fields parsed"
    assert data["files"][0]["lint"] == []
