#!/usr/bin/env bash
# Run PO Crosscheck from source on macOS or Linux (needs Python 3.10+).
# First run creates a private .venv here and installs the app; later runs start instantly.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)'; then PY="$c"; break; fi
  done
fi
if [ -z "$PY" ]; then
  echo "Python 3.10 or newer is required. macOS: 'brew install python' or https://www.python.org/downloads/"
  exit 1
fi
if [ ! -x .venv/bin/po-crosscheck ]; then
  echo "First run: setting up (about a minute)…"
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet .
fi
exec .venv/bin/po-crosscheck "$@"
