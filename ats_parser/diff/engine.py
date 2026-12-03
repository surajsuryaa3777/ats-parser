"""Field-level diff of an extracted resume against ground truth.

Required fields (per resume): name, email, phone, location, and for each ground-truth
work item title/company/start/end, for each education item degree/institution/start/end,
plus skills-section presence. Items are aligned by position.

Example:
    >>> from ats_parser.schema import Resume, Contact
    >>> from ats_parser.diff.engine import diff_resumes
    >>> gt = Resume(name="Jane Doe", contact=Contact(email="j@x.com"))
    >>> rep = diff_resumes(gt, Resume(name="JANE DOE", contact=Contact(email="J@x.com")), "r1")
    >>> (rep.per_field["name"].match, rep.per_field["email"].match)
    (True, True)
"""

from __future__ import annotations

from collections import defaultdict
from difflib import SequenceMatcher
from typing import Literal

from ats_parser.normalize.names import normalize_name
from ats_parser.normalize.phones import normalize_phone
from ats_parser.normalize.text import norm_key
from ats_parser.schema import DiffReport, FieldDiff, Resume
from ats_parser.schema.resume import FieldStatus

Comparator = Literal["text", "email", "phone", "date", "bool", "name"]
WEAK_RATIO = 0.8

REQUIRED_CATEGORIES = [
    "name",
    "email",
    "phone",
    "location",
    "work.title",
    "work.company",
    "work.start",
    "work.end",
    "education.degree",
    "education.institution",
    "education.start",
    "education.end",
    "skills_present",
]


def _norm(value: str | None, how: Comparator) -> str | None:
    if value is None or value == "":
        return None
    if how == "email":
        return value.strip().lower()
    if how == "phone":
        return normalize_phone(value) or norm_key(value)
    if how == "date":
        return value
    if how == "name":
        return norm_key(normalize_name(value))
    return norm_key(value)


def _status(ne: str | None, ng: str | None, how: Comparator) -> tuple[bool, FieldStatus]:
    if ne == ng:
        return True, "match"
    if ne and ng and how in ("text", "name"):
        ratio = SequenceMatcher(None, ne, ng).ratio()
        if ratio >= WEAK_RATIO or ne in ng or ng in ne:
            return False, "weak"
    return False, "mismatch"


def compare(expected: str | None, got: str | None, how: Comparator = "text") -> FieldDiff:
    """Compare one field after normalization.

    Example: ``compare("Acme, Inc.", "ACME Inc", "text").match`` -> ``True``.
    """
    ne, ng = _norm(expected, how), _norm(got, how)
    match, status = _status(ne, ng, how)
    return FieldDiff(
        expected=expected,
        got=got,
        match=match,
        normalized_expected=ne,
        normalized_got=ng,
        status=status,
    )


def category_of(field_key: str) -> str:
    """Map a field key to its category.

    Example: ``category_of("work[1].title") == "work.title"``.
    """
    if "[" in field_key:
        head, _, rest = field_key.partition("[")
        return f"{head}.{rest.split('].', 1)[1]}"
    return field_key


def diff_resumes(
    expected: Resume, got: Resume, resume_id: str, backend: str = "heuristic"
) -> DiffReport:
    """Diff extracted vs expected resume, field by field.

    Example: ``diff_resumes(gt, parsed, "r001").fields_ok``.
    """
    pf: dict[str, FieldDiff] = {}
    pf["name"] = compare(expected.name, got.name, "name")
    pf["email"] = compare(expected.contact.email, got.contact.email, "email")
    pf["phone"] = compare(expected.contact.phone, got.contact.phone, "phone")
    pf["location"] = compare(expected.contact.location, got.contact.location, "text")
    for i, w in enumerate(expected.work):
        g = got.work[i] if i < len(got.work) else None
        pf[f"work[{i}].title"] = compare(w.title, g.title if g else None)
        pf[f"work[{i}].company"] = compare(w.company, g.company if g else None)
        pf[f"work[{i}].start"] = compare(w.start_iso, g.start_iso if g else None, "date")
        end_exp = w.end_iso or "present"
        end_got = (g.end_iso or "present") if g and (g.start_iso or g.end_iso) else None
        pf[f"work[{i}].end"] = compare(end_exp, end_got, "date")
    for i, e in enumerate(expected.education):
        g2 = got.education[i] if i < len(got.education) else None
        pf[f"education[{i}].degree"] = compare(e.degree, g2.degree if g2 else None)
        pf[f"education[{i}].institution"] = compare(e.institution, g2.institution if g2 else None)
        pf[f"education[{i}].start"] = compare(e.start_iso, g2.start_iso if g2 else None, "date")
        pf[f"education[{i}].end"] = compare(e.end_iso, g2.end_iso if g2 else None, "date")
    exp_sk = "true" if expected.skills else "false"
    got_sk = "true" if got.skills else "false"
    pf["skills_present"] = compare(exp_sk, got_sk, "bool")
    # Fields absent from ground truth are not scored.
    scored = {k: v for k, v in pf.items() if v.expected is not None}
    ok = sum(1 for v in scored.values() if v.match)
    total = len(scored)
    return DiffReport(
        resume_id=resume_id,
        backend=backend,
        per_field=dict(sorted(scored.items())),
        overall_accuracy=round(ok / total, 6) if total else 1.0,
        fields_ok=ok,
        fields_total=total,
    )


def per_category(reports: list[DiffReport]) -> dict[str, dict[str, float | int]]:
    """Aggregate accuracy per field category across reports.

    Example: ``per_category([rep])["name"]["accuracy"]`` -> ``1.0``.
    """
    ok: dict[str, int] = defaultdict(int)
    tot: dict[str, int] = defaultdict(int)
    for r in reports:
        for key, fd in r.per_field.items():
            cat = category_of(key)
            tot[cat] += 1
            ok[cat] += int(fd.match)
    return {
        c: {"ok": ok[c], "total": tot[c], "accuracy": round(ok[c] / tot[c], 6)} for c in sorted(tot)
    }
