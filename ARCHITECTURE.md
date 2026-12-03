# Architecture

ats-parser is a pipeline of small, typed stages. Every stage is deterministic: the same input
gives byte-identical JSON (`service.canonical_json`: sorted keys, fixed indent, no timestamps).

```mermaid
flowchart TB
    subgraph Ingest
      F[file] --> LD[ingest.load_document]
      LD --> DX[docx_reader<br/>body order, tables, text boxes,<br/>headers/footers, fonts, w:cols]
      LD --> PF[pdf_reader<br/>PyMuPDF lines + pdfplumber tables/columns]
      LD --> TX[txt_reader]
    end
    DX & PF & TX --> DOC[IngestedDoc: lines + DocMeta]
    DOC --> LINT[linter.lint_document]
    DOC --> REG{parsers.base registry}
    REG --> HB[heuristic]
    REG --> TB[tika]
    REG --> PB[pyresparser]
    REG --> CB[commercial stubs]
    HB & TB & PB & CB --> PR[ParseResult: Resume + confidence + raw_text]
    PR --> DF[diff.diff_resumes]
    GT[ground truth JSON] --> DF
    DF & LINT --> PV[preview: HTML/JSON]
    PR --> EX[export: profile -> DOCX -> soffice PDF]
    EX -->|roundtrip| LD
    DF --> BM[benchmark.runner -> report.json]
    EX --> CM[benchmark.compat -> compatibility.json]
```

## Modules

| Module | Responsibility |
|---|---|
| `schema/` | Pydantic v2 models: `Resume`, `Contact`, `WorkItem`, `EducationItem`, `ParseResult`, `FieldDiff`, `DiffReport`, `Violation`, `LintReport`, `ATSPreview`. Dates are `YYYY-MM`; `null` end means present. |
| `resources.py` | Typed loader for `data/headings.yaml`: section headings, date tokens and format families, phone regions, ATS-safe fonts and aliases, lexicons (titles, company suffixes, degrees, institutions, places). |
| `normalize/` | Text cleanup (dashes, nbsp, private-use glyphs), date parsing and ranges, E.164 phones (phonenumbers), names, heading matching. |
| `ingest/` | Format readers producing an `IngestedDoc`: ordered `Line`s (text, bold, size, page, region: body/header/footer/table/textbox, bullet) and `DocMeta` (tables, columns, text boxes, images with a text-likeness flag, fonts, header/footer text, shapes, page count). |
| `parsers/` | Backends behind one registry. `heuristic`: section segmentation from `headings.yaml`, date-anchored entries, lexicon token classes, spaCy NER fallback. `tika`: Apache Tika text extraction feeding the same field extractor. `pyresparser`: runs out of process in an isolated Python 3.9 / spaCy 2 venv (`.venv-pyresparser`) with `PYTHONHASHSEED=0`, batched. `commercial`: Textkernel, Daxtra, RChilli adapters, disabled unless `ATS_ENABLE_*` and the vendor key are set. |
| `diff/` | Field-level comparison against ground truth across 13 required categories; `weak` status for near matches (similarity ≥0.8 or containment), which count as mismatches. |
| `linter/` | Rules L001-L012, each a pure function of `IngestedDoc`; violations sorted for determinism. |
| `export/` | Profiles (`data/profiles/*.yaml`, validated: ATS-safe font, canonical headings, 1 column, ≤2 pages, margins ≥0.7in). The DOCX writer only re-lays-out supplied content. PDF is produced by LibreOffice headless with a private user profile; no hand-rolled PDF. `roundtrip` re-parses and diffs exports. |
| `preview/` | Builds per-backend previews and renders self-contained HTML (inline CSS, no scripts). |
| `benchmark/` | `runner`: corpus accuracy per backend, per field and per format, linter detection, determinism, gate. `compat`: profile × field matrix from export round trips. |
| `storage/` | SQLAlchemy store; payloads Fernet-encrypted at rest; delete supported. |
| `api/` | FastAPI app with optional `X-API-Key` (constant-time compare), 10 MB upload cap, temp files always removed. |
| `cli.py` | Typer CLI; every command supports `--json` and exits non-zero on failure. |

## Data and reproducibility

- `data/ground_truth/r001-r050.json`: fictional resumes (r001-r010 hand-written, r011-r050 from
  the seeded `scripts/make_ground_truth.py`).
- `data/corpus/`: each ground truth rendered to DOCX by `scripts/build_corpus.py` (five
  layout templates, fixed core properties) and to PDF via LibreOffice.
- `data/bad_corpus/`: 30 files, each with known formatting faults and an expected rule list in
  `manifest.json` (`scripts/build_bad_corpus.py`).
- `report.json` and `compatibility.json` are committed; `tests/test_accuracy.py` and
  `tests/test_compat.py` regenerate them and require byte equality.

## Gate

Defined in `benchmark/runner.py` and not to be lowered: each gated backend (heuristic, tika)
needs ≥95% of fields overall and ≥90% in every required category; the linter must detect
≥95% of the bad corpus; determinism must be 1.0. pyresparser is measured and reported but
not gated (project decision, 2026-12-03).

## Configuration and security

All settings come from environment variables (`config.Settings`, prefix `ATS_`, plus
`API_KEY`); `.env.example` lists them. PII is not logged unless `ATS_LOG_PII=true`. No data
leaves the machine unless a commercial adapter is explicitly enabled with a key.
