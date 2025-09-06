import json
from pathlib import Path

from utils import setup_logging
from alert_manager import AlertManager


def test_alert_manager_triggers_and_writes_file(tmp_path, caplog):
    # Create a small thresholds file to force alerts
    thresholds = tmp_path / 'thresholds.yaml'
    thresholds.write_text(
        """
cpu:
  usage:
    warning: 10.0
memory:
  usage:
    warning: 10.0
        """,
        encoding="utf-8",
    )

    alerts_log = tmp_path / 'alerts.log'
    logger = setup_logging(level='DEBUG', log_file=None)
    mgr = AlertManager(
        config={
            'enabled': True,
            'config_file': str(thresholds),
            'delivery': {
                'console': {'enabled': True},
                'file': {'enabled': True, 'path': str(alerts_log)},
            },
        },
        logger=logger,
    )

    metrics = {
        'timestamp': '2025-01-01T00:00:00',
        'cpu': {'usage_percent': 50.0},
        'memory': {'physical': {'usage_percent': 60.0}},
    }

    with caplog.at_level("WARNING"):
        mgr.check_alerts(metrics)

    # Check file written
    assert alerts_log.exists()
    content = alerts_log.read_text(encoding='utf-8').strip().splitlines()
    assert len(content) >= 1
    record = json.loads(content[0])
    assert record.get('type') in {'cpu_usage', 'memory_usage'}
