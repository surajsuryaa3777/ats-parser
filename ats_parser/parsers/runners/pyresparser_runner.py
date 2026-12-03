"""Out-of-process runner for pyresparser (runs in its own Python 3.9 + spaCy 2 venv).

pyresparser's bundled NER model only loads under spaCy 2, which cannot be installed
next to spaCy 3. The main package therefore calls this file with the interpreter from
``scripts/setup_pyresparser.sh``. It must stay Python 3.9-compatible and import nothing
from ``ats_parser``.

Usage: python pyresparser_runner.py FILE [FILE ...]  -> one JSON object per line.
"""

import json
import sys
import warnings


def main(paths: list[str]) -> None:
    """Parse each path and print one JSON line per file."""
    warnings.filterwarnings("ignore")
    from pyresparser import ResumeParser

    for path in paths:
        try:
            data = ResumeParser(path).get_extracted_data()
            out = {"path": path, "ok": True, "data": data}
        except Exception as exc:  # noqa: BLE001 - report any third-party failure as data
            out = {"path": path, "ok": False, "error": type(exc).__name__ + ": " + str(exc)}
        sys.stdout.write(json.dumps(out, sort_keys=True) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main(sys.argv[1:])
