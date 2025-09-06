# Server Monitor

A robust, extensible server performance monitoring tool with configurable metrics collection, multiple output backends (console, CSV, JSON, SQLite), and a simple alert manager.

## Features

- CPU, memory, disk, network, process, and system metrics (via `psutil`)
- Pluggable data handling: in-memory buffer, CSV/JSON files, and SQLite DB
- Basic alerting with thresholds and multiple delivery options
- Structured logging with rotation
- CLI with flexible overrides

## Architecture

- Metrics collection: `src/metrics_collector.py` (psutil) gathers CPU, memory, disk, network, process and system stats.
- Data handling: `src/data_handler.py` writes CSV/JSON/SQLite and buffers recent metrics in memory.
- Alerting: `src/alert_manager.py` evaluates metrics against thresholds and delivers to console/file.
- Orchestration: `src/server_monitor.py` runs the monitor, handles shutdown, and draws the live view.
- Analysis: `scripts/analyze_data.py` and `scripts/generate_report.py` summarize and report stored data.

## Quickstart

1.Install dependencies into a local virtual environment:

```bash
bash scripts/install.sh
```

2.Run the monitor with default configuration:

```bash
bash scripts/run_monitor.sh -c config/monitor_config.yaml
```

3.See CLI options:

```bash
bash scripts/run_monitor.sh -h
```

## Configuration

- Main config: `config/monitor_config.yaml`
- Alert thresholds: `config/alert_thresholds.yaml`

Override key settings via CLI flags. Example:

```bash
bash scripts/run_monitor.sh --interval 10 --metrics cpu,memory --verbose
```

## Data Directory

Default outputs (configurable in `config/monitor_config.yaml`):

- `data/metrics.csv` Flattened CSV rows
- `data/metrics.json` JSON Lines or JSON array (if `format: json`)
- `data/metrics.db` SQLite database (if `output.database.enabled: true`)

Summarize recent performance data:

```bash
python scripts/analyze_data.py --last 24h
```

Explicitly choose a source/format:

```bash
python scripts/analyze_data.py --source data/metrics.json --format json --last 6h
python scripts/analyze_data.py --format db --last 7d
```

## Packaging

Installable as top-level modules from `src/` using `setup.py`. A console entry point `server-monitor` is provided:

```bash
pip install .
server-monitor --help
```

## Tests

Run tests with pytest (ensure `src/` is on the path via `tests/conftest.py`):

```bash
. .venv/bin/activate
pytest -q
```

## License

MIT (see `LICENSE` if provided).

## Live Dashboard

The console output supports an in-place live dashboard using Rich.

- Enable/disable via config: `output.console.live: true|false` (default true).
- Or via CLI: add `--live` or `--no-live` when running the monitor:

```bash
bash scripts/run_monitor.sh --live
bash scripts/run_monitor.sh --no-live
```

## Docker

Build and run the monitor in a container.

```bash
docker build -t server-monitor:latest .
docker run --rm -it \
  -v "$(pwd)/data:/app/data" \
  -v "$(pwd)/logs:/app/logs" \
  -v "$(pwd)/config:/app/config:ro" \
  server-monitor:latest \
  -c /app/config/monitor_config.yaml \
  --live --interval 2 --metrics cpu,memory,disk
```

Adjust the config by mounting your `config/` directory if needed.

## Docker Compose

Quick one-command run with Compose:

```bash
docker compose up --build
```

This uses `docker-compose.yml` to build and start the monitor with volumes mapped to `./data`, `./logs`, and `./config`.
Edit the `command:` array in `docker-compose.yml` to toggle `--live` and adjust metrics/interval.

## Systemd Service

An example user service is provided at `deploy/server-monitor.service`.
Update paths to match your environment, then:

```bash
mkdir -p ~/.config/systemd/user
cp deploy/server-monitor.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now server-monitor
```

## CI

GitHub Actions workflow at `.github/workflows/ci.yml` installs dependencies, runs lint (flake8) and tests (pytest).

## Extending

- Add metrics: implement a new method in `MetricsCollector` and wire it into `collect_all_metrics` behind a config flag.
- Add storage: create a handler (like CSV/JSON/Database) and register it in `DataHandler._initialize_storage_backends`.
- Add alert rules: expand `AlertManager.check_alerts` or provide a custom rule evaluator.

## Repository Structure

```python
.
├── config/               # YAML configs (monitor, alerts)
├── data/                 # Output data (CSV/JSON/SQLite)
├── deploy/               # systemd unit example
├── logs/                 # Log files (created at runtime)
├── reports/              # Generated reports (JSON)
├── scripts/              # Helper scripts (install, run, analyze, report)
├── src/                  # Application source code
├── tests/                # Pytest tests
├── Dockerfile            # Container build
├── docker-compose.yml    # Compose for one-command run
└── .github/workflows/    # CI configuration
```
