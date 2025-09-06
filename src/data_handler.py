"""
Data Handler - Manages storage, retrieval, and processing of metrics data
Supports multiple output formats: CSV, JSON, SQLite database, and console display.
"""

import csv
import json
import sqlite3
import logging
import os
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional, Union
import threading
from collections import deque
import gzip


class DataHandler:
    """
    Handles storage, retrieval, and processing of performance metrics data.
    
    Supports multiple storage formats and provides data rotation,
    compression, and retrieval capabilities.
    """
    
    def __init__(self, config: Dict[str, Any], logger: logging.Logger):
        """
        Initialize the data handler.
        
        Args:
            config: Output configuration dictionary
            logger: Logger instance
        """
        self.config = config
        self.logger = logger
        
        # Storage backends
        self.csv_handler = None
        self.json_handler = None
        self.db_handler = None
        
        # In-memory storage for recent data
        self.memory_buffer = deque(maxlen=1000)  # Keep last 1000 entries
        self.buffer_lock = threading.Lock()
        
        # Initialize storage backends based on configuration
        self._initialize_storage_backends()
        
        self.logger.info("DataHandler initialized successfully")
    
    def _initialize_storage_backends(self):
        """Initialize storage backends based on configuration."""
        try:
            # Initialize CSV handler if enabled
            if self.config.get('file', {}).get('enabled', False):
                file_config = self.config['file']
                if file_config.get('format', 'csv').lower() == 'csv':
                    self.csv_handler = CSVHandler(file_config, self.logger)
                elif file_config.get('format', 'csv').lower() == 'json':
                    self.json_handler = JSONHandler(file_config, self.logger)
            
            # Initialize database handler if enabled
            if self.config.get('database', {}).get('enabled', False):
                db_config = self.config['database']
                self.db_handler = DatabaseHandler(db_config, self.logger)
            
        except Exception as e:
            self.logger.error(f"Error initializing storage backends: {e}")
            raise
    
    def store_metrics(self, metrics: Dict[str, Any]) -> bool:
        """
        Store metrics data using configured storage backends.
        
        Args:
            metrics: Metrics data dictionary
            
        Returns:
            bool: True if stored successfully
        """
        try:
            success = True
            
            # Store in memory buffer
            with self.buffer_lock:
                self.memory_buffer.append(metrics.copy())
            
            # Store in CSV if enabled
            if self.csv_handler:
                if not self.csv_handler.store_metrics(metrics):
                    success = False
            
            # Store in JSON if enabled
            if self.json_handler:
                if not self.json_handler.store_metrics(metrics):
                    success = False
            
            # Store in database if enabled
            if self.db_handler:
                if not self.db_handler.store_metrics(metrics):
                    success = False
            
            return success
            
        except Exception as e:
            self.logger.error(f"Error storing metrics: {e}")
            return False
    
    def get_recent_metrics(self, count: int = 100) -> List[Dict[str, Any]]:
        """
        Get recent metrics from memory buffer.
        
        Args:
            count: Number of recent entries to return
            
        Returns:
            List of recent metrics dictionaries
        """
        with self.buffer_lock:
            return list(self.memory_buffer)[-count:] if self.memory_buffer else []
    
    def get_metrics_by_timerange(self, start_time: datetime, end_time: datetime) -> List[Dict[str, Any]]:
        """
        Get metrics within a specific time range.
        
        Args:
            start_time: Start of time range
            end_time: End of time range
            
        Returns:
            List of metrics within the time range
        """
        if self.db_handler:
            return self.db_handler.get_metrics_by_timerange(start_time, end_time)
        else:
            # Fallback to memory buffer with time filtering
            results = []
            with self.buffer_lock:
                for entry in self.memory_buffer:
                    try:
                        timestamp = datetime.fromisoformat(entry['timestamp'].replace('Z', '+00:00'))
                        if start_time <= timestamp <= end_time:
                            results.append(entry)
                    except (KeyError, ValueError):
                        continue
            return results
    
    def get_aggregated_metrics(self, metric_type: str, aggregation: str = 'avg', 
                             hours: int = 24) -> Dict[str, Any]:
        """
        Get aggregated metrics for analysis.
        
        Args:
            metric_type: Type of metric to aggregate (cpu, memory, etc.)
            aggregation: Type of aggregation (avg, max, min)
            hours: Number of hours to look back
            
        Returns:
            Dictionary containing aggregated data
        """
        if self.db_handler:
            return self.db_handler.get_aggregated_metrics(metric_type, aggregation, hours)
        else:
            # Simple aggregation from memory buffer
            end_time = datetime.now()
            start_time = end_time - timedelta(hours=hours)
            metrics = self.get_metrics_by_timerange(start_time, end_time)
            
            return self._calculate_simple_aggregation(metrics, metric_type, aggregation)
    
    def _calculate_simple_aggregation(self, metrics: List[Dict[str, Any]], 
                                    metric_type: str, aggregation: str) -> Dict[str, Any]:
        """Calculate simple aggregation from metrics list."""
        if not metrics:
            return {}
        
        # Extract values for the specified metric type
        values = []
        for entry in metrics:
            if metric_type in entry and isinstance(entry[metric_type], dict):
                for key, value in entry[metric_type].items():
                    if isinstance(value, (int, float)):
                        values.append(value)
        
        if not values:
            return {}
        
        result = {}
        if aggregation == 'avg':
            result['average'] = sum(values) / len(values)
        elif aggregation == 'max':
            result['maximum'] = max(values)
        elif aggregation == 'min':
            result['minimum'] = min(values)
        elif aggregation == 'sum':
            result['sum'] = sum(values)
        
        result['count'] = len(values)
        result['metric_type'] = metric_type
        result['aggregation'] = aggregation
        
        return result
    
    def cleanup_old_data(self, days: int = 30):
        """
        Clean up old data from storage backends.
        
        Args:
            days: Number of days of data to keep
        """
        try:
            cutoff_date = datetime.now() - timedelta(days=days)
            
            if self.db_handler:
                self.db_handler.cleanup_old_data(cutoff_date)
            
            if self.csv_handler:
                self.csv_handler.rotate_files()
            
            if self.json_handler:
                self.json_handler.rotate_files()
            
            self.logger.info(f"Cleanup completed, keeping data newer than {cutoff_date}")
            
        except Exception as e:
            self.logger.error(f"Error during data cleanup: {e}")
    
    def export_data(self, format: str, output_path: str, start_time: datetime = None, 
                   end_time: datetime = None) -> bool:
        """
        Export data to specified format and location.
        
        Args:
            format: Export format ('csv', 'json')
            output_path: Path to save exported data
            start_time: Start time for data range
            end_time: End time for data range
            
        Returns:
            bool: True if export successful
        """
        try:
            # Get data to export
            if start_time and end_time:
                data = self.get_metrics_by_timerange(start_time, end_time)
            else:
                data = self.get_recent_metrics(1000)  # Export last 1000 entries
            
            if not data:
                self.logger.warning("No data to export")
                return False
            
            # Export based on format
            if format.lower() == 'csv':
                return self._export_to_csv(data, output_path)
            elif format.lower() == 'json':
                return self._export_to_json(data, output_path)
            else:
                self.logger.error(f"Unsupported export format: {format}")
                return False
                
        except Exception as e:
            self.logger.error(f"Error exporting data: {e}")
            return False
    
    def _export_to_csv(self, data: List[Dict[str, Any]], output_path: str) -> bool:
        """Export data to CSV format."""
        try:
            if not data:
                return False
            
            # Flatten the data structure for CSV
            flattened_data = []
            for entry in data:
                flat_entry = self._flatten_dict(entry)
                flattened_data.append(flat_entry)
            
            # Get all possible fieldnames
            fieldnames = set()
            for entry in flattened_data:
                fieldnames.update(entry.keys())
            fieldnames = sorted(list(fieldnames))
            
            # Write to CSV
            with open(output_path, 'w', newline='', encoding='utf-8') as csvfile:
                writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(flattened_data)
            
            self.logger.info(f"Data exported to CSV: {output_path}")
            return True
            
        except Exception as e:
            self.logger.error(f"Error exporting to CSV: {e}")
            return False
    
    def _export_to_json(self, data: List[Dict[str, Any]], output_path: str) -> bool:
        """Export data to JSON format."""
        try:
            with open(output_path, 'w', encoding='utf-8') as jsonfile:
                json.dump(data, jsonfile, indent=2, default=str)
            
            self.logger.info(f"Data exported to JSON: {output_path}")
            return True
            
        except Exception as e:
            self.logger.error(f"Error exporting to JSON: {e}")
            return False
    
    def _flatten_dict(self, d: Dict[str, Any], parent_key: str = '', sep: str = '_') -> Dict[str, Any]:
        """Flatten nested dictionary for CSV export."""
        items = []
        for k, v in d.items():
            new_key = f"{parent_key}{sep}{k}" if parent_key else k
            if isinstance(v, dict):
                items.extend(self._flatten_dict(v, new_key, sep=sep).items())
            elif isinstance(v, list) and len(v) > 0 and isinstance(v[0], dict):
                # Handle list of dictionaries
                for i, item in enumerate(v):
                    if isinstance(item, dict):
                        items.extend(self._flatten_dict(item, f"{new_key}_{i}", sep=sep).items())
                    else:
                        items.append((f"{new_key}_{i}", item))
            else:
                items.append((new_key, v))
        return dict(items)
    
    def get_storage_stats(self) -> Dict[str, Any]:
        """Get statistics about data storage."""
        stats = {
            'memory_buffer_size': len(self.memory_buffer),
            'memory_buffer_max': self.memory_buffer.maxlen,
            'storage_backends': []
        }
        
        if self.csv_handler:
            stats['storage_backends'].append('csv')
        if self.json_handler:
            stats['storage_backends'].append('json')
        if self.db_handler:
            stats['storage_backends'].append('database')
            
        return stats
    
    def close(self):
        """Close all storage backends and clean up resources."""
        try:
            if self.csv_handler:
                self.csv_handler.close()
            
            if self.json_handler:
                self.json_handler.close()
            
            if self.db_handler:
                self.db_handler.close()
            
            # Clear memory buffer
            with self.buffer_lock:
                self.memory_buffer.clear()
            
            self.logger.info("DataHandler closed successfully")
            
        except Exception as e:
            self.logger.error(f"Error closing DataHandler: {e}")


