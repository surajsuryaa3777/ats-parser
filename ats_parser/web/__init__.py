"""Browser UI: upload a resume, pick a target ATS profile, see what a parser reads,
and download the profile-driven ATS-safe export.

The page (``GET /``) is static HTML; ``POST /check`` does the work. Nothing is stored:
uploads live in a temp dir for the length of the request. The "corrected version" is the
existing export (``ats_parser.export``): same content, reformatted with standard headings.
It never adds, invents or rewrites text.

Example:
    >>> from ats_parser.web import plain_finding
    >>> plain_finding("L001")["fixed"]
    True
"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from ats_parser.config import get_settings
from ats_parser.export import export_resume, load_profile, profile_ids
from ats_parser.ingest import load_document
from ats_parser.linter.rules import RULES
from ats_parser.preview import build_preview
from ats_parser.schema import ATSPreview

STATIC_DIR = Path(__file__).resolve().parent / "static"
BACKEND = "heuristic"

# Plain-language version of each linter rule, and whether the export removes the problem.
_PLAIN: dict[str, tuple[str, str, bool]] = {
    "L001": (
        "Your resume uses a table. Many ATS systems read table cells out of order or skip them.",
        "The corrected version puts everything on plain lines, with no tables.",
        True,
    ),
    "L002": (
        "Your resume has more than one column. An ATS may mix the columns together.",
        "The corrected version uses a single column.",
        True,
    ),
    "L003": (
        "Your contact details are in the page header or footer, which many ATS systems skip.",
        "The corrected version puts your contact details in the main body.",
        True,
    ),
    "L004": (
        "Your resume has pictures or icons. An ATS ignores them.",
        "The corrected version has no pictures or icons.",
        True,
    ),
    "L005": (
        "A section heading is not a standard one, so an ATS may not know what that section is.",
        "The corrected version uses standard headings such as Work Experience and Education.",
        True,
    ),
    "L006": (
        "Dates are written in different styles.",
        "The corrected version writes every date the same way.",
        True,
    ),
    "L007": (
        "Your email or phone number is missing.",
        "This tool never adds details you did not write. Add them to your resume yourself.",
        False,
    ),
    "L008": (
        "Your resume uses skill bars or ratings. An ATS cannot read graphics like these.",
        "The corrected version lists skills as plain words, without bars or ratings.",
        True,
    ),
    "L009": (
        "Some text is part of an image, so an ATS cannot read it.",
        "That text cannot be read here either, so it is not in the corrected version. "
        "Type it as normal text in your resume.",
        False,
    ),
    "L010": (
        "Your resume is longer than 2 pages.",
        "This tool does not cut your content. Consider shortening it yourself.",
        False,
    ),
    "L011": (
        "Your resume uses fonts that some ATS systems handle poorly.",
        "The corrected version uses one standard font.",
        True,
    ),
    "L012": (
        "Your resume uses text boxes. Many ATS systems skip what is inside them.",
        "The corrected version has no text boxes.",
        True,
    ),
}

_ORDINAL = re.compile(r"^(work|education)\[(\d+)\]\.(\w+)$")
_LABELS = {
    "name": "Name",
    "email": "Email",
    "phone": "Phone",
    "location": "Location",
    "skills_present": "Skills",
}
_PART = {
    "title": "job title",
    "company": "company",
    "start": "start date",
    "end": "end date",
    "degree": "degree",
    "institution": "school",
}


def plain_finding(rule_id: str) -> dict[str, Any]:
    """Plain-language text for a linter rule.

    Example: ``plain_finding("L007")["fixed"] is False``.
    """
    problem, fix, fixed = _PLAIN.get(rule_id, ("Formatting issue.", "", False))
    return {"problem": problem, "fix": fix, "fixed": fixed}


def friendly_label(key: str) -> str:
    """Readable name for a preview field key.

    Example: ``friendly_label("work[0].title") == "Job 1: job title"``.
    """
    m = _ORDINAL.match(key)
    if m:
        kind, idx, part = m.groups()
        noun = "Job" if kind == "work" else "Education"
        return f"{noun} {int(idx) + 1}: {_PART.get(part, part)}"
    return _LABELS.get(key, key)


def pdf_available() -> bool:
    """Whether LibreOffice is installed, so PDF export works.

    Example: ``isinstance(pdf_available(), bool)``.
    """
    return shutil.which(get_settings().soffice_bin) is not None


def profiles() -> list[dict[str, str]]:
    """Profile ids and display names for the picker.

    Example: ``{"id": "workday", "name": "Workday"} in profiles()``.
    """
    return [{"id": p, "name": load_profile(p).display_name} for p in profile_ids()]


_NOT_FIXED = (
    "The corrected version could not fix this without changing your words, so it is "
    "still there. Please fix it in your resume."
)
_NOT_FIXED_L005 = (
    "Rename it in your resume to a standard heading such as Work Experience, Education or "
    "Skills, then check again. Until then, what is under it may land in the wrong section "
    "of the corrected version."
)
_NOT_FIXED_L003 = (
    "Your contact details could not be read from the header or footer, so they are missing "
    "from the corrected version too. Move them into the main body of your resume."
)


def _fields(p: ATSPreview) -> list[dict[str, Any]]:
    out = []
    if p.diff is not None:
        for key, fd in p.diff.per_field.items():
            status = {"match": "found", "weak": "unsure", "mismatch": "missing"}[fd.status]
            out.append(
                {"key": key, "label": friendly_label(key), "value": fd.got, "status": status}
            )
    return sorted(out, key=lambda f: _field_order(f["key"]))


_TOP = ["name", "email", "phone", "location"]
_PARTS = ["title", "company", "degree", "institution", "start", "end"]


def _field_order(key: str) -> tuple[int, int, int]:
    """Contact first, then jobs, education, skills (as on a resume)."""
    if key in _TOP:
        return (0, _TOP.index(key), 0)
    m = _ORDINAL.match(key)
    if m:
        kind, idx, part = m.groups()
        rank = _PARTS.index(part) if part in _PARTS else len(_PARTS)
        return (1 if kind == "work" else 2, int(idx), rank)
    return (3, 0, 0)


def _findings(p: ATSPreview, still_there: set[str] | None = None) -> list[dict[str, Any]]:
    """One entry per rule. With ``still_there`` (rules the export still trips), ``fixed``
    reflects what the corrected file actually does, not what the rule hopes for."""
    out: dict[str, dict[str, Any]] = {}
    for v in p.linter.violations:
        detail = v.message.removeprefix(RULES.get(v.rule_id, ("", ""))[1]).strip()
        if v.rule_id in out:
            out[v.rule_id]["where"].append(v.location)
            if detail:
                out[v.rule_id]["details"].append(detail)
            continue
        info = plain_finding(v.rule_id)
        if still_there is not None and info["fixed"] and v.rule_id in still_there:
            info["fixed"] = False
            info["fix"] = {"L003": _NOT_FIXED_L003, "L005": _NOT_FIXED_L005}.get(
                v.rule_id, _NOT_FIXED
            )
        if still_there is not None and v.rule_id == "L003" and "L007" in still_there:
            info["fixed"] = False
            info["fix"] = _NOT_FIXED_L003
        out[v.rule_id] = {
            "rule_id": v.rule_id,
            "severity": v.severity,
            "where": [v.location],
            "details": [detail] if detail else [],
            **info,
        }
    return list(out.values())


def _summary(p: ATSPreview, still_there: set[str] | None = None) -> dict[str, Any]:
    return {
        "fields_ok": p.fields_ok,
        "fields_total": p.fields_total,
        "fields": _fields(p),
        "findings": _findings(p, still_there),
    }


def check_file(path: Path, profile_id: str) -> dict[str, Any]:
    """Preview the upload, export it with the profile, and preview the export too.

    The "after" numbers come from re-reading the corrected DOCX with the same parser,
    so they show what the file actually gives an ATS, not what we hope it does.
    Example: ``check_file(Path("cv.pdf"), "workday")["after"]["fields_ok"]``.
    """
    profile = load_profile(profile_id)
    before = build_preview(load_document(path), path.stem, [BACKEND], None, profile_id)
    p0 = before.previews[0]
    with tempfile.TemporaryDirectory() as tmp:
        (docx,) = export_resume(p0.extracted, profile_id, Path(tmp), "corrected", ("docx",))
        after = build_preview(load_document(docx), path.stem, [BACKEND], None, profile_id)
    left_out = []
    if p0.extracted.projects:
        left_out.append("Projects")
    return {
        "source": path.name,
        "profile": {"id": profile.id, "name": profile.display_name},
        "before": _summary(p0, set(after.previews[0].linter.rule_ids)),
        "after": _summary(after.previews[0]),
        "resume": p0.extracted.model_dump(mode="json"),
        "left_out": left_out,
        "pdf_available": pdf_available(),
        "disclaimer": p0.disclaimer,
    }
