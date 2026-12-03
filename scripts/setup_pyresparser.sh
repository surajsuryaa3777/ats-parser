#!/usr/bin/env bash
# Create the isolated pyresparser environment (Python 3.9 + spaCy 2.3) at .venv-pyresparser.
# pyresparser's bundled model needs spaCy 2, which conflicts with the main spaCy 3 install.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${PYRESPARSER_VENV:-$ROOT/.venv-pyresparser}"
uv venv -p 3.9 "$VENV"
uv pip install --python "$VENV" \
  "pyresparser==1.0.6" "spacy==2.3.9" "nltk>=3.8,<3.9" "numpy<1.24" "pandas<2" "setuptools<70" \
  "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-2.3.1/en_core_web_sm-2.3.1.tar.gz"
"$VENV/bin/python" - <<'PY'
import nltk
for pkg in ["stopwords", "punkt", "averaged_perceptron_tagger", "wordnet", "maxent_ne_chunker", "words"]:
    nltk.download(pkg, quiet=True)
PY
echo "pyresparser ready: set ATS_PYRESPARSER_PYTHON=$VENV/bin/python and ATS_ENABLE_PYRESPARSER=true"
