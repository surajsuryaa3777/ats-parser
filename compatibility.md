# Compatibility matrix

Export -> re-parse -> diff for every ground truth (50) and profile, DOCX and PDF.
Measures how reliably the bundled parsers read ats-parser's own exports;
it is not a statement about any vendor ATS. Regenerate with
`uv run python scripts/build_compat_matrix.py`; `tests/test_compat.py` checks it.

## Backend: heuristic

| Profile | name | email | phone | location | work.title | work.company | work.start | work.end | education.degree | education.institution | education.start | education.end | skills_present | Fields parsed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bayt | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1820/1820 fields parsed |
| greenhouse | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1820/1820 fields parsed |
| icims | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1820/1820 fields parsed |
| linkedin | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1820/1820 fields parsed |
| taleo | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1820/1820 fields parsed |
| workday | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1820/1820 fields parsed |

## Backend: tika

| Profile | name | email | phone | location | work.title | work.company | work.start | work.end | education.degree | education.institution | education.start | education.end | skills_present | Fields parsed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bayt | 100% | 100% | 100% | 100% | 96% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1812/1820 fields parsed |
| greenhouse | 100% | 100% | 100% | 100% | 96% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1812/1820 fields parsed |
| icims | 100% | 100% | 100% | 100% | 96% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1812/1820 fields parsed |
| linkedin | 100% | 100% | 100% | 100% | 96% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1812/1820 fields parsed |
| taleo | 100% | 100% | 100% | 100% | 96% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1812/1820 fields parsed |
| workday | 100% | 100% | 100% | 100% | 96% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 1812/1820 fields parsed |
