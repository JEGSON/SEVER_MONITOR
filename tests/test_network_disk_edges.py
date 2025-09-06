import psutil

from src.utils import setup_logging
from src.metrics_collector import MetricsCollector


def make_collector(logger):
    config = {
        'network': {'enabled': True, 'connections': True},
        'disk': {'enabled': True, 'io_stats': True, 'usage': True},
        'cpu': {'enabled': True},
        'memory': {'enabled': True},
        'processes': {'enabled': False},
        'system': {'enabled': False},
    }
    return MetricsCollector(config=config, intervals={'default': 1}, logger=logger)


def test_network_connections_access_denied(monkeypatch):
    logger = setup_logging(level='DEBUG', log_file=None)
    mc = make_collector(logger)

    def _raise(*args, **kwargs):
        raise psutil.AccessDenied()

    monkeypatch.setattr(psutil, 'net_connections', _raise)

    res = mc._get_network_connections()
    assert isinstance(res, dict)
    # Either warning payload or empty dict accepted
    assert 'warning' in res or res == {}


def test_disk_io_counters_none(monkeypatch):
    logger = setup_logging(level='DEBUG', log_file=None)
    mc = make_collector(logger)

    monkeypatch.setattr(psutil, 'disk_io_counters', lambda perdisk=True: None)

    res = mc._get_disk_io_stats()
    assert isinstance(res, dict)
