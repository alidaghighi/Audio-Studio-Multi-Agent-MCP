#!/usr/bin/env bash
# Cross-platform macOS/Linux installer for HeyPuter Audio Studio Multi-Agent MCP.
# Bootstraps .venv (via uv or python3 -m venv), installs Playwright Chromium, and runs `ai-audiostudio install`.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
VENV_CLI="${REPO_ROOT}/.venv/bin/ai-audiostudio"
VENV_PY="${REPO_ROOT}/.venv/bin/python"

cd "${REPO_ROOT}"

if [ ! -x "${VENV_CLI}" ]; then
  if command -v uv >/dev/null 2>&1; then
    echo "Bootstrapping .venv with uv..."
    uv sync --python 3.12
  elif command -v python3 >/dev/null 2>&1; then
    echo "Bootstrapping .venv with python3 -m venv..."
    python3 -m venv ".venv"
    "${VENV_PY}" -m pip install --upgrade pip
    "${VENV_PY}" -m pip install -e "."
  else
    echo "ERROR: Neither 'uv' nor 'python3' (3.12+) was found on PATH." >&2
    exit 1
  fi
  echo "Ensuring Playwright Chromium runtime is installed..."
  "${VENV_PY}" -m playwright install chromium
fi

exec "${VENV_CLI}" install "$@"
