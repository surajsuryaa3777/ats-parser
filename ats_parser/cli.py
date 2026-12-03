"""Command-line interface (``ats-parser --help``).

Every command exits non-zero on failure and prints machine-readable JSON with ``--json``.

Example:
    $ ats-parser parse data/corpus/r001.pdf --json
    $ ats-parser diff data/corpus/r001.pdf --json
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import typer

from ats_parser import __version__
from ats_parser.diff import per_category

app = typer.Typer(
    name="ats-parser",
    help="Resume parser & ATS compatibility engine (verified field-level compatibility).",
    no_args_is_help=True,
)
log = logging.getLogger("ats_parser")
T = TypeVar("T")

JsonOpt = typer.Option(False, "--json", help="Emit compact machine-readable JSON.")


def emit(payload: Any, as_json: bool) -> None:
    """Write a payload to stdout as canonical JSON.

    Example: ``emit({"ok": True}, as_json=True)`` prints ``{"ok": true}``.
    """
    if as_json:
        typer.echo(json.dumps(payload, sort_keys=True, ensure_ascii=False))
    else:
        typer.echo(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))


def run_or_fail(fn: Callable[[], T], as_json: bool) -> T:
    """Run ``fn``; on a known error print it (JSON if requested) and exit 1.

    Example: ``run_or_fail(lambda: 1, False) == 1``.
    """
    try:
        return fn()
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        log.debug("command failed", exc_info=True)
        emit({"error": type(exc).__name__, "message": str(exc)}, as_json)
        raise typer.Exit(code=1) from exc


@app.callback()
def main(verbose: bool = typer.Option(False, "--verbose", "-v", help="Debug logging.")) -> None:
    """Configure logging for all commands."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )


@app.command()
def version(as_json: bool = JsonOpt) -> None:
    """Print the package version. Example: ``ats-parser version --json``."""
    emit({"version": __version__}, as_json)


@app.command()
def parse(
    file: Path = typer.Argument(..., exists=True, dir_okay=False, help="DOCX, PDF or TXT."),
    backend: str = typer.Option("heuristic", "--backend", "-b", help="Backend or 'all'."),
    include_raw: bool = typer.Option(False, "--raw", help="Include raw extracted text."),
    as_json: bool = JsonOpt,
) -> None:
    """Parse a resume into the shared schema. Example: ``ats-parser parse cv.pdf --json``."""
    from ats_parser.service import parse_file, resolve_backends

    def go() -> list[dict[str, Any]]:
        out = []
        for b in resolve_backends(backend):
            pr = parse_file(file, b).model_dump(mode="json")
            if not include_raw:
                pr.pop("raw_text", None)
            out.append(pr)
        return out

    results = run_or_fail(go, as_json)
    emit(results[0] if len(results) == 1 else results, as_json)


@app.command()
def diff(
    file: Path = typer.Argument(..., exists=True, dir_okay=False),
    truth: Path | None = typer.Option(None, "--truth", "-t", help="Ground-truth JSON."),
    backend: str = typer.Option("heuristic", "--backend", "-b", help="Backend(s) or 'all'."),
    as_json: bool = JsonOpt,
) -> None:
    """Field-level diff vs ground truth, with a per-backend breakdown.

    Defaults ``--truth`` to ``data/ground_truth/<stem>.json``. Exits 1 if any field mismatches.
    Example: ``ats-parser diff data/corpus/r001.pdf --json``.
    """
    from ats_parser.service import default_truth_for, diff_file, load_truth, resolve_backends

    def go() -> dict[str, Any]:
        tpath = truth or default_truth_for(file)
        if tpath is None:
            raise FileNotFoundError(f"no ground truth for {file.name}; pass --truth")
        reps = diff_file(file, load_truth(tpath), resolve_backends(backend))
        return {
            "resume_id": file.stem,
            "backends": {r.backend: r.model_dump(mode="json") for r in reps},
            "summary": {r.backend: f"{r.fields_ok}/{r.fields_total} fields parsed" for r in reps},
            "per_category": {r.backend: per_category([r]) for r in reps},
        }

    payload = run_or_fail(go, as_json)
    emit(payload, as_json)
    if any(r["fields_ok"] != r["fields_total"] for r in payload["backends"].values()):
        raise typer.Exit(code=1)


@app.command()
def lint(
    file: Path = typer.Argument(..., exists=True, dir_okay=False, help="DOCX, PDF or TXT."),
    as_json: bool = JsonOpt,
) -> None:
    """Check ATS formatting rules L001-L012. Exits 1 when any violation is found.

    Example: ``ats-parser lint data/bad_corpus/b01_table.docx --json``.
    """
    from ats_parser.ingest import load_document
    from ats_parser.linter import lint_document

    report = run_or_fail(lambda: lint_document(load_document(file)), as_json)
    payload = report.model_dump(mode="json")
    payload["rule_ids"] = report.rule_ids
    emit(payload, as_json)
    if report.violations:
        raise typer.Exit(code=1)


