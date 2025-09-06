#!/usr/bin/env bash
set -euo pipefail

# Run the server monitor using the local virtual environment

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

if [ ! -x .venv/bin/python ]; then
  echo "[run] No virtualenv found. Bootstrapping dependencies..."
  bash "$SCRIPT_DIR/install.sh"
fi

source .venv/bin/activate

echo "[run] Using Python: $(python --version)"
echo "[run] Launching monitor (args: $*)"

exec python src/server_monitor.py "$@"