class CSVHandler:
    """Handles CSV file storage and rotation."""
    
    def __init__(self, config: Dict[str, Any], logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.file_path = Path(config.get('path', 'data/metrics.csv'))
        self.rotate_enabled = config.get('rotate', True)
        self.max_size_bytes = self._parse_size(config.get('max_size', '100MB'))
        self.backup_count = config.get('backup_count', 5)
        
        # Ensure directory exists
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Track if CSV headers have been written
        self._headers_written = self.file_path.exists()
    
    def _parse_size(self, size_str: str) -> int:
        """Parse size string like '100MB' to bytes."""
        size_str = size_str.upper()
        if size_str.endswith('GB'):
            return int(size_str[:-2]) * 1024**3
        elif size_str.endswith('MB'):
            return int(size_str[:-2]) * 1024**2
        elif size_str.endswith('KB'):
            return int(size_str[:-2]) * 1024
        else:
            return int(size_str)
    
    def store_metrics(self, metrics: Dict[str, Any]) -> bool:
        """Store metrics to CSV file."""
        try:
            # Check if rotation is needed
            if self.rotate_enabled and self.file_path.exists():
                if self.file_path.stat().st_size > self.max_size_bytes:
                    self.rotate_files()
                    self._headers_written = False
            
            # Flatten metrics for CSV
            flattened = self._flatten_metrics(metrics)
            
            # Write to CSV
            mode = 'a' if self.file_path.exists() else 'w'
            with open(self.file_path, mode, newline='', encoding='utf-8') as csvfile:
                writer = csv.DictWriter(csvfile, fieldnames=flattened.keys())
                
                # Write headers if new file
                if not self._headers_written:
                    writer.writeheader()
                    self._headers_written = True
                
                writer.writerow(flattened)
            
            return True
            
        except Exception as e:
            self.logger.error(f"Error storing metrics to CSV: {e}")
            return False
    
    def _flatten_metrics(self, metrics: Dict[str, Any]) -> Dict[str, str]:
        """Flatten metrics dictionary for CSV storage."""
        flattened = {}
        
        def flatten_recursive(obj, prefix=''):
            if isinstance(obj, dict):
                for key, value in obj.items():
                    new_key = f"{prefix}_{key}" if prefix else key
                    flatten_recursive(value, new_key)
            elif isinstance(obj, list):
                # Convert lists to comma-separated strings
                if all(isinstance(item, (str, int, float)) for item in obj):
                    flattened[prefix] = ','.join(map(str, obj))
                else:
                    for i, item in enumerate(obj):
                        flatten_recursive(item, f"{prefix}_{i}")
            else:
                flattened[prefix] = str(obj) if obj is not None else ''
        
        flatten_recursive(metrics)
        return flattened
    
    def rotate_files(self):
        """Rotate CSV files when they exceed max size."""
        try:
            if not self.file_path.exists():
                return
            
            # Create rotated filename with timestamp
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            rotated_name = f"{self.file_path.stem}_{timestamp}.csv"
            
            if self.config.get('compress_rotated', True):
                rotated_name += '.gz'
                rotated_path = self.file_path.parent / rotated_name
                self.file_path.rename(rotated_path)
            
            # Remove the original file after rotation
            if self.file_path.exists():
                self.file_path.unlink()
            
            # Clean up old backup files
            self._cleanup_old_backups()
            
            self.logger.info(f"CSV file rotated: {rotated_path}")
            
        except Exception as e:
            self.logger.error(f"Error rotating CSV files: {e}")
    
    def _cleanup_old_backups(self):
        """Remove old backup files beyond backup_count."""
        try:
            pattern = f"{self.file_path.stem}_*.csv*"
            backup_files = sorted(self.file_path.parent.glob(pattern))
            
            while len(backup_files) > self.backup_count:
                oldest_file = backup_files.pop(0)
                oldest_file.unlink()
                self.logger.debug(f"Removed old backup: {oldest_file}")
                
        except Exception as e:
            self.logger.error(f"Error cleaning up old backups: {e}")
    
    def close(self):
        """Close CSV handler."""
        # Nothing specific to close for CSV files
        pass


class JSONHandler:
    """Handles JSON file storage and rotation."""
    
    def __init__(self, config: Dict[str, Any], logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.file_path = Path(config.get('path', 'data/metrics.json'))
        self.rotate_enabled = config.get('rotate', True)
        self.max_size_bytes = self._parse_size(config.get('max_size', '100MB'))
        self.backup_count = config.get('backup_count', 5)
        
        # Ensure directory exists
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        
        # JSON storage mode: 'lines' for JSONL or 'array' for JSON array
        self.storage_mode = config.get('json_mode', 'lines')
    
    def _parse_size(self, size_str: str) -> int:
        """Parse size string like '100MB' to bytes."""
        size_str = size_str.upper()
        if size_str.endswith('GB'):
            return int(size_str[:-2]) * 1024**3
        elif size_str.endswith('MB'):
            return int(size_str[:-2]) * 1024**2
        elif size_str.endswith('KB'):
            return int(size_str[:-2]) * 1024
        else:
            return int(size_str)
    
    def store_metrics(self, metrics: Dict[str, Any]) -> bool:
        """Store metrics to JSON file."""
        try:
            # Check if rotation is needed
            if self.rotate_enabled and self.file_path.exists():
                if self.file_path.stat().st_size > self.max_size_bytes:
                    self.rotate_files()
            
            # Store based on mode
            if self.storage_mode == 'lines':
                return self._store_jsonlines(metrics)
            else:
                return self._store_json_array(metrics)
                
        except Exception as e:
            self.logger.error(f"Error storing metrics to JSON: {e}")
            return False
    
    def _store_jsonlines(self, metrics: Dict[str, Any]) -> bool:
        """Store metrics as JSON Lines format (one JSON object per line)."""
        try:
            with open(self.file_path, 'a', encoding='utf-8') as jsonfile:
                json.dump(metrics, jsonfile, default=str)
                jsonfile.write('\n')
            return True
        except Exception as e:
            self.logger.error(f"Error storing JSONL: {e}")
            return False
    
    def _store_json_array(self, metrics: Dict[str, Any]) -> bool:
        """Store metrics as JSON array (less efficient but valid JSON)."""
        try:
            # Read existing data
            existing_data = []
            if self.file_path.exists() and self.file_path.stat().st_size > 0:
                try:
                    with open(self.file_path, 'r', encoding='utf-8') as jsonfile:
                        existing_data = json.load(jsonfile)
                except json.JSONDecodeError:
                    # If file is corrupted, start fresh
                    existing_data = []
            
            # Append new metrics
            existing_data.append(metrics)
            
            # Write back to file
            with open(self.file_path, 'w', encoding='utf-8') as jsonfile:
                json.dump(existing_data, jsonfile, indent=2, default=str)
            
            return True
            
        except Exception as e:
            self.logger.error(f"Error storing JSON array: {e}")
            return False
    
    def rotate_files(self):
        """Rotate JSON files when they exceed max size."""
        try:
            if not self.file_path.exists():
                return
            
            # Create rotated filename with timestamp
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            rotated_name = f"{self.file_path.stem}_{timestamp}.json"
            
            if self.config.get('compress_rotated', True):
                rotated_name += '.gz'
                rotated_path = self.file_path.parent / rotated_name
                
                # Compress and move file
                with open(self.file_path, 'rb') as f_in:
                    with gzip.open(rotated_path, 'wb') as f_out:
                        f_out.writelines(f_in)
                
                # Remove original file
                self.file_path.unlink()
            else:
                rotated_path = self.file_path.parent / rotated_name
                self.file_path.rename(rotated_path)
            
            # Clean up old backup files
            self._cleanup_old_backups()
            
            self.logger.info(f"JSON file rotated: {rotated_path}")
            
        except Exception as e:
            self.logger.error(f"Error rotating JSON files: {e}")
    
    def _cleanup_old_backups(self):
        """Remove old backup files beyond backup_count."""
        try:
            pattern = f"{self.file_path.stem}_*.json*"
            backup_files = sorted(self.file_path.parent.glob(pattern))
            
            while len(backup_files) > self.backup_count:
                oldest_file = backup_files.pop(0)
                oldest_file.unlink()
                self.logger.debug(f"Removed old backup: {oldest_file}")
                
        except Exception as e:
            self.logger.error(f"Error cleaning up old backups: {e}")
    
    def close(self):
        """Close JSON handler."""
        # Nothing specific to close for JSON files
        pass


class DatabaseHandler:
    """Handles SQLite database storage for metrics."""
    
    def __init__(self, config: Dict[str, Any], logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.db_path = Path(config.get('path', 'data/metrics.db'))
        self.db_type = config.get('type', 'sqlite').lower()
        
        # Ensure directory exists
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Database connection
        self.connection = None
        self.connection_lock = threading.Lock()
        
        # Initialize database
        self._initialize_database()
    
    def _initialize_database(self):
        """Initialize database and create tables."""
        try:
            self.connection = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self.connection.execute('PRAGMA journal_mode=WAL')  # Better concurrency
            
            # Create metrics table
            self.connection.execute('''
                CREATE TABLE IF NOT EXISTS metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    hostname TEXT,
                    platform TEXT,
                    cpu_usage_percent REAL,
                    memory_usage_percent REAL,
                    memory_used_gb REAL,
                    memory_available_gb REAL,
                    disk_usage_percent REAL,
                    network_bytes_sent INTEGER,
                    network_bytes_recv INTEGER,
                    process_count INTEGER,
                    uptime_seconds INTEGER,
                    data_json TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # Create indexes for better query performance
            self.connection.execute('CREATE INDEX IF NOT EXISTS idx_timestamp ON metrics(timestamp)')
            self.connection.execute('CREATE INDEX IF NOT EXISTS idx_hostname ON metrics(hostname)')
            self.connection.execute('CREATE INDEX IF NOT EXISTS idx_created_at ON metrics(created_at)')
            
            self.connection.commit()
            self.logger.info("Database initialized successfully")
            
        except Exception as e:
            self.logger.error(f"Error initializing database: {e}")
            raise
    
    def store_metrics(self, metrics: Dict[str, Any]) -> bool:
        """Store metrics in database."""
        try:
            with self.connection_lock:
                # Extract key metrics for structured columns
                cpu_usage = None
                memory_usage = None
                memory_used = None
                memory_available = None
                disk_usage = None
                network_sent = None
                network_recv = None
                process_count = None
                uptime_seconds = None
                
                # Extract CPU usage
                if 'cpu' in metrics and isinstance(metrics['cpu'], dict):
                    cpu_usage = metrics['cpu'].get('usage_percent')
                
                # Extract memory metrics
                if 'memory' in metrics and isinstance(metrics['memory'], dict):
                    physical = metrics['memory'].get('physical', {})
                    if isinstance(physical, dict):
                        memory_usage = physical.get('usage_percent')
                        memory_used = physical.get('used_gb')
                        memory_available = physical.get('available_gb')
                
                # Extract disk usage (average across all disks)
                if 'disk' in metrics and isinstance(metrics['disk'], dict):
                    usage_data = metrics['disk'].get('usage', {})
                    if isinstance(usage_data, dict):
                        usage_percentages = [
                            disk.get('usage_percent', 0) 
                            for disk in usage_data.values() 
                            if isinstance(disk, dict)
                        ]
                        if usage_percentages:
                            disk_usage = sum(usage_percentages) / len(usage_percentages)
                
                # Extract network metrics
                if 'network' in metrics and isinstance(metrics['network'], dict):
                    interfaces = metrics['network'].get('interfaces', {})
                    if isinstance(interfaces, dict):
                        total_sent = sum(
                            iface.get('bytes_sent', 0) 
                            for iface in interfaces.values() 
                            if isinstance(iface, dict)
                        )
                        total_recv = sum(
                            iface.get('bytes_recv', 0) 
                            for iface in interfaces.values() 
                            if isinstance(iface, dict)
                        )
                        network_sent = total_sent
                        network_recv = total_recv
                
                # Extract process count
                if 'processes' in metrics and isinstance(metrics['processes'], dict):
                    process_count = metrics['processes'].get('total_count')
                
                # Extract uptime
                if 'system' in metrics and isinstance(metrics['system'], dict):
                    uptime_data = metrics['system'].get('uptime', {})
                    if isinstance(uptime_data, dict):
                        uptime_seconds = uptime_data.get('seconds')
                
                # Insert into database
                self.connection.execute('''
                    INSERT INTO metrics (
                        timestamp, hostname, platform,
                        cpu_usage_percent, memory_usage_percent, memory_used_gb, memory_available_gb,
                        disk_usage_percent, network_bytes_sent, network_bytes_recv,
                        process_count, uptime_seconds, data_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    metrics.get('timestamp'),
                    metrics.get('hostname'),
                    metrics.get('platform'),
                    cpu_usage,
                    memory_usage,
                    memory_used,
                    memory_available,
                    disk_usage,
                    network_sent,
                    network_recv,
                    process_count,
                    uptime_seconds,
                    json.dumps(metrics, default=str)  # Store full data as JSON
                ))
                
                self.connection.commit()
                return True
                
        except Exception as e:
            self.logger.error(f"Error storing metrics in database: {e}")
            return False
    
    def get_metrics_by_timerange(self, start_time: datetime, end_time: datetime) -> List[Dict[str, Any]]:
        """Get metrics within a time range from database."""
        try:
            with self.connection_lock:
                cursor = self.connection.execute('''
                    SELECT data_json FROM metrics 
                    WHERE timestamp BETWEEN ? AND ?
                    ORDER BY timestamp
                ''', (start_time.isoformat(), end_time.isoformat()))
                
                results = []
                for row in cursor.fetchall():
                    try:
                        data = json.loads(row[0])
                        results.append(data)
                    except json.JSONDecodeError:
                        continue
                
                return results
                
        except Exception as e:
            self.logger.error(f"Error querying metrics by time range: {e}")
            return []
    
    def get_aggregated_metrics(self, metric_type: str, aggregation: str, hours: int) -> Dict[str, Any]:
        """Get aggregated metrics from database."""
        try:
            with self.connection_lock:
                # Map metric types to database columns
                column_map = {
                    'cpu': 'cpu_usage_percent',
                    'memory': 'memory_usage_percent',
                    'disk': 'disk_usage_percent'
                }
                
                column = column_map.get(metric_type)
                if not column:
                    return {}
                
                # Calculate time range
                end_time = datetime.now()
                start_time = end_time - timedelta(hours=hours)
                
                # Build aggregation query
                agg_function = {
                    'avg': 'AVG',
                    'max': 'MAX',
                    'min': 'MIN',
                    'sum': 'SUM'
                }.get(aggregation, 'AVG')
                
                cursor = self.connection.execute(f'''
                    SELECT 
                        {agg_function}({column}) as result,
                        COUNT(*) as count,
                        MIN(timestamp) as start_time,
                        MAX(timestamp) as end_time
                    FROM metrics 
                    WHERE timestamp BETWEEN ? AND ? AND {column} IS NOT NULL
                ''', (start_time.isoformat(), end_time.isoformat()))
                
                row = cursor.fetchone()
                if row and row[0] is not None:
                    return {
                        'metric_type': metric_type,
                        'aggregation': aggregation,
                        'value': round(row[0], 2),
                        'count': row[1],
                        'start_time': row[2],
                        'end_time': row[3],
                        'hours': hours
                    }
                
                return {}
                
        except Exception as e:
            self.logger.error(f"Error getting aggregated metrics: {e}")
            return {}
    
    def cleanup_old_data(self, cutoff_date: datetime):
        """Remove old data from database."""
        try:
            with self.connection_lock:
                cursor = self.connection.execute(
                    'DELETE FROM metrics WHERE timestamp < ?',
                    (cutoff_date.isoformat(),)
                )
                deleted_count = cursor.rowcount
                self.connection.commit()
                
                # Vacuum database to reclaim space
                self.connection.execute('VACUUM')
                
                self.logger.info(f"Deleted {deleted_count} old records from database")
                
        except Exception as e:
            self.logger.error(f"Error cleaning up old database data: {e}")
    
    def get_database_stats(self) -> Dict[str, Any]:
        """Get database statistics."""
        try:
            with self.connection_lock:
                # Get record count
                cursor = self.connection.execute('SELECT COUNT(*) FROM metrics')
                record_count = cursor.fetchone()[0]
                
                # Get database file size
                db_size = self.db_path.stat().st_size if self.db_path.exists() else 0
                
                # Get date range
                cursor = self.connection.execute('SELECT MIN(timestamp), MAX(timestamp) FROM metrics')
                date_range = cursor.fetchone()
                
                return {
                    'record_count': record_count,
                    'database_size_mb': round(db_size / (1024**2), 2),
                    'oldest_record': date_range[0],
                    'newest_record': date_range[1]
                }
                
        except Exception as e:
            self.logger.error(f"Error getting database stats: {e}")
            return {}
    
    def close(self):
        """Close database connection."""
        try:
            if self.connection:
                with self.connection_lock:
                    self.connection.close()
                    self.connection = None
                self.logger.info("Database connection closed")
        except Exception as e:
            self.logger.error(f"Error closing database: {e}")
