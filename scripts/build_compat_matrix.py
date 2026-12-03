"""Write ``compatibility.json`` and ``compatibility.md`` (profile x field matrix).

    uv run python scripts/build_compat_matrix.py

Example:
    >>> import scripts.build_compat_matrix  # doctest: +SKIP
"""

from __future__ import annotations

from ats_parser.benchmark.compat import build_matrix, matrix_markdown
from ats_parser.config import REPO_ROOT
from ats_parser.service import canonical_json

BACKENDS = ["heuristic", "tika"]


def main() -> None:
    """Build and write the matrix files."""
    data = build_matrix(BACKENDS)
    (REPO_ROOT / "compatibility.json").write_text(canonical_json(data), encoding="utf-8")
    md = [
        "# Compatibility matrix\n",
        "Export -> re-parse -> diff for every ground truth (50) and profile, DOCX and PDF.",
        "Measures how reliably the bundled parsers read ats-parser's own exports;",
        "it is not a statement about any vendor ATS. Regenerate with",
        "`uv run python scripts/build_compat_matrix.py`; `tests/test_compat.py` checks it.\n",
    ]
    for b in BACKENDS:
        md.append(f"## Backend: {b}\n")
        md.append(matrix_markdown(data, b))
    (REPO_ROOT / "compatibility.md").write_text("\n".join(md), encoding="utf-8")


if __name__ == "__main__":
    main()
