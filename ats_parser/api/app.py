"""FastAPI app.

Endpoints: ``GET /`` (browser UI, see ``ats_parser.web``), ``POST /check`` (what the UI
calls), ``POST /parse``, ``POST /lint``, ``POST /diff``, ``POST /preview``,
``POST /export``, ``GET /health``, ``GET /version``, plus ``GET``/``DELETE
/resumes/{id}`` for results stored with ``store=true``. When ``API_KEY`` is set, every
endpoint except ``/`` and ``/health`` requires a matching ``X-API-Key`` header.

Run: ``uvicorn ats_parser.api.app:app``.

Example:
    >>> from fastapi.testclient import TestClient  # doctest: +SKIP
    >>> TestClient(app).get("/health").json()  # doctest: +SKIP
    {'status': 'ok'}
"""

from __future__ import annotations

import hmac
import logging
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import ValidationError
from starlette.background import BackgroundTask

from ats_parser import __version__
from ats_parser.config import get_settings
from ats_parser.diff import per_category
from ats_parser.ingest import UnsupportedFormatError, load_document
from ats_parser.linter import lint_document
from ats_parser.preview import build_preview, render_html
from ats_parser.schema import Resume
from ats_parser.service import diff_file, parse_file, resolve_backends
from ats_parser.storage import ResumeStore
from ats_parser.web import STATIC_DIR, check_file, pdf_available, profiles

log = logging.getLogger(__name__)
MAX_UPLOAD = 10 * 1024 * 1024
ALLOWED = {".docx", ".pdf", ".txt"}

app = FastAPI(
    title="ats-parser",
    version=__version__,
    description="Verified field-level resume parsing compatibility (no scores).",
)


def require_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
    """Enforce ``X-API-Key`` when ``API_KEY`` is configured."""
    expected = get_settings().api_key
    if expected is None or not expected.get_secret_value():
        return
    if x_api_key is None or not hmac.compare_digest(x_api_key, expected.get_secret_value()):
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")


Auth = Depends(require_key)


@lru_cache(maxsize=1)
def get_store() -> ResumeStore:
    """Process-wide encrypted store. An unset key gets an ephemeral one (logged)."""
    s = get_settings()
    if s.encryption_key is not None and s.encryption_key.get_secret_value():
        key = s.encryption_key.get_secret_value().encode()
    else:
        log.warning(
            "ATS_ENCRYPTION_KEY unset: using an ephemeral key; stored data will be "
            "unreadable after restart"
        )
        key = ResumeStore.new_key()
    return ResumeStore(s.database_url, key)


@contextmanager
def _saved(upload: UploadFile) -> Iterator[Path]:
    """Write an upload to a private temp dir; always removed afterwards (no PII left)."""
    name = Path(upload.filename or "upload").name
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED:
        raise HTTPException(status_code=415, detail=f"unsupported file type {suffix or name}")
    data = upload.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="file larger than 10 MB")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / name
        path.write_bytes(data)
        yield path


def _safe_stem(name: str) -> str:
    """Download name without path parts or odd characters. ``_safe_stem("a/b c") == "b-c"``."""
    stem = re.sub(r"[^A-Za-z0-9._]+|-+", "-", Path(name).name).strip("-.")
    return stem[:80] or "resume"


