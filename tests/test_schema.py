"""Schema tests."""

import json

import pytest
from pydantic import ValidationError

from ats_parser.schema import (
    ATSPreview,
    Contact,
    DiffReport,
    EducationItem,
    FieldDiff,
    LintReport,
    ParseResult,
    Resume,
    Violation,
    WorkItem,
)


def _resume() -> Resume:
    return Resume(
        name="Aisha Al-Mansoori",
        contact=Contact(email="aisha@example.com", phone="+971501234567", location="Dubai, UAE"),
        skills=["Python", "SQL"],
        work=[WorkItem(title="Data Analyst", company="Acme", start_iso="2020-01", end_iso=None)],
        education=[
            EducationItem(
                degree="BSc Computer Science",
                institution="UAE University",
                start_iso="2014-09",
                end_iso="2018-06",
            )
        ],
    )


def test_resume_roundtrip_is_stable() -> None:
    r = _resume()
    dumped = r.model_dump_json()
    assert Resume.model_validate_json(dumped) == r
    assert r.model_dump_json() == dumped


def test_end_null_means_present() -> None:
    assert _resume().work[0].end_iso is None


@pytest.mark.parametrize("bad", ["2020", "2020-13", "01/2020", "2020-1"])
def test_dates_must_be_iso_month(bad: str) -> None:
    with pytest.raises(ValidationError):
        WorkItem(start_iso=bad)


def test_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        Resume.model_validate({"name": "x", "ats_score": 99})


def test_reports_construct() -> None:
    r = _resume()
    pr = ParseResult(resume_id="r01", backend="heuristic", extracted=r)
    diff = DiffReport(
        resume_id="r01",
        per_field={"name": FieldDiff(expected="a", got="a", match=True, status="match")},
        overall_accuracy=1.0,
        fields_ok=1,
        fields_total=1,
    )
    lint = LintReport(
        violations=[Violation(rule_id="L001", severity="error", message="table", location="body")]
    )
    prev = ATSPreview(
        platform="generic",
        fields_ok=1,
        fields_total=1,
        extracted=pr.extracted,
        diff=diff,
        linter=lint,
    )
    assert lint.rule_ids == ["L001"]
    assert "guarantee" in prev.disclaimer
    assert "score" not in json.loads(prev.model_dump_json())
