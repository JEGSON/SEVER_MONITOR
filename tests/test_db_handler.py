from datetime import datetime
from src.utils import setup_logging
from src.data_handler import DataHandler

def sample_metrics():
    return {
        'timestamp': datetime.now().isoformat(),
        'hostname': 'test-host',
        'platform': 'TestOS',
        'cpu': {'usage_percent': 42.0},
        'memory': {'physical': {'usage_percent': 55.0, 'used_gb': 2.3, 'available_gb': 5.0}},
        'disk': {'usage': {'/': {'usage_percent': 67.0}}},
        'network': {'interfaces': {'lo0': {'bytes_sent': 100, 'bytes_recv': 200}}},
        'processes': {'total_count': 10},
        'system': {'uptime': {'seconds': 1000}},
    }


def test_database_handler_roundtrip(tmp_path):
    db_path = tmp_path / 'metrics.db'
    logger = setup_logging(level='DEBUG', log_file=None)
    handler = DataHandler(
        config={'database': {'enabled': True, 'type': 'sqlite', 'path': str(db_path)}},
        logger=logger,
    )

    assert handler.store_metrics(sample_metrics()) is True

    # Stats should reflect at least one record
    stats = handler.db_handler.get_database_stats()
    assert isinstance(stats, dict)
    assert stats.get('record_count', 0) >= 1
    handler.close()
