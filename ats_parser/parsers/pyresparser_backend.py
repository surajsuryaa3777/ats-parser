"""pyresparser backend (second, independent ML parser), behind ``ATS_ENABLE_PYRESPARSER``.

pyresparser reads the original file itself (its own text extraction and spaCy-2 NER
model) and runs in an isolated interpreter. Fields it does not produce (dates, locations,
per-role companies) are left empty, so the diff shows its real coverage.

Example:
    >>> from ats_parser.parsers.pyresparser_backend import map_output
    >>> r = map_output({"name": "Jane Doe", "email": "j@x.com", "mobile_number": "415-555-0132",
    ...                 "designation": ["Engineer"], "degree": ["BSc"], "skills": ["Go"]})
    >>> (r.name, r.contact.phone, r.work[0].title, r.education[0].degree)
    ('Jane Doe', '+14155550132', 'Engineer', 'BSc')
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any

from ats_parser.config import PACKAGE_ROOT, get_settings
from ats_parser.ingest.base import IngestedDoc
from ats_parser.normalize.names import normalize_name
from ats_parser.normalize.phones import normalize_phone
from ats_parser.parsers.base import ParserBackend, register
from ats_parser.schema import Contact, EducationItem, ParseResult, Resume, WorkItem

log = logging.getLogger(__name__)
RUNNER = PACKAGE_ROOT / "parsers" / "runners" / "pyresparser_runner.py"
_CACHE: dict[tuple[str, int], dict[str, Any]] = {}


def _key(path: Path) -> tuple[str, int]:
    st = path.stat()
    return str(path.resolve()), st.st_mtime_ns


def _as_list(v: Any) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    return [str(x) for x in v if x]


def map_output(data: dict[str, Any]) -> Resume:
    """Map pyresparser's dict to the shared schema (no inference beyond normalization).

    Example: ``map_output({"name": "A B"}).name == "A B"``.
    """
    titles = _as_list(data.get("designation"))
    companies = _as_list(data.get("company_names"))
    n_work = max(len(titles), len(companies))
    work = [
        WorkItem(
            title=titles[i] if i < len(titles) else None,
            company=companies[i] if i < len(companies) else None,
        )
        for i in range(n_work)
    ]
    degrees = _as_list(data.get("degree"))
    colleges = _as_list(data.get("college_name"))
    n_edu = max(len(degrees), len(colleges))
    edu = [
        EducationItem(
            degree=degrees[i] if i < len(degrees) else None,
            institution=colleges[i] if i < len(colleges) else None,
        )
        for i in range(n_edu)
    ]
    phone_raw = data.get("mobile_number")
    return Resume(
        name=normalize_name(data.get("name")),
        contact=Contact(
            email=(data.get("email") or None),
            phone=normalize_phone(phone_raw) if phone_raw else None,
        ),
        skills=sorted(set(_as_list(data.get("skills")))),
        work=work,
        education=edu,
    )


def run_pyresparser(paths: list[Path]) -> dict[str, dict[str, Any]]:
    """Run the isolated pyresparser runner over files; returns path -> raw record.

    Example: ``run_pyresparser([Path("cv.pdf")])[str(Path("cv.pdf"))]["ok"]``.
    """
    s = get_settings()
    py = s.pyresparser_python
    if py is None or not Path(py).exists():
        raise RuntimeError("pyresparser interpreter missing; run scripts/setup_pyresparser.sh")
    env = {**os.environ, "PYTHONHASHSEED": "0", "PYTHONWARNINGS": "ignore"}
    proc = subprocess.run(
        [str(py), str(RUNNER), *[str(p) for p in paths]],
        check=False,
        capture_output=True,
        text=True,
        timeout=s.pyresparser_timeout_s,
        env=env,
    )
    out: dict[str, dict[str, Any]] = {}
    for line in proc.stdout.splitlines():
        if line.startswith("{"):
            rec = json.loads(line)
            out[rec["path"]] = rec
    if proc.returncode != 0 and not out:
        raise RuntimeError(f"pyresparser runner failed: {proc.stderr[-500:]}")
    return out


def prefetch(paths: list[Path]) -> None:
    """Parse many files in one interpreter start (amortizes model loading).

    Example: ``prefetch(sorted(Path("data/corpus").glob("*.pdf")))``.
    """
    todo = [p for p in paths if _key(p) not in _CACHE]
    if not todo:
        return
    res = run_pyresparser(todo)
    for p in todo:
        rec = res.get(str(p))
        if rec is not None:
            _CACHE[_key(p)] = rec


@register("pyresparser")
class PyresparserBackend(ParserBackend):
    """pyresparser (spaCy 2 NER + NLTK) run out-of-process."""

    name = "pyresparser"

    def is_available(self) -> bool:
        """True when the isolated interpreter exists."""
        py = get_settings().pyresparser_python
        return py is not None and Path(py).exists()

    def parse(self, doc: IngestedDoc, resume_id: str) -> ParseResult:
        """Parse ``doc.path`` with pyresparser. Example: ``backend.parse(doc, "r001")``."""
        path = Path(doc.path)
        prefetch([path])
        rec = _CACHE.get(_key(path))
        if rec is None or not rec.get("ok"):
            err = rec.get("error", "no output") if rec else "no output"
            return ParseResult(
                resume_id=resume_id,
                backend=self.name,
                extracted=Resume(),
                raw_text=doc.text,
                warnings=[f"pyresparser failed: {err}"],
            )
        data = rec["data"]
        resume = map_output(data)
        conf = {
            k: 1.0 if data.get(src) else 0.0
            for k, src in [
                ("name", "name"),
                ("email", "email"),
                ("phone", "mobile_number"),
                ("skills", "skills"),
                ("work", "designation"),
                ("education", "degree"),
            ]
        }
        warnings = ["pyresparser does not extract dates, locations or per-role companies"]
        return ParseResult(
            resume_id=resume_id,
            backend=self.name,
            extracted=resume,
            confidence=dict(sorted(conf.items())),
            raw_text=doc.text,
            warnings=warnings,
        )
