"""ATS Preview: field-by-field view of what each parser extracted, as JSON and as a
self-contained HTML page (inline CSS, no scripts, no external assets).

Statuses: with ground truth, ✅ match / ❌ mismatch / ⚠️ weak (close but not equal).
Without ground truth, ✅ extracted / ❌ missing / ⚠️ weak (low parser confidence).

Example:
    >>> from ats_parser.preview.report import status_icon
    >>> status_icon("weak")
    '⚠️'
"""

from __future__ import annotations

import html
from dataclasses import dataclass

from ats_parser.diff import diff_resumes
from ats_parser.diff.engine import category_of
from ats_parser.ingest.base import IngestedDoc
from ats_parser.linter import lint_document
from ats_parser.parsers.base import get_backend
from ats_parser.schema import (
    ATSPreview,
    DiffReport,
    EducationItem,
    FieldDiff,
    LintReport,
    ParseResult,
    Resume,
    WorkItem,
)
from ats_parser.schema.resume import FieldStatus

WEAK_CONFIDENCE = 0.8
_ICONS = {"match": "✅", "mismatch": "❌", "weak": "⚠️"}
_CONF_KEY = {
    "name": "name",
    "email": "email",
    "phone": "phone",
    "location": "location",
    "work": "work",
    "education": "education",
    "skills_present": "skills",
}


def status_icon(status: str) -> str:
    """Icon for a field status. Example: ``status_icon("match") == "✅"``."""
    return _ICONS[status]


def _self_report(pr: ParseResult) -> DiffReport:
    """Field statuses without ground truth: extracted / missing / low-confidence."""
    r = pr.extracted
    fields: dict[str, str | None] = {
        "name": r.name,
        "email": r.contact.email,
        "phone": r.contact.phone,
        "location": r.contact.location,
    }
    works: list[WorkItem | None] = [*r.work] or [None]
    edus: list[EducationItem | None] = [*r.education] or [None]
    for i, w in enumerate(works):
        fields[f"work[{i}].title"] = w.title if w else None
        fields[f"work[{i}].company"] = w.company if w else None
        fields[f"work[{i}].start"] = w.start_iso if w else None
        fields[f"work[{i}].end"] = (
            (w.end_iso or ("present" if w.start_iso else None)) if w else None
        )
    for i, e in enumerate(edus):
        fields[f"education[{i}].degree"] = e.degree if e else None
        fields[f"education[{i}].institution"] = e.institution if e else None
        fields[f"education[{i}].start"] = e.start_iso if e else None
        fields[f"education[{i}].end"] = e.end_iso if e else None
    fields["skills_present"] = "true" if r.skills else None
    per: dict[str, FieldDiff] = {}
    for key, got in fields.items():
        conf = pr.confidence.get(_CONF_KEY.get(category_of(key).split(".")[0], ""), 1.0)
        status: FieldStatus
        if got is None:
            status = "mismatch"
        elif conf < WEAK_CONFIDENCE:
            status = "weak"
        else:
            status = "match"
        per[key] = FieldDiff(
            expected=None, got=got, match=status == "match", normalized_got=got, status=status
        )
    ok = sum(1 for f in per.values() if f.match)
    return DiffReport(
        resume_id=pr.resume_id,
        backend=pr.backend,
        per_field=dict(sorted(per.items())),
        overall_accuracy=round(ok / len(per), 6),
        fields_ok=ok,
        fields_total=len(per),
    )


@dataclass(frozen=True)
class PreviewBundle:
    """Everything the HTML page shows for one document."""

    source: str
    previews: list[ATSPreview]
    raw_text: dict[str, str]
    has_truth: bool


def build_preview(
    doc: IngestedDoc,
    resume_id: str,
    backends: list[str],
    truth: Resume | None = None,
    platform: str = "generic",
) -> PreviewBundle:
    """Parse with each backend, diff (or self-assess), lint once, and bundle.

    Example: ``build_preview(doc, "r001", ["heuristic"]).previews[0].fields_ok``.
    """
    lint: LintReport = lint_document(doc)
    previews: list[ATSPreview] = []
    raw: dict[str, str] = {}
    for b in backends:
        pr = get_backend(b).parse(doc, resume_id)
        rep = (
            diff_resumes(truth, pr.extracted, resume_id, backend=b)
            if truth is not None
            else _self_report(pr)
        )
        previews.append(
            ATSPreview(
                platform=platform,
                fields_ok=rep.fields_ok,
                fields_total=rep.fields_total,
                extracted=pr.extracted,
                diff=rep,
                linter=lint,
            )
        )
        raw[b] = pr.raw_text
    return PreviewBundle(
        source=doc.path.rsplit("/", 1)[-1],
        previews=previews,
        raw_text=raw,
        has_truth=truth is not None,
    )


