#!/bin/bash
# Double-click this file in Finder to start the Resume ATS Checker.
# It updates the app, starts it on this computer only, and opens it in your browser.
# Keep this window open while you use the checker. Close it to stop.

cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
PORT=8765
URL="http://127.0.0.1:$PORT"

say_line() { printf '\n%s\n' "$1"; }
fail() {
  say_line "Something went wrong: $1"
  say_line "You can close this window. Send a screenshot of it to get help."
  read -r -p "Press Enter to close…" _
  exit 1
}

# Already running (e.g. double-clicked twice)? Just open the browser.
if curl -fsS "$URL/health" >/dev/null 2>&1; then
  open "$URL/"
  say_line "The checker is already running. It has been opened in your browser."
  exit 0
fi

say_line "Resume ATS Checker"
say_line "Checking for updates…"
if command -v git >/dev/null 2>&1 && [ -d .git ]; then
  git pull --ff-only --quiet 2>/dev/null || say_line "(Could not update right now. Starting the version you have.)"
fi

command -v uv >/dev/null 2>&1 || fail "the 'uv' tool was not found. Install it with Homebrew: brew install uv"

say_line "Getting ready (the first start can take a few minutes)…"
uv sync --quiet || fail "could not install what the checker needs."

# PDF downloads need LibreOffice. Use the Mac app if it is installed.
if ! command -v soffice >/dev/null 2>&1 && [ -x "/Applications/LibreOffice.app/Contents/MacOS/soffice" ]; then
  export ATS_SOFFICE_BIN="/Applications/LibreOffice.app/Contents/MacOS/soffice"
fi

# Open the browser once the server answers.
(
  for _ in $(seq 1 120); do
    if curl -fsS "$URL/health" >/dev/null 2>&1; then open "$URL/"; exit 0; fi
    sleep 1
  done
) &

say_line "Starting… your browser will open in a moment at $URL"
say_line "Keep this window open while you use the checker. Close it when you are done."
# 127.0.0.1 = only this computer can reach it. Resumes are never sent anywhere.
exec uv run --quiet uvicorn ats_parser.api.app:app --host 127.0.0.1 --port "$PORT" --log-level warning
