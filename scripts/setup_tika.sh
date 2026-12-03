#!/usr/bin/env bash
# Download the Apache Tika server jar into .tika/ (used by the optional tika backend).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="${TIKA_VERSION:-2.9.2}"
mkdir -p "$ROOT/.tika"
curl -fsSL -o "$ROOT/.tika/tika-server.jar" \
  "https://repo1.maven.org/maven2/org/apache/tika/tika-server-standard/$VERSION/tika-server-standard-$VERSION.jar"
md5sum "$ROOT/.tika/tika-server.jar" | cut -d' ' -f1 > "$ROOT/.tika/tika-server.jar.md5"
echo "tika ready: set ATS_ENABLE_TIKA=true (needs Java)"
