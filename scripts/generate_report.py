#!/usr/bin/env python3
"""
Generate a summarized performance report from data/ (CSV/JSON/SQLite).

Examples:
  python scripts/generate_report.py --last 24h
  python scripts/generate_report.py --format db --last 7d --out reports/weekly.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
import sys as _sys

# Ensure local src/ is importable
_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC = _REPO_ROOT / "src"
if str(_SRC) not in _sys.path:
    _sys.path.insert(0, str(_SRC))

# Robust import of analysis module with typing for linters
analysis: Any
try:
    import analysis as _analysis  # type: ignore
    analysis = _analysis
except Exception:  # pragma: no cover
    import importlib.util as _importlib_util
    _spec = _importlib_util.spec_from_file_location("analysis", _SRC / "analysis.py")
    if _spec and _spec.loader:
        _mod = _importlib_util.module_from_spec(_spec)  # type: ignore
        _spec.loader.exec_module(_mod)  # type: ignore
        analysis = _mod
    else:
        raise


def make_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Generate performance summary report")
    p.add_argument("--source", "-s", help="Path to data file (CSV/JSON/SQLite)")
    p.add_argument("--format", "-f", choices=["auto", "csv", "json", "db"], default="auto")
    p.add_argument("--last", default="24h", help="Timespan to include (e.g., 6h, 7d); 0 for all")
    p.add_argument("--out", help="Output JSON path", default=None)
    p.add_argument("--window", type=int, default=10, help="Rolling average window for trend values")
    p.add_argument("--top-procs", type=int, default=5, help="Include top-N processes (if data supports)")
    return p


def main(argv=None) -> int:
    args = make_parser().parse_args(argv)
    repo_root = _REPO_ROOT
    data_dir = repo_root / "data"
    reports_dir = repo_root / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    source = Path(args.source) if args.source else None
    kind = args.format

    if source is None or kind == "auto":
        guess_path, guess_kind = analysis.find_default_source(data_dir)
        if source is None:
            source = guess_path
        if kind == "auto":
            kind = guess_kind or "json"

    if not source or not source.exists():
        print("No data found. Run the monitor to generate data.")
        return 1

    timespan = analysis.parse_timespan(args.last) if args.last != "0" else timedelta(0)
    since = None if timespan.total_seconds() == 0 else datetime.now() - timespan

    report = {
        "generated_at": datetime.now().isoformat(),
        "source": str(source),
        "format": kind,
        "timespan": args.last,
        "window": args.window,
    }

    # Load and summarize
    if kind == "db":
        stats = analysis.load_db_stats(source, timespan if since else None)
        report["summary"] = stats.__dict__
        # Percentiles and trend from DB columns
        for metric in ("cpu", "memory"):
            series = analysis.extract_db_series(source, metric, timespan if since else None)
            vals = [v for _, v in series]
            report.setdefault("percentiles", {})[metric] = analysis.compute_percentiles(vals, [50, 95, 99])
            rolled = analysis.rolling_average(series, args.window)
            if rolled:
                report.setdefault("trend", {})[metric] = {
                    "last_value": rolled[-1][1],
                    "last_timestamp": rolled[-1][0].isoformat(),
                }
        # Top processes by reading JSON payloads if present
        if args.top_procs > 0:
            records = analysis.load_db_json_records(source, timespan if since else None)
            report["top_processes"] = analysis.analyze_top_processes(records, by="cpu", top_n=args.top_procs)
    else:
        if kind == "json":
            records = analysis.load_json_records(source, since)
        elif kind == "csv":
            records = analysis.load_csv_records(source, since)
        else:
            print(f"Unsupported format: {kind}")
            return 1
        stats = analysis.compute_basic_stats(records)
        report["summary"] = stats.__dict__
        # Percentiles and trend
        for metric in ("cpu", "memory"):
            series = analysis.extract_metric_series(records, metric)
            vals = [v for _, v in series]
            report.setdefault("percentiles", {})[metric] = analysis.compute_percentiles(vals, [50, 95, 99])
            rolled = analysis.rolling_average(series, args.window)
            if rolled:
                report.setdefault("trend", {})[metric] = {
                    "last_value": rolled[-1][1],
                    "last_timestamp": rolled[-1][0].isoformat(),
                }
        # Top processes
        if args.top_procs > 0:
            report["top_processes"] = analysis.analyze_top_processes(records, by="cpu", top_n=args.top_procs)

    # Write output
    out_path = Path(args.out) if args.out else (reports_dir / f"summary_{datetime.now():%Y%m%d}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
