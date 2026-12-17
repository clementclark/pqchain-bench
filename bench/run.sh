#!/usr/bin/env bash
# macOS / Linux: creates a virtual environment, installs everything and runs the pipeline.
# Usage: ./run.sh            (full run)
#        ./run.sh --quick    (short check)
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
if [ ! -d .venv ]; then "$PY" -m venv .venv; fi
. .venv/bin/activate
pip install --upgrade pip >/dev/null
pip install -r requirements.txt
python run_all.py "$@"
