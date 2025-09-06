from datetime import datetime

from src.utils import setup_logging
from src.data_handler import DataHandler


def sample_metrics():
    return {
        'timestamp': datetime.now().isoformat(),
        'hostname': 'test-host',
        'platform': 'TestOS',
        'cpu': {'usage_percent': 12.3},
        'memory': {'physical': {'usage_percent': 34.5, 'used_gb': 1.2, 'available_gb': 5.6}},
        'disk': {'usage': {'/': {'usage_percent': 50.0}}},
        'network': {'interfaces': {'lo0': {'bytes_sent': 100, 'bytes_recv': 200}}},
        'processes': {'total_count': 42},
        'system': {'uptime': {'seconds': 12345}},
    }


def test_data_handler_memory_buffer(tmp_path):
    logger = setup_logging(level='DEBUG', log_file=None)
    handler = DataHandler(config={}, logger=logger)

    assert handler.store_metrics(sample_metrics()) is True
    recent = handler.get_recent_metrics(10)
    assert isinstance(recent, list) and len(recent) >= 1

    stats = handler.get_storage_stats()
    assert 'memory_buffer_size' in stats and stats['memory_buffer_size'] >= 1


def test_data_handler_csv_backend(tmp_path):
    out_csv = tmp_path / 'metrics.csv'
    logger = setup_logging(level='DEBUG', log_file=None)
    handler = DataHandler(
        config={'file': {'enabled': True, 'format': 'csv', 'path': str(out_csv), 'rotate': True}},
        logger=logger,
    )

    assert handler.store_metrics(sample_metrics()) is True
    assert out_csv.exists()


def test_data_handler_json_backend(tmp_path):
    out_json = tmp_path / 'metrics.json'
    logger = setup_logging(level='DEBUG', log_file=None)
    handler = DataHandler(
        config={'file': {'enabled': True, 'format': 'json', 'path': str(out_json), 'rotate': True}},
        logger=logger,
    )

    assert handler.store_metrics(sample_metrics()) is True
    assert out_json.exists()
