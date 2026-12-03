#!/usr/bin/env bash
# Download the Apache Tika server jar into .tika/ (used by the optional tika backend).
# Each mirror is retried with backoff (Maven Central occasionally answers a transient 404);
# the default version is checked against a pinned SHA-256.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="${TIKA_VERSION:-2.9.2}"
PINNED_SHA256_2_9_2="379cdb319b80618d166057beecdb445b677d099c438ec026e5810239c1cd03d5"
JAR="$ROOT/.tika/tika-server.jar"
URLS=(
  "https://repo1.maven.org/maven2/org/apache/tika/tika-server-standard/$VERSION/tika-server-standard-$VERSION.jar"
  "https://archive.apache.org/dist/tika/$VERSION/tika-server-standard-$VERSION.jar"
)
mkdir -p "$ROOT/.tika"
ok=0
for url in "${URLS[@]}"; do
  if curl -fsSL --retry 4 --retry-all-errors --retry-delay 5 -o "$JAR.part" "$url"; then
    ok=1
    break
  fi
  echo "download failed: $url" >&2
done
if [ "$ok" -ne 1 ]; then
  rm -f "$JAR.part"
  echo "could not download Tika $VERSION from any mirror" >&2
  exit 1
fi
if [ "$VERSION" = "2.9.2" ]; then
  echo "$PINNED_SHA256_2_9_2  $JAR.part" | sha256sum -c --quiet - || { rm -f "$JAR.part"; exit 1; }
fi
mv "$JAR.part" "$JAR"
md5sum "$JAR" | cut -d' ' -f1 > "$JAR.md5"
echo "tika ready: set ATS_ENABLE_TIKA=true (needs Java)"
