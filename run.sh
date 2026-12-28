#!/usr/bin/env sh
# Local development: starts the budget app on port 8080 and reloads when files change.
# Needs two settings for this session: BUDGET_PASSWORD (first login password) and BUDGET_SECRET (any long random text).
# Example:
#   export BUDGET_PASSWORD="choose-a-password"; export BUDGET_SECRET="$(openssl rand -hex 32)"; ./run.sh
# Stop with Ctrl+C.
set -eu
: "${BUDGET_PASSWORD:?Set BUDGET_PASSWORD first (see the example in run.sh)}"
: "${BUDGET_SECRET:?Set BUDGET_SECRET first (see the example in run.sh)}"
cd "$(dirname "$0")"
# Use the virtual environment from the install steps when it exists.
PY=python3
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; fi
exec "$PY" -m uvicorn main:app --host 127.0.0.1 --port 8080 --reload