def _fail(exc: Exception) -> HTTPException:
    log.debug("request failed", exc_info=True)
    code = 415 if isinstance(exc, UnsupportedFormatError) else 422
    return HTTPException(status_code=code, detail=f"{type(exc).__name__}: {exc}")


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe. Example: ``{"status": "ok"}``."""
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def ui() -> FileResponse:
    """Browser UI: upload, pick an ATS, see results, download the corrected file."""
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


@app.get("/ui/options", dependencies=[Auth])
def ui_options() -> dict[str, Any]:
    """Profiles for the picker and whether PDF export is available."""
    return {"profiles": profiles(), "pdf_available": pdf_available()}


@app.post("/check", dependencies=[Auth])
def check(
    file: Annotated[UploadFile, File()],
    profile: Annotated[str, Form()] = "workday",
) -> dict[str, Any]:
    """Preview an upload, export it for ``profile``, and preview the export (nothing stored)."""
    with _saved(file) as path:
        try:
            return check_file(path, profile)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            raise _fail(exc) from exc


@app.get("/version", dependencies=[Auth])
def version() -> dict[str, str]:
    """Package version. Example: ``{"version": "0.1.0"}``."""
    return {"version": __version__}


@app.post("/parse", dependencies=[Auth])
def parse(
    file: Annotated[UploadFile, File()],
    backend: Annotated[str, Form()] = "heuristic",
    store: Annotated[bool, Form()] = False,
) -> JSONResponse:
    """Parse an uploaded resume. With ``store=true`` the result is kept encrypted."""
    with _saved(file) as path:
        try:
            results = [
                parse_file(path, b).model_dump(mode="json") for b in resolve_backends(backend)
            ]
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            raise _fail(exc) from exc
    body: dict[str, Any] = {"results": results}
    if store:
        body["stored_id"] = get_store().put({"results": results})
    return JSONResponse(body)


@app.post("/lint", dependencies=[Auth])
def lint(file: Annotated[UploadFile, File()]) -> dict[str, Any]:
    """Run linter rules L001-L012 on an upload."""
    with _saved(file) as path:
        try:
            report = lint_document(load_document(path))
        except (OSError, ValueError) as exc:
            raise _fail(exc) from exc
    return {**report.model_dump(mode="json"), "rule_ids": report.rule_ids}


def _truth(raw: str) -> Resume:
    try:
        return Resume.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=f"invalid truth JSON: {exc}") from exc


@app.post("/diff", dependencies=[Auth])
def diff(
    file: Annotated[UploadFile, File()],
    truth: Annotated[str, Form()],
    backend: Annotated[str, Form()] = "heuristic",
) -> dict[str, Any]:
    """Field-level diff of an upload against ground-truth JSON, per backend."""
    gt = _truth(truth)
    with _saved(file) as path:
        try:
            reps = diff_file(path, gt, resolve_backends(backend))
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            raise _fail(exc) from exc
    return {
        "backends": {r.backend: r.model_dump(mode="json") for r in reps},
        "summary": {r.backend: f"{r.fields_ok}/{r.fields_total} fields parsed" for r in reps},
        "per_category": {r.backend: per_category([r]) for r in reps},
    }


@app.post("/preview", dependencies=[Auth], response_model=None)
def preview(
    file: Annotated[UploadFile, File()],
    truth: Annotated[str | None, Form()] = None,
    backend: Annotated[str, Form()] = "heuristic",
    platform: Annotated[str, Form()] = "generic",
    format: Annotated[str, Form()] = "html",
) -> HTMLResponse | dict[str, Any]:
    """ATS Preview as self-contained HTML (default) or JSON (``format=json``)."""
    gt = _truth(truth) if truth else None
    with _saved(file) as path:
        try:
            bundle = build_preview(
                load_document(path), path.stem, resolve_backends(backend), gt, platform
            )
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            raise _fail(exc) from exc
    if format == "json":
        return {"previews": [p.model_dump(mode="json") for p in bundle.previews]}
    return HTMLResponse(render_html(bundle))


@app.post("/export", dependencies=[Auth])
def export(
    resume: Annotated[str, Form()],
    profile: Annotated[str, Form()] = "workday",
    format: Annotated[str, Form()] = "docx",
    filename: Annotated[str, Form()] = "resume",
) -> FileResponse:
    """Export resume JSON to an ATS-safe DOCX or PDF for a profile (content unchanged)."""
    from ats_parser.export import export_resume

    data = _truth(resume)
    if format not in ("docx", "pdf"):
        raise HTTPException(status_code=422, detail="format must be docx or pdf")
    tmp = tempfile.TemporaryDirectory()
    try:
        (path,) = export_resume(data, profile, Path(tmp.name), "resume", (format,))
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        tmp.cleanup()
        raise _fail(exc) from exc
    media = (
        "application/pdf"
        if format == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return FileResponse(
        path,
        media_type=media,
        filename=f"{_safe_stem(filename)}.{profile}.{format}",
        background=BackgroundTask(tmp.cleanup),
    )


@app.get("/resumes/{rid}", dependencies=[Auth])
def get_resume(rid: str) -> dict[str, Any]:
    """Read back an encrypted stored result."""
    data = get_store().get(rid)
    if data is None:
        raise HTTPException(status_code=404, detail="not found")
    return data


@app.delete("/resumes/{rid}", dependencies=[Auth])
def delete_resume(rid: str) -> dict[str, Any]:
    """Permanently delete a stored result (right to erasure)."""
    if not get_store().delete(rid):
        raise HTTPException(status_code=404, detail="not found")
    return {"deleted": rid}
