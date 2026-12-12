#!/usr/bin/env bash
# Runs environment, upstream-integrity, server, and optional live browser diagnostics.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
VENV_CLI="${REPO_ROOT}/.venv/bin/ai-audiostudio"

if [ ! -x "${VENV_CLI}" ]; then
  echo "ERROR: Virtual environment CLI not found at '${VENV_CLI}'. Run scripts/unix/install.sh first." >&2
  exit 1
fi

exec "${VENV_CLI}" diagnose "$@"
