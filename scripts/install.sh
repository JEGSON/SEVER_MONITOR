#!/usr/bin/env bash
set -euo pipefail

# Install project dependencies into a local virtual environment (.venv)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

echo "[install] Using repo root: $REPO_ROOT"

# Allow override: PYTHON=/path/to/python ./scripts/install.sh
PYTHON_BIN="${PYTHON:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "[install] '$PYTHON_BIN' not found; falling back to 'python'"
  PYTHON_BIN=python
fi

if [ ! -d .venv ]; then
  echo "[install] Creating virtual environment in .venv"
  "$PYTHON_BIN" -m venv .venv
else
  echo "[install] Reusing existing virtual environment (.venv)"
fi

source .venv/bin/activate
echo "[install] Python: $(python --version)"

echo "[install] Upgrading packaging tools"
python -m pip install --upgrade pip setuptools wheel

echo "[install] Installing requirements"
pip install -r requirements.txt

echo "[install] Done. Activate with: source .venv/bin/activate"
