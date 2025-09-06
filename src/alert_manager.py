"""
Alert Manager - Evaluates metrics against thresholds and triggers alerts.

This is a minimal implementation to satisfy imports and basic flow.
It supports a console notifier and a no-op close method.
"""

from typing import Dict, Any
import logging
from pathlib import Path
import json


class AlertManager:
    def __init__(self, config: Dict[str, Any], logger: logging.Logger):
        self.config = config or {}
        self.logger = logger
        self.enabled = self.config.get('enabled', False)

        # Optional delivery configuration
        self.delivery = self.config.get('delivery', {})
        self.console_enabled = self.delivery.get('console', {}).get('enabled', True)
        self.file_sink_path = None
        file_cfg = self.delivery.get('file', {})
        if file_cfg.get('enabled') and file_cfg.get('path'):
            self.file_sink_path = Path(file_cfg['path'])
            self.file_sink_path.parent.mkdir(parents=True, exist_ok=True)

        # Thresholds file (optional)
        self.thresholds = {}
        thresholds_file = self.config.get('config_file')
        if thresholds_file and Path(thresholds_file).exists():
            try:
                import yaml
                with open(thresholds_file, 'r', encoding='utf-8') as f:
                    self.thresholds = yaml.safe_load(f) or {}
            except Exception as e:
                self.logger.warning(f"Could not load alert thresholds: {e}")

        self.logger.info("AlertManager initialized")

    def check_alerts(self, metrics: Dict[str, Any]) -> None:
        """Minimal alert check: logs high CPU or memory usage if thresholds set."""
        if not self.enabled:
            return

        alerts = []

        # Example simple checks using thresholds if available
        cpu_cfg = (self.thresholds.get('cpu') or {}).get('usage') or {}
        cpu_threshold = cpu_cfg.get('warning', 90.0)
        cpu = (metrics.get('cpu') or {}).get('usage_percent')
        if isinstance(cpu, (int, float)) and cpu >= cpu_threshold:
            alerts.append({
                'type': 'cpu_usage',
                'level': 'warning',
                'value': cpu,
                'threshold': cpu_threshold,
            })

        mem_cfg = (self.thresholds.get('memory') or {}).get('usage') or {}
        mem_threshold = mem_cfg.get('warning', 90.0)
        mem = ((metrics.get('memory') or {}).get('physical') or {}).get('usage_percent')
        if isinstance(mem, (int, float)) and mem >= mem_threshold:
            alerts.append({
                'type': 'memory_usage',
                'level': 'warning',
                'value': mem,
                'threshold': mem_threshold,
            })

        if not alerts:
            return

        # Deliver alerts
        for alert in alerts:
            msg = f"ALERT: {alert['type']}={alert['value']} (>= {alert['threshold']})"
            if self.console_enabled:
                self.logger.warning(msg)

            if self.file_sink_path:
                try:
                    with open(self.file_sink_path, 'a', encoding='utf-8') as f:
                        f.write(json.dumps({'timestamp': metrics.get('timestamp'), **alert}) + "\n")
                except Exception as e:
                    self.logger.error(f"Failed writing alert to file: {e}")

    def close(self) -> None:
        """No-op close for symmetry with other components."""
        pass
