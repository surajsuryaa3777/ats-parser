#!/usr/bin/env bash
# Build-independent smoke test against a running ats-parser container.
# Usage: IMAGE=ats-parser:0.1.0 bash scripts/docker_smoke.sh
set -euo pipefail
IMAGE="${IMAGE:-ats-parser:0.1.0}"
KEY="smoke-$RANDOM"
FERNET="$(python3 -c 'import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())')"
docker rm -f ats-smoke >/dev/null 2>&1 || true
docker run -d --name ats-smoke -p 8000:8000 -e API_KEY="$KEY" -e ATS_ENCRYPTION_KEY="$FERNET" "$IMAGE" >/dev/null
trap 'docker rm -f ats-smoke >/dev/null 2>&1 || true' EXIT
for _ in $(seq 1 60); do curl -sf localhost:8000/health >/dev/null && break; sleep 1; done
H=(-H "X-API-Key: $KEY")
test "$(curl -s -o /dev/null -w '%{http_code}' localhost:8000/version)" = 401
curl -sf "${H[@]}" localhost:8000/version | grep -q '"0.1.0"'
curl -sf "${H[@]}" -F file=@data/corpus/r003.pdf localhost:8000/parse | grep -q 'Fatima Al Zahra Hassan'
curl -sf "${H[@]}" -F file=@data/bad_corpus/b01_table.docx localhost:8000/lint | grep -q '"L001"'
curl -sf "${H[@]}" -F file=@data/corpus/r002.docx -F "truth=<data/ground_truth/r002.json" \
  localhost:8000/diff | grep -q '21/21 fields parsed'
curl -sf "${H[@]}" -F file=@data/corpus/r002.docx localhost:8000/preview | grep -q '<!DOCTYPE html>'
curl -sf "${H[@]}" -F "resume=<data/ground_truth/r002.json" -F profile=bayt -F format=pdf \
  localhost:8000/export -o /tmp/ats-smoke.pdf
head -c5 /tmp/ats-smoke.pdf | grep -q '%PDF-'
ID="$(curl -sf "${H[@]}" -F file=@data/corpus/r001.pdf -F store=true localhost:8000/parse \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["stored_id"])')"
curl -sf -X DELETE "${H[@]}" "localhost:8000/resumes/$ID" | grep -q deleted
test "$(curl -s -o /dev/null -w '%{http_code}' "${H[@]}" "localhost:8000/resumes/$ID")" = 404
echo "docker smoke test passed"
