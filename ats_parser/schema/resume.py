"""Shared data model for ats-parser.

Extends the JSON Resume standard (https://jsonresume.org/schema) with
normalized ISO dates and the report types produced by the engine.

Example:
    >>> from ats_parser.schema.resume import Resume, WorkItem
    >>> r = Resume(name="Jane Doe", work=[WorkItem(title="Engineer", company="Acme",
    ...     start_iso="2020-01", end_iso=None)])
    >>> r.work[0].end_iso is None  # null means "present"
    True
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

ISO_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

Severity = Literal["error", "warning", "info"]
FieldStatus = Literal["match", "mismatch", "weak"]


def _check_iso(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    if not ISO_MONTH.match(value):
        raise ValueError(f"date must be YYYY-MM, got {value!r}")
    return value


IsoMonth = Annotated[str | None, AfterValidator(_check_iso)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=False)


class Contact(_Model):
    """Contact block. Example: ``Contact(email="a@b.com", phone="+971501234567")``."""

    email: str | None = None
    phone: str | None = None
    location: str | None = None
    url: str | None = None
    linkedin: str | None = None


class WorkItem(_Model):
    """One role. ``end_iso=None`` means the role is current.

    Example: ``WorkItem(title="Dev", company="Acme", start_iso="2021-03")``.
    """

    title: str | None = None
    company: str | None = None
    location: str | None = None
    start_iso: IsoMonth = None
    end_iso: IsoMonth = None
    bullets: list[str] = Field(default_factory=list)


class EducationItem(_Model):
    """One education entry. Example: ``EducationItem(degree="BSc", institution="MIT")``."""

    degree: str | None = None
    institution: str | None = None
    location: str | None = None
    start_iso: IsoMonth = None
    end_iso: IsoMonth = None


class Certification(_Model):
    """Certification. Example: ``Certification(name="AWS SAA", issuer="Amazon")``."""

    name: str
    issuer: str | None = None
    date_iso: IsoMonth = None


class Project(_Model):
    """Project entry. Example: ``Project(name="ats-parser", description="Parser")``."""

    name: str
    description: str | None = None
    url: str | None = None


class Resume(_Model):
    """Canonical resume. Example: ``Resume(name="Jane Doe", skills=["Python"])``."""

    name: str | None = None
    contact: Contact = Field(default_factory=Contact)
    summary: str | None = None
    skills: list[str] = Field(default_factory=list)
    work: list[WorkItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)


class ParseResult(_Model):
    """Output of one parser backend for one resume.

    Example: ``ParseResult(resume_id="r01", backend="heuristic", extracted=Resume())``.
    """

    resume_id: str
    backend: str
    extracted: Resume
    confidence: dict[str, float] = Field(default_factory=dict)
    raw_text: str = ""
    warnings: list[str] = Field(default_factory=list)


class FieldDiff(_Model):
    """Comparison of one field. Example: ``FieldDiff(expected="a", got="a", match=True)``."""

    expected: str | None
    got: str | None
    match: bool
    normalized_expected: str | None = None
    normalized_got: str | None = None
    status: FieldStatus = "mismatch"


class DiffReport(_Model):
    """Field-level diff vs ground truth.

    Example: ``DiffReport(resume_id="r01", backend="heuristic", per_field={},
    overall_accuracy=1.0, fields_ok=0, fields_total=0)``.
    """

    resume_id: str
    backend: str = "heuristic"
    per_field: dict[str, FieldDiff]
    overall_accuracy: float
    fields_ok: int
    fields_total: int


class Violation(_Model):
    """One linter finding. Example: ``Violation(rule_id="L001", severity="error",
    message="Table found", location="body")``."""

    rule_id: str
    severity: Severity
    message: str
    location: str


class LintReport(_Model):
    """Linter output. Example: ``LintReport(violations=[])``."""

    violations: list[Violation] = Field(default_factory=list)

    @property
    def rule_ids(self) -> list[str]:
        """Sorted unique rule ids. Example: ``LintReport().rule_ids == []``."""
        return sorted({v.rule_id for v in self.violations})


class ATSPreview(_Model):
    """Field-level ATS preview for one platform profile.

    Example: ``ATSPreview(platform="generic", fields_ok=11, fields_total=12,
    extracted=Resume(), diff=None, linter=LintReport())``.
    """

    platform: str
    fields_ok: int
    fields_total: int
    extracted: Resume
    diff: DiffReport | None
    linter: LintReport
    disclaimer: str = (
        "Verified field-level compatibility against the bundled parser backends. "
        "This is not a guarantee of any outcome in any specific ATS."
    )