@app.command()
def export(
    source: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        help="Resume JSON (schema) or a DOCX/PDF/TXT to re-lay-out.",
    ),
    profile: str = typer.Option("workday", "--profile", "-p", help="Export profile id."),
    fmt: str = typer.Option("docx,pdf", "--format", "-f", help="docx, pdf or both."),
    out: Path = typer.Option(Path("out"), "--out", "-o", help="Output directory."),
    verify: bool = typer.Option(True, "--verify/--no-verify", help="Re-parse and diff."),
    as_json: bool = JsonOpt,
) -> None:
    """Export an ATS-safe DOCX/PDF from a profile. Content is re-laid-out, never rewritten.

    With ``--verify`` each output is re-parsed and diffed against the source; exits 1 if
    any field fails to round-trip. Example: ``ats-parser export r001.json -p bayt --json``.
    """
    from ats_parser.diff import diff_resumes
    from ats_parser.export import export_resume
    from ats_parser.ingest import load_document
    from ats_parser.linter import lint_document
    from ats_parser.parsers.base import get_backend
    from ats_parser.service import load_truth, parse_file

    def go() -> dict[str, Any]:
        resume = load_truth(source) if source.suffix == ".json" else parse_file(source).extracted
        formats = tuple(f.strip() for f in fmt.split(",") if f.strip())
        paths = export_resume(resume, profile, out, source.stem, formats)
        files = []
        for p in paths:
            entry: dict[str, Any] = {"path": str(p), "format": p.suffix[1:]}
            if verify:
                doc = load_document(p)
                rep = diff_resumes(
                    resume, get_backend("heuristic").parse(doc, p.stem).extracted, p.stem
                )
                entry["roundtrip"] = f"{rep.fields_ok}/{rep.fields_total} fields parsed"
                entry["roundtrip_ok"] = rep.fields_ok == rep.fields_total
                entry["lint"] = lint_document(doc).rule_ids
            files.append(entry)
        return {"profile": profile, "files": files}

    payload = run_or_fail(go, as_json)
    emit(payload, as_json)
    if verify and not all(f["roundtrip_ok"] and not f["lint"] for f in payload["files"]):
        raise typer.Exit(code=1)


@app.command()
def preview(
    file: Path = typer.Argument(..., exists=True, dir_okay=False, help="DOCX, PDF or TXT."),
    truth: Path | None = typer.Option(None, "--truth", "-t", help="Ground-truth JSON (optional)."),
    backend: str = typer.Option("heuristic", "--backend", "-b", help="Backend(s) or 'all'."),
    platform: str = typer.Option("generic", "--platform", help="Label for the target platform."),
    out: Path | None = typer.Option(None, "--out", "-o", help="Write HTML here."),
    as_json: bool = JsonOpt,
) -> None:
    """Render the ATS Preview: per field ✅/❌/⚠️ plus the raw text each parser saw.

    Example: ``ats-parser preview cv.pdf -o preview.html``.
    """
    from ats_parser.ingest import load_document
    from ats_parser.preview import build_preview, render_html
    from ats_parser.service import load_truth, resolve_backends

    def go() -> dict[str, Any]:
        doc = load_document(file)
        gt = load_truth(truth) if truth else None
        bundle = build_preview(doc, file.stem, resolve_backends(backend), gt, platform)
        html_out = out or file.with_suffix(".preview.html")
        html_out.write_text(render_html(bundle), encoding="utf-8")
        return {
            "html": str(html_out),
            "previews": [p.model_dump(mode="json") for p in bundle.previews],
            "summary": {
                p.diff.backend: f"{p.fields_ok}/{p.fields_total} fields parsed"
                for p in bundle.previews
                if p.diff
            },
        }

    emit(run_or_fail(go, as_json), as_json)


@app.command()
def benchmark(
    backend: str = typer.Option(
        "heuristic,tika,pyresparser", "--backend", "-b", help="Comma list of backends to benchmark."
    ),
    out: Path = typer.Option(Path("report.json"), "--out", "-o", help="Report path."),
    as_json: bool = JsonOpt,
) -> None:
    """Run the corpus benchmark and the accuracy gate. Exits 1 if the gate fails.

    Example: ``ats-parser benchmark -o report.json --json``.
    """
    from ats_parser.benchmark import run_benchmark
    from ats_parser.service import canonical_json, resolve_backends

    report = run_or_fail(lambda: run_benchmark(resolve_backends(backend)), as_json)
    out.write_text(canonical_json(report), encoding="utf-8")
    summary = {
        "report": str(out),
        "backends": {b: s["summary"] for b, s in report["backends"].items()},
        "linter_detection_rate": report["linter"]["detection_rate"],
        "determinism": report["determinism"],
        "gate": report["gate"],
    }
    emit(summary, as_json)
    if not report["gate"]["passed"]:
        raise typer.Exit(code=1)
