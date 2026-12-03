"""Shared fixtures."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data" / "corpus"
GT = ROOT / "data" / "ground_truth"


@pytest.fixture(scope="session")
def corpus_files() -> list[Path]:
    files = sorted(p for p in CORPUS.iterdir() if p.suffix in (".docx", ".pdf"))
    assert files, "corpus missing: run scripts/build_corpus.py"
    return files
