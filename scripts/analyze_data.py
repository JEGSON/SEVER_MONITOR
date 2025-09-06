#!/usr/bin/env python3
"""
Analyze server performance metrics stored in data/ (CSV/JSON/SQLite).

Examples:
  python scripts/analyze_data.py --last 24h
  python scripts/analyze_data.py --source data/metrics.json --format json
  python scripts/analyze_data.py --format db --last 7d
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

try:
    from rich.console import Console as _Console
    from rich.table import Table as _Table
    RICH = True
    Console = _Console  # type: ignore[assignment]
    Table = _Table      # type: ignore[assignment]
except Exception:
    RICH = False
    Console = None  # type: Any
    Table = None    # type: Any

# Add src/ to import path for local usage without install
import sys as _sys
_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC = _REPO_ROOT / "src"
if str(_SRC) not in _sys.path:
    _sys.path.insert(0, str(_SRC))

# Robust import of analysis module
try:
    import analysis  # type: ignore
except Exception:  # pragma: no cover
    import importlib.util as _importlib_util
    _spec = _importlib_util.spec_from_file_location("analysis", _SRC / "analysis.py")
    if _spec and _spec.loader:
        analysis = _importlib_util.module_from_spec(_spec)  # type: ignore
        _spec.loader.exec_module(analysis)  # type: ignore
    else:
        raise


def make_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Analyze server performance metrics from data/")
    p.add_argument("--source", "-s", help="Path to data file (CSV/JSON/SQLite)")
    p.add_argument(
        "--format",
        "-f",
        choices=["auto", "csv", "json", "db"],
        default="auto",
        help="Input format; auto-detects by default",
    )
    p.add_argument(
        "--last",
        default="24h",
        help="Only include the most recent timespan (e.g., 30m, 12h, 7d); 0 for all",
    )
    p.add_argument(
        "--output",
        choices=["table", "json"],
        default="table",
        help="Output format",
    )
    return p


def output_stats(stats, fmt: str) -> None:
    if fmt == "json":
        print(
            json.dumps(
                {
                    "count": stats.count,
                    "cpu_avg": stats.cpu_avg,
                    "cpu_min": stats.cpu_min,
                    "cpu_max": stats.cpu_max,
                    "memory_avg": stats.mem_avg,
                    "memory_min": stats.mem_min,
                    "memory_max": stats.mem_max,
                    "disk_avg": stats.disk_avg,
                    "process_count_avg": stats.proc_avg,
                    "uptime_seconds_avg": stats.uptime_avg,
                },
                indent=2,
            )
        )
        return

    if RICH and Console and Table:
        console = Console()
        table = Table(title="Server Performance Summary")
        table.add_column("Metric")
        table.add_column("Avg", justify="right")
        table.add_column("Min", justify="right")
        table.add_column("Max", justify="right")
        table.add_row("Samples", str(stats.count), "-", "-")
        table.add_row("CPU %", _fmt(stats.cpu_avg), _fmt(stats.cpu_min), _fmt(stats.cpu_max))
        table.add_row(
            "Memory %", _fmt(stats.mem_avg), _fmt(stats.mem_min), _fmt(stats.mem_max)
        )
        table.add_row("Disk %", _fmt(stats.disk_avg), "-", "-")
        table.add_row("Proc Count", _fmt(stats.proc_avg), "-", "-")
        table.add_row("Uptime s", _fmt(stats.uptime_avg), "-", "-")
        console.print(table)
    else:
        # Plain text fallback
        print("Server Performance Summary")
        print(f"Samples: {stats.count}")
        print(f"CPU %   avg={_fmt(stats.cpu_avg)} min={_fmt(stats.cpu_min)} max={_fmt(stats.cpu_max)}")
        print(f"Memory% avg={_fmt(stats.mem_avg)} min={_fmt(stats.mem_min)} max={_fmt(stats.mem_max)}")
        print(f"Disk %  avg={_fmt(stats.disk_avg)}")
        print(f"Procs   avg={_fmt(stats.proc_avg)}")
        print(f"Uptime  avg={_fmt(stats.uptime_avg)} s")


def _fmt(val) -> str:
    return "-" if val is None else f"{val:.2f}"


def main(argv=None) -> int:
    args = make_parser().parse_args(argv)
    repo_root = Path(__file__).resolve().parents[1]
    data_dir = repo_root / "data"

    source = Path(args.source) if args.source else None
    kind = args.format

    if source is None or kind == "auto":
        guess_path, guess_kind = analysis.find_default_source(data_dir)
        if source is None:
            source = guess_path
        if kind == "auto":
            kind = guess_kind or "json"

    if not source:
        print("No data source found in data/. Run the monitor to generate data.")
        return 1
    if not source.exists():
        print(f"Data source not found: {source}")
        return 1

    timespan = analysis.parse_timespan(args.last) if args.last != "0" else timedelta(0)
    since = None if timespan.total_seconds() == 0 else datetime.now() - timespan

    if kind == "db":
        stats = analysis.load_db_stats(source, timespan if since else None)
        output_stats(stats, args.output)
        return 0

    if kind == "json":
        records = analysis.load_json_records(source, since)
    elif kind == "csv":
        records = analysis.load_csv_records(source, since)
    else:
        print(f"Unsupported format: {kind}")
        return 1

    stats = analysis.compute_basic_stats(records)
    output_stats(stats, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
