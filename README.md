# ats-parser

Resume parser & ATS compatibility engine. It ingests DOCX, PDF and TXT resumes, parses them
with several independent parser backends, normalizes the output into one schema, diffs it
against ground truth and reports **verified field-level compatibility** ("11/12 fields parsed").

It never produces an "ATS score" and never promises that a resume will pass any ATS.

> Status: under construction (Phase 1 — skeleton). Full docs land in Phase 9.

## Quick start

```bash
uv sync
uv run ats-parser --help
uv run pytest
```

## Layout

```
ats_parser/
  schema/      pydantic data model (Resume, ParseResult, DiffReport, LintReport, ATSPreview)
  ingest/      DOCX / PDF / TXT readers
  parsers/     backends: heuristic, pyresparser, commercial stubs (textkernel, daxtra, rchilli)
  normalize/   dates, phones, names, headings
  linter/      rules L001–L012
  diff/        field-level diff vs ground truth
  export/      ATS-safe DOCX writer + LibreOffice PDF
  preview/     self-contained HTML ATS Preview
  benchmark/   corpus benchmark + determinism check
  storage/     SQLAlchemy store with encrypted PII
  api/         FastAPI app
  config.py    pydantic-settings
  cli.py       typer CLI
data/
  headings.yaml     section headings & date formats (never hard-coded)
  profiles/         export profiles per platform
  ground_truth/     hand-written ground-truth JSON resumes
  corpus/           DOCX/PDF generated from ground truth
  bad_corpus/       30 files with injected formatting violations
scripts/            build_corpus.py, build_bad_corpus.py
tests/              pytest suite incl. test_accuracy.py
```

## License

MIT. See `LICENSE`.
