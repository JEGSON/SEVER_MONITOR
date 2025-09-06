#!/usr/bin/env bash
set -euo pipefail

# Generate a daily performance report. Intended to be run by cron.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

if [ ! -x .venv/bin/python ]; then
  echo "[schedule] Bootstrapping virtualenv..."
  bash "$SCRIPT_DIR/install.sh"
fi

source .venv/bin/activate

python scripts/generate_report.py --last 24h --format auto --out "reports/summary_$(date +%Y%m%d).json"

echo "[schedule] Done."

# Example crontab (edit with: crontab -e):
# 0 23 * * * /bin/bash /path/to/repo/scripts/schedule_report.sh >> /path/to/repo/reports/cron.log 2>&1