_CSS = """
body{font-family:Arial,Helvetica,sans-serif;margin:24px;color:#1d2433;background:#fff}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}
.note{background:#f3f6fb;border-left:4px solid #3b6fd8;padding:8px 12px;font-size:13px}
.summary{display:flex;gap:12px;flex-wrap:wrap;margin:12px 0}
.card{border:1px solid #d5dbe6;border-radius:6px;padding:10px 14px;min-width:160px}
.card b{font-size:18px}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid #e3e7ee;padding:5px 8px;text-align:left;vertical-align:top}
th{background:#f6f8fb}td.s{width:28px;text-align:center}
tr.mismatch td{background:#fdf0f0}tr.weak td{background:#fff8e6}
pre{background:#f6f8fb;border:1px solid #e3e7ee;padding:10px;white-space:pre-wrap;font-size:12px}
.legend{font-size:12px;color:#555}
"""


def _cell(v: str | None) -> str:
    return html.escape(v) if v not in (None, "") else '<span class="legend">(none)</span>'


def render_html(bundle: PreviewBundle) -> str:
    """Render a self-contained HTML report (deterministic: no timestamps).

    Example: ``"<html" in render_html(bundle)``.
    """
    esc = html.escape
    legend = (
        "✅ match · ❌ mismatch · ⚠️ weak (close, not exact)"
        if bundle.has_truth
        else "✅ extracted · ❌ missing · ⚠️ weak (low parser confidence)"
    )
    parts = [
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
        f"<title>ATS Preview: {esc(bundle.source)}</title><style>{_CSS}</style></head><body>",
        f"<h1>ATS Preview: {esc(bundle.source)}</h1>",
        f'<p class="note">{esc(bundle.previews[0].disclaimer) if bundle.previews else ""} '
        "Results are field counts from the parsers bundled with ats-parser, not a score.</p>",
        '<div class="summary">',
    ]
    for p in bundle.previews:
        backend = p.diff.backend if p.diff else "?"
        parts.append(
            f'<div class="card">{esc(backend)}<br><b>{p.fields_ok}/{p.fields_total}'
            "</b> fields parsed</div>"
        )
    lint = bundle.previews[0].linter if bundle.previews else LintReport()
    parts.append(
        f'<div class="card">formatting<br><b>{len(lint.violations)}</b> '
        "linter finding(s)</div></div>"
    )
    if lint.violations:
        parts.append(
            "<h2>Formatting findings</h2><table><tr><th>Rule</th><th>Severity</th>"
            "<th>Where</th><th>Finding</th></tr>"
        )
        for v in lint.violations:
            parts.append(
                f"<tr><td>{esc(v.rule_id)}</td><td>{esc(v.severity)}</td>"
                f"<td>{esc(v.location)}</td><td>{esc(v.message)}</td></tr>"
            )
        parts.append("</table>")
    for p in bundle.previews:
        if p.diff is None:
            continue
        parts.append(f'<h2>Fields: {esc(p.diff.backend)}</h2><p class="legend">{legend}</p>')
        head = "<th>Expected</th>" if bundle.has_truth else ""
        parts.append(f"<table><tr><th></th><th>Field</th>{head}<th>Parser saw</th></tr>")
        for key, fd in p.diff.per_field.items():
            exp = f"<td>{_cell(fd.expected)}</td>" if bundle.has_truth else ""
            parts.append(
                f'<tr class="{fd.status}"><td class="s">{status_icon(fd.status)}</td>'
                f"<td>{esc(key)}</td>{exp}<td>{_cell(fd.got)}</td></tr>"
            )
        parts.append("</table>")
    for backend, text in sorted(bundle.raw_text.items()):
        parts.append(f"<h2>Raw text seen by {esc(backend)}</h2><pre>{esc(text)}</pre>")
    parts.append("</body></html>\n")
    return "\n".join(parts)
