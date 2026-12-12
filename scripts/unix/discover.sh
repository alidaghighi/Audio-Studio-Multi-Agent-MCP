#!/usr/bin/env bash
# Cross-platform Phase 1 discovery wrapper for macOS and Linux.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
DISCOVER_PY="${REPO_ROOT}/scripts/discover.py"
VENV_PY="${REPO_ROOT}/.venv/bin/python"

if [ -x "${VENV_PY}" ]; then
  PYTHON_BIN="${VENV_PY}"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3)"
else
  echo "ERROR: Python 3.12+ not found. Run 'uv venv .venv --python 3.12' or install Python 3.12+." >&2
  exit 1
fi

exec "${PYTHON_BIN}" "${DISCOVER_PY}" "$@"
