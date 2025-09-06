"""
Analysis utilities for server monitor data stored in CSV/JSON/SQLite.

Designed to work with outputs produced by DataHandler backends and to be used
by scripts/analyze_data.py. Keeps dependencies optional and falls back to
stdlib if pandas is not available.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


ISO_FORMATS = [
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
]


def parse_iso(ts: str) -> Optional[datetime]:
    s = ts.replace("Z", "+00:00")
    for fmt in ISO_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


def parse_timespan(spec: str) -> timedelta:
    """Parse timespan like '30m', '12h', '7d' into timedelta."""
    spec = spec.strip().lower()
    if not spec:
        return timedelta(0)
    num = "".join(ch for ch in spec if ch.isdigit())
    unit = spec[len(num):] or "s"
    value = int(num) if num else 0
    if unit == "s":
        return timedelta(seconds=value)
    if unit == "m":
        return timedelta(minutes=value)
    if unit == "h":
        return timedelta(hours=value)
    if unit == "d":
        return timedelta(days=value)
    raise ValueError(f"Invalid timespan: {spec}")


def find_default_source(data_dir: Path) -> Tuple[Optional[Path], Optional[str]]:
    candidates = [
        (data_dir / "metrics.json", "json"),
        (data_dir / "metrics.csv", "csv"),
        (data_dir / "metrics.db", "db"),
    ]
    for path, kind in candidates:
        if path.exists():
            return path, kind
    return None, None


def _is_sqlite_db(path: Path) -> bool:
    """Quickly verify a file looks like a SQLite database by magic header."""
    try:
        with open(path, "rb") as f:
            header = f.read(16)
        return header == b"SQLite format 3\x00"
    except Exception:
        return False


def _extract_float(m: Dict[str, Any], *paths: Tuple[str, ...]) -> Optional[float]:
    for path in paths:
        # path can be a dotted string or tuple of keys
        keys = path if isinstance(path, tuple) else tuple(path.split("."))
        cur: Any = m
        ok = True
        for k in keys:
            if isinstance(cur, dict) and k in cur:
                cur = cur[k]
            else:
                ok = False
                break
        if ok and isinstance(cur, (int, float)):
            return float(cur)
    return None


def _avg(values: List[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


@dataclass
class BasicStats:
    count: int
    cpu_avg: Optional[float]
    cpu_min: Optional[float]
    cpu_max: Optional[float]
    mem_avg: Optional[float]
    mem_min: Optional[float]
    mem_max: Optional[float]
    disk_avg: Optional[float]
    proc_avg: Optional[float]
    uptime_avg: Optional[float]


def compute_basic_stats(records: Iterable[Dict[str, Any]]) -> BasicStats:
    cpu_vals: List[float] = []
    mem_vals: List[float] = []
    disk_vals: List[float] = []
    proc_vals: List[float] = []
    uptime_vals: List[float] = []

    count = 0
    for m in records:
        count += 1
        cpu = _extract_float(m, ("cpu", "usage_percent"), "cpu_usage_percent")
        if cpu is not None:
            cpu_vals.append(cpu)

        mem = _extract_float(
            m,
            ("memory", "physical", "usage_percent"),
            "memory_physical_usage_percent",
            "memory_usage_percent",
        )
        if mem is not None:
            mem_vals.append(mem)

        # Disk: try flat avg column, else compute avg of per-partition usage
        disk = _extract_float(m, "disk_usage_percent")
        if disk is None:
            disk_usage = m.get("disk", {}).get("usage") if isinstance(m.get("disk"), dict) else None
            if isinstance(disk_usage, dict):
                percs = []
                for part_data in disk_usage.values():
                    if isinstance(part_data, dict):
                        up = part_data.get("usage_percent")
                        if isinstance(up, (int, float)):
                            percs.append(float(up))
                if percs:
                    disk = sum(percs) / len(percs)
        if disk is not None:
            disk_vals.append(float(disk))

        pc = _extract_float(m, ("processes", "total_count"), "processes_total_count")
        if pc is not None:
            proc_vals.append(pc)

        up = _extract_float(m, ("system", "uptime", "seconds"), "system_uptime_seconds")
        if up is not None:
            uptime_vals.append(up)

    return BasicStats(
        count=count,
        cpu_avg=_avg(cpu_vals),
        cpu_min=min(cpu_vals) if cpu_vals else None,
        cpu_max=max(cpu_vals) if cpu_vals else None,
        mem_avg=_avg(mem_vals),
        mem_min=min(mem_vals) if mem_vals else None,
        mem_max=max(mem_vals) if mem_vals else None,
        disk_avg=_avg(disk_vals),
        proc_avg=_avg(proc_vals),
        uptime_avg=_avg(uptime_vals),
    )


def compute_percentiles(values: List[float], percentiles: List[int]) -> Dict[str, float]:
    if not values:
        return {}
    vals = sorted(values)
    out: Dict[str, float] = {}
    n = len(vals)
    for p in percentiles:
        if n == 1:
            out[f"p{p}"] = vals[0]
            continue
        rank = (p / 100) * (n - 1)
        lo = int(rank)
        hi = min(lo + 1, n - 1)
        frac = rank - lo
        out[f"p{p}"] = vals[lo] * (1 - frac) + vals[hi] * frac
    return out


def extract_metric_series(records: Iterable[Dict[str, Any]], metric: str) -> List[Tuple[datetime, float]]:
    series: List[Tuple[datetime, float]] = []
    for m in records:
        ts_raw = m.get("timestamp")
        ts = parse_iso(ts_raw) if isinstance(ts_raw, str) else None
        if not ts:
            continue
        val: Optional[float] = None
        if metric == "cpu":
            val = _extract_float(m, ("cpu", "usage_percent"), "cpu_usage_percent")
        elif metric == "memory":
            val = _extract_float(
                m,
                ("memory", "physical", "usage_percent"),
                "memory_physical_usage_percent",
                "memory_usage_percent",
            )
        elif metric == "disk":
            # Prefer aggregated field; else compute avg of partitions if present
            val = _extract_float(m, "disk_usage_percent")
            if val is None:
                disk = (m.get("disk") or {})
                usage = disk.get("usage") if isinstance(disk, dict) else None
                if isinstance(usage, dict) and usage:
                    percs = [
                        v.get("usage_percent")
                        for v in usage.values()
                        if isinstance(v, dict) and isinstance(v.get("usage_percent"), (int, float))
                    ]
                    if percs:
                        val = sum(percs) / len(percs)
        elif metric == "processes":
            val = _extract_float(m, ("processes", "total_count"), "processes_total_count")
        elif metric == "uptime":
            val = _extract_float(m, ("system", "uptime", "seconds"), "system_uptime_seconds")
        if isinstance(val, (int, float)):
            series.append((ts, float(val)))
    series.sort(key=lambda x: x[0])
    return series


def rolling_average(series: List[Tuple[datetime, float]], window: int) -> List[Tuple[datetime, float]]:
    if window <= 1:
        return series
    out: List[Tuple[datetime, float]] = []
    buf: List[float] = []
    for ts, v in series:
        buf.append(v)
        if len(buf) > window:
            buf.pop(0)
        out.append((ts, sum(buf) / len(buf)))
    return out


def analyze_top_processes(records: Iterable[Dict[str, Any]], by: str = "cpu", top_n: int = 5) -> List[Dict[str, Any]]:
    # Aggregate process samples across records by name (fallback to pid)
    score_key = "cpu" if by == "cpu" else "memory"
    agg: Dict[str, Dict[str, Any]] = {}
    for m in records:
        proc = m.get("processes")
        if not isinstance(proc, dict):
            continue
        # Accept a variety of shapes: 'top_cpu', 'top_memory', or generic list under 'top'
        candidates = []
        for key in ("top_cpu", "top_memory", "top", "top_processes"):
            if isinstance(proc.get(key), list):
                candidates = proc[key]
                break
        # If nothing, scan for list values in processes
        if not candidates:
            for v in proc.values():
                if isinstance(v, list):
                    candidates = v
                    break
        for p in candidates or []:
            if not isinstance(p, dict):
                continue
            name = str(p.get("name") or p.get("cmdline") or p.get("pid") or "unknown")
            cpu = p.get("cpu_percent") or p.get("cpu")
            mem = p.get("memory_percent") or p.get("mem")
            rec = agg.setdefault(name, {"name": name, "samples": 0, "cpu_values": [], "mem_values": []})
            if isinstance(cpu, (int, float)):
                rec["cpu_values"].append(float(cpu))
            if isinstance(mem, (int, float)):
                rec["mem_values"].append(float(mem))
            rec["samples"] += 1
    # Reduce
    out: List[Dict[str, Any]] = []
    for rec in agg.values():
        cpu_vals = rec["cpu_values"]
        mem_vals = rec["mem_values"]
        out.append(
            {
                "name": rec["name"],
                "samples": rec["samples"],
                "avg_cpu": _avg(cpu_vals),
                "max_cpu": max(cpu_vals) if cpu_vals else None,
                "avg_mem": _avg(mem_vals),
                "max_mem": max(mem_vals) if mem_vals else None,
            }
        )
    key = (lambda r: (r["avg_cpu"] or 0)) if by == "cpu" else (lambda r: (r["avg_mem"] or 0))
    out.sort(key=key, reverse=True)
    return out[: top_n]


def load_json_records(path: Path, since: Optional[datetime] = None) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    if not path.exists():
        return records
    # Determine if it's JSON lines or an array
    text = path.read_text(encoding="utf-8") if path.stat().st_size < 5_000_000 else None
    if text and text.strip().startswith("["):
        data = json.loads(text)
        iterable = data
    else:
        # JSONL streaming
        iterable = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    iterable.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    if since is None:
        return list(iterable)
    out: List[Dict[str, Any]] = []
    for m in iterable:
        ts = m.get("timestamp")
        dt = parse_iso(ts) if isinstance(ts, str) else None
        if dt and dt >= since:
            out.append(m)
    return out


def load_csv_records(path: Path, since: Optional[datetime] = None) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not path.exists():
        return rows
    with open(path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if since is not None:
                ts = row.get("timestamp")
                dt = parse_iso(ts) if ts else None
                if not dt or dt < since:
                    continue
            rows.append(row)
    return rows


def load_db_stats(path: Path, timespan: Optional[timedelta] = None) -> BasicStats:
    if not path.exists() or not _is_sqlite_db(path):
        return BasicStats(0, None, None, None, None, None, None, None, None, None)
    try:
        conn = sqlite3.connect(str(path))
    except sqlite3.DatabaseError:
        return BasicStats(0, None, None, None, None, None, None, None, None, None)
    try:
        params: Tuple[Any, ...] = ()
        where = ""
        if timespan and timespan.total_seconds() > 0:
            end = datetime.now().isoformat()
            start = (datetime.now() - timespan).isoformat()
            where = "WHERE timestamp BETWEEN ? AND ?"
            params = (start, end)

        def agg(col: str) -> Tuple[Optional[float], Optional[float], Optional[float], int]:
            q = f"SELECT AVG({col}), MIN({col}), MAX({col}), COUNT({col}) FROM metrics {where}"
            cur = conn.execute(q, params)
            avg, mn, mx, cnt = cur.fetchone()
            return avg, mn, mx, cnt

        cpu_avg, cpu_min, cpu_max, cpu_cnt = agg("cpu_usage_percent")
        mem_avg, mem_min, mem_max, mem_cnt = agg("memory_usage_percent")
        disk_avg, _, _, _ = agg("disk_usage_percent")
        proc_avg, _, _, _ = agg("process_count")
        uptime_avg, _, _, _ = agg("uptime_seconds")

        # Count rows in time window
        cur = conn.execute(f"SELECT COUNT(*) FROM metrics {where}", params)
        total = cur.fetchone()[0]
        return BasicStats(
            count=int(total or 0),
            cpu_avg=cpu_avg,
            cpu_min=cpu_min,
            cpu_max=cpu_max,
            mem_avg=mem_avg,
            mem_min=mem_min,
            mem_max=mem_max,
            disk_avg=disk_avg,
            proc_avg=proc_avg,
            uptime_avg=uptime_avg,
        )
    finally:
        conn.close()


def extract_db_series(path: Path, metric: str, timespan: Optional[timedelta] = None) -> List[Tuple[datetime, float]]:
    """Return (timestamp, value) series from SQLite DB for a given metric column."""
    if not path.exists() or not _is_sqlite_db(path):
        return []
    column_map = {
        'cpu': 'cpu_usage_percent',
        'memory': 'memory_usage_percent',
        'disk': 'disk_usage_percent',
        'processes': 'process_count',
        'uptime': 'uptime_seconds',
    }
    col = column_map.get(metric)
    if not col:
        return []
    where = "WHERE {col} IS NOT NULL".format(col=col)
    params: Tuple[Any, ...] = ()
    if timespan and timespan.total_seconds() > 0:
        end = datetime.now().isoformat()
        start = (datetime.now() - timespan).isoformat()
        where += " AND timestamp BETWEEN ? AND ?"
        params = (start, end)
    series: List[Tuple[datetime, float]] = []
    try:
        conn = sqlite3.connect(str(path))
    except sqlite3.DatabaseError:
        return []
    try:
        cur = conn.execute(f"SELECT timestamp, {col} FROM metrics {where} ORDER BY timestamp", params)
        for ts, val in cur.fetchall():
            if val is None:
                continue
            dt = parse_iso(ts) if isinstance(ts, str) else None
            if not dt:
                continue
            try:
                series.append((dt, float(val)))
            except Exception:
                continue
    finally:
        conn.close()
    return series


def load_db_json_records(path: Path, timespan: Optional[timedelta] = None) -> List[Dict[str, Any]]:
    """Load full JSON records from DB's data_json column within a timespan."""
    if not path.exists() or not _is_sqlite_db(path):
        return []
    where = ""
    params: Tuple[Any, ...] = ()
    if timespan and timespan.total_seconds() > 0:
        end = datetime.now().isoformat()
        start = (datetime.now() - timespan).isoformat()
        where = "WHERE timestamp BETWEEN ? AND ?"
        params = (start, end)
    rows: List[Dict[str, Any]] = []
    try:
        conn = sqlite3.connect(str(path))
    except sqlite3.DatabaseError:
        return []
    try:
        cur = conn.execute(f"SELECT data_json FROM metrics {where} ORDER BY timestamp", params)
        for (data_json,) in cur.fetchall():
            try:
                rows.append(json.loads(data_json))
            except Exception:
                continue
    finally:
        conn.close()
    return rows
