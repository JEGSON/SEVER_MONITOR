"""
Metrics Collector - Core system metrics collection engine
Handles collection of CPU, Memory, Disk, Network, and Process metrics using psutil.
"""

import psutil
import time
import threading
from datetime import datetime
from typing import Dict, Any, List, Optional, Union
import logging
import platform
import os


class MetricsCollector:
    """
    Core metrics collection engine that gathers system performance data.
    
    This class provides methods to collect various system metrics including
    CPU, memory, disk, network, and process information using psutil.
    """
    
    def __init__(self, config: Dict[str, Any], intervals: Dict[str, int], logger: logging.Logger):
        """
        Initialize the metrics collector.
        
        Args:
            config: Metrics configuration dictionary
            intervals: Collection intervals for different metric types
            logger: Logger instance for error reporting
        """
        self.config = config
        self.intervals = intervals
        self.logger = logger
        
        # Cache for expensive operations
        self._disk_partitions = None
        self._network_interfaces = None
        self._last_network_stats = {}
        self._last_disk_stats = {}
        
        # Thread-local storage for per-thread data
        self._thread_local = threading.local()
        
        # Performance settings
        self.precision = 2  # Decimal places for floating point values
        self.timeout = 30   # Timeout for system calls
        
        # Initialize system information
        self._initialize_system_info()
        
        self.logger.info("MetricsCollector initialized successfully")
    
    def _initialize_system_info(self):
        """Initialize system information and cache static data."""
        try:
            # Cache disk partitions (relatively static)
            self._disk_partitions = psutil.disk_partitions()
            
            # Cache network interfaces
            self._network_interfaces = list(psutil.net_io_counters(pernic=True).keys())
            
            # Initialize baseline network and disk stats
            self._last_network_stats = psutil.net_io_counters(pernic=True)
            self._last_disk_stats = psutil.disk_io_counters(perdisk=True) or {}
            
            self.logger.debug(f"Found {len(self._disk_partitions)} disk partitions")
            self.logger.debug(f"Found {len(self._network_interfaces)} network interfaces")
            
        except Exception as e:
            self.logger.error(f"Error initializing system info: {e}")
    
    def collect_all_metrics(self) -> Dict[str, Any]:
        """
        Collect all enabled metrics and return as a dictionary.
        
        Returns:
            Dictionary containing all collected metrics with timestamp
        """
        metrics = {
            'timestamp': datetime.now().isoformat(),
            'hostname': platform.node(),
            'platform': platform.system()
        }
        
        try:
            # Collect each category of metrics if enabled
            if self.config.get('cpu', {}).get('enabled', True):
                metrics['cpu'] = self.collect_cpu_metrics()
            
            if self.config.get('memory', {}).get('enabled', True):
                metrics['memory'] = self.collect_memory_metrics()
            
            if self.config.get('disk', {}).get('enabled', True):
                metrics['disk'] = self.collect_disk_metrics()
            
            if self.config.get('network', {}).get('enabled', True):
                metrics['network'] = self.collect_network_metrics()
            
            if self.config.get('processes', {}).get('enabled', True):
                metrics['processes'] = self.collect_process_metrics()
            
            if self.config.get('system', {}).get('enabled', True):
                metrics['system'] = self.collect_system_metrics()
            
            return metrics
            
        except Exception as e:
            self.logger.error(f"Error collecting metrics: {e}")
            return {'timestamp': datetime.now().isoformat(), 'error': str(e)}
    
    def collect_cpu_metrics(self) -> Dict[str, Any]:
        """Collect CPU-related metrics."""
        try:
            cpu_config = self.config.get('cpu', {})
            metrics = {}
            
            # Overall CPU usage
            metrics['usage_percent'] = round(psutil.cpu_percent(interval=1), self.precision)
            
            # Per-core CPU usage if enabled
            if cpu_config.get('per_core', True):
                metrics['per_core_usage'] = [
                    round(usage, self.precision) 
                    for usage in psutil.cpu_percent(interval=0.1, percpu=True)
                ]
                metrics['core_count'] = psutil.cpu_count(logical=False)
                metrics['logical_cores'] = psutil.cpu_count(logical=True)
            
            # Load averages (Unix-like systems)
            if cpu_config.get('load_average', True) and hasattr(os, 'getloadavg'):
                load_avg = os.getloadavg()
                metrics['load_average'] = {
                    '1min': round(load_avg[0], self.precision),
                    '5min': round(load_avg[1], self.precision),
                    '15min': round(load_avg[2], self.precision)
                }
            
            # CPU frequency if available and enabled
            if cpu_config.get('frequency', True):
                try:
                    freq = psutil.cpu_freq()
                    if freq:
                        metrics['frequency'] = {
                            'current': round(freq.current, self.precision),
                            'min': round(freq.min, self.precision),
                            'max': round(freq.max, self.precision)
                        }
                except (AttributeError, OSError):
                    pass  # Not available on all systems
            
            # Context switches and interrupts if enabled
            if cpu_config.get('context_switches', True) or cpu_config.get('interrupts', True):
                try:
                    cpu_stats = psutil.cpu_stats()
                    if cpu_config.get('context_switches', True):
                        metrics['context_switches'] = cpu_stats.ctx_switches
                    if cpu_config.get('interrupts', True):
                        metrics['interrupts'] = cpu_stats.interrupts
                except (AttributeError, OSError):
                    pass
            
            return metrics
            
        except Exception as e:
            self.logger.error(f"Error collecting CPU metrics: {e}")
            return {'error': str(e)}
    
    def collect_memory_metrics(self) -> Dict[str, Any]:
        """Collect memory-related metrics."""
        try:
            memory_config = self.config.get('memory', {})
            metrics = {}
            
            # Physical memory
            if memory_config.get('physical', True):
                virtual_mem = psutil.virtual_memory()
                metrics['physical'] = {
                    'total_gb': round(virtual_mem.total / (1024**3), self.precision),
                    'used_gb': round(virtual_mem.used / (1024**3), self.precision),
                    'available_gb': round(virtual_mem.available / (1024**3), self.precision),
                    'usage_percent': round(virtual_mem.percent, self.precision),
                    'free_gb': round(virtual_mem.free / (1024**3), self.precision)
                }
            
            # Swap memory
            if memory_config.get('swap', True):
                swap_mem = psutil.swap_memory()
                metrics['swap'] = {
                    'total_gb': round(swap_mem.total / (1024**3), self.precision),
                    'used_gb': round(swap_mem.used / (1024**3), self.precision),
                    'free_gb': round(swap_mem.free / (1024**3), self.precision),
                    'usage_percent': round(swap_mem.percent, self.precision)
                }
            
            # Per-process memory if enabled
            if memory_config.get('per_process', True):
                top_count = memory_config.get('top_consumers', 10)
                metrics['top_processes'] = self._get_top_memory_processes(top_count)
            
            return metrics
            
        except Exception as e:
            self.logger.error(f"Error collecting memory metrics: {e}")
            return {'error': str(e)}
    
    def collect_disk_metrics(self) -> Dict[str, Any]:
        """Collect disk-related metrics."""
        try:
            disk_config = self.config.get('disk', {})
            metrics = {}
            
            # Disk usage
            if disk_config.get('usage', True):
                partitions = disk_config.get('partitions', 'all')
                disk_usage = {}
                
                for partition in self._disk_partitions:
                    if partitions != 'all' and partition.device not in partitions:
                        continue
                    
                    try:
                        usage = psutil.disk_usage(partition.mountpoint)
                        disk_usage[partition.device] = {
                            'mountpoint': partition.mountpoint,
                            'fstype': partition.fstype,
                            'total_gb': round(usage.total / (1024**3), self.precision),
                            'used_gb': round(usage.used / (1024**3), self.precision),
                            'free_gb': round(usage.free / (1024**3), self.precision),
                            'usage_percent': round((usage.used / usage.total) * 100, self.precision)
                        }
                    except (PermissionError, OSError) as e:
                        self.logger.debug(f"Cannot access {partition.device}: {e}")
                
                metrics['usage'] = disk_usage
            
            # Disk I/O statistics
            if disk_config.get('io_stats', True):
                metrics['io_stats'] = self._get_disk_io_stats()
            
            return metrics
            
        except Exception as e:
            self.logger.error(f"Error collecting disk metrics: {e}")
            return {'error': str(e)}
    
    def collect_network_metrics(self) -> Dict[str, Any]:
        """Collect network-related metrics."""
        try:
            network_config = self.config.get('network', {})
            metrics = {}
            
            # Network interface statistics
            interfaces = network_config.get('interfaces', 'all')
            current_stats = psutil.net_io_counters(pernic=True)
            
            interface_stats = {}
            for interface, stats in current_stats.items():
                if interfaces != 'all' and interface not in interfaces:
                    continue
                
                # Calculate rates if we have previous data
                prev_stats = self._last_network_stats.get(interface)
                if prev_stats:
                    time_delta = time.time() - getattr(self, '_last_net_time', time.time())
                    if time_delta > 0:
                        bytes_sent_rate = (stats.bytes_sent - prev_stats.bytes_sent) / time_delta
                        bytes_recv_rate = (stats.bytes_recv - prev_stats.bytes_recv) / time_delta
                    else:
                        bytes_sent_rate = bytes_recv_rate = 0
                else:
                    bytes_sent_rate = bytes_recv_rate = 0
                
                interface_stats[interface] = {
                    'bytes_sent': stats.bytes_sent,
                    'bytes_recv': stats.bytes_recv,
                    'packets_sent': stats.packets_sent,
                    'packets_recv': stats.packets_recv,
                    'errors_in': stats.errin,
                    'errors_out': stats.errout,
                    'drops_in': stats.dropin,
                    'drops_out': stats.dropout,
                    'bytes_sent_rate': round(bytes_sent_rate, self.precision),
                    'bytes_recv_rate': round(bytes_recv_rate, self.precision)
                }
            
            metrics['interfaces'] = interface_stats
            
            # Store current stats for next calculation
            self._last_network_stats = current_stats
            self._last_net_time = time.time()
            
            # Network connections if enabled
            if network_config.get('connections', True):
                metrics['connections'] = self._get_network_connections()
            
            return metrics
            
        except Exception as e:
            self.logger.error(f"Error collecting network metrics: {e}")
            return {'error': str(e)}
    
    def collect_process_metrics(self) -> Dict[str, Any]:
        """Collect process-related metrics."""
        try:
            process_config = self.config.get('processes', {})
            metrics = {}
            
            # Get all processes
            processes = []
            for proc in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent', 'status']):
                try:
                    processes.append(proc.info)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            
            # Total process count and status breakdown
            metrics['total_count'] = len(processes)
            status_counts = {}
            for proc in processes:
                status = proc.get('status', 'unknown')
                status_counts[status] = status_counts.get(status, 0) + 1
            metrics['status_counts'] = status_counts
            
            # Top CPU consumers
            if process_config.get('top_cpu', 10):
                top_count = process_config.get('top_cpu', 10)
                sorted_by_cpu = sorted(processes, 
                                     key=lambda x: x.get('cpu_percent', 0) or 0, 
                                     reverse=True)
                metrics['top_cpu'] = sorted_by_cpu[:top_count]
            
            # Top memory consumers
            if process_config.get('top_memory', 10):
                top_count = process_config.get('top_memory', 10)
                sorted_by_memory = sorted(processes, 
                                        key=lambda x: x.get('memory_percent', 0) or 0, 
                                        reverse=True)
                metrics['top_memory'] = sorted_by_memory[:top_count]
            
            # Zombie process detection
            if process_config.get('zombie_detection', True):
                zombie_count = status_counts.get('zombie', 0)
                metrics['zombie_processes'] = zombie_count
            
            return metrics
            
        except Exception as e:
            self.logger.error(f"Error collecting process metrics: {e}")
            return {'error': str(e)}
    
    def collect_system_metrics(self) -> Dict[str, Any]:
        """Collect system-related metrics."""
        try:
            system_config = self.config.get('system', {})
            metrics = {}
            
            # System uptime
            if system_config.get('uptime', True):
                boot_time = psutil.boot_time()
                uptime_seconds = time.time() - boot_time
                metrics['uptime'] = {
                    'seconds': int(uptime_seconds),
                    'human_readable': self._format_uptime(uptime_seconds),
                    'boot_time': datetime.fromtimestamp(boot_time).isoformat()
                }
            
            # Logged in users
            if system_config.get('users', True):
                users = psutil.users()
                metrics['users'] = {
                    'count': len(users),
                    'list': [{'name': u.name, 'terminal': u.terminal, 'host': u.host} for u in users]
                }
            
            # Temperature sensors (if available)
            if system_config.get('temperature', False):
                metrics['temperature'] = self._get_temperature_sensors()
            
            # Battery information (if available)
            if system_config.get('battery', False):
                metrics['battery'] = self._get_battery_info()
            
            return metrics
            
        except Exception as e:
            self.logger.error(f"Error collecting system metrics: {e}")
            return {'error': str(e)}
    
    def _get_top_memory_processes(self, count: int) -> List[Dict[str, Any]]:
        """Get top memory-consuming processes."""
        try:
            processes = []
            for proc in psutil.process_iter(['pid', 'name', 'memory_percent', 'memory_info']):
                try:
                    info = proc.info
                    if info['memory_info']:
                        info['memory_mb'] = round(info['memory_info'].rss / (1024**2), self.precision)
                    processes.append(info)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            
            # Sort by memory percentage
            sorted_processes = sorted(processes, 
                                    key=lambda x: x.get('memory_percent', 0) or 0, 
                                    reverse=True)
            
            return sorted_processes[:count]
            
        except Exception as e:
            self.logger.error(f"Error getting top memory processes: {e}")
            return []
    
    def _get_disk_io_stats(self) -> Dict[str, Any]:
        """Get disk I/O statistics with rates."""
        try:
            current_stats = psutil.disk_io_counters(perdisk=True) or {}
            io_stats = {}
            
            for disk, stats in current_stats.items():
                prev_stats = self._last_disk_stats.get(disk)
                
                if prev_stats:
                    time_delta = time.time() - getattr(self, '_last_disk_time', time.time())
                    if time_delta > 0:
                        read_rate = (stats.read_bytes - prev_stats.read_bytes) / time_delta
                        write_rate = (stats.write_bytes - prev_stats.write_bytes) / time_delta
                        read_ops_rate = (stats.read_count - prev_stats.read_count) / time_delta
                        write_ops_rate = (stats.write_count - prev_stats.write_count) / time_delta
                    else:
                        read_rate = write_rate = read_ops_rate = write_ops_rate = 0
                else:
                    read_rate = write_rate = read_ops_rate = write_ops_rate = 0
                
                io_stats[disk] = {
                    'read_bytes': stats.read_bytes,
                    'write_bytes': stats.write_bytes,
                    'read_count': stats.read_count,
                    'write_count': stats.write_count,
                    'read_time': stats.read_time,
                    'write_time': stats.write_time,
                    'read_rate_mbps': round(read_rate / (1024**2), self.precision),
                    'write_rate_mbps': round(write_rate / (1024**2), self.precision),
                    'read_ops_per_sec': round(read_ops_rate, self.precision),
                    'write_ops_per_sec': round(write_ops_rate, self.precision)
                }
            
            # Store current stats for next calculation
            self._last_disk_stats = current_stats
            self._last_disk_time = time.time()
            
            return io_stats
            
        except Exception as e:
            self.logger.error(f"Error getting disk I/O stats: {e}")
            return {}
    
    def _get_network_connections(self) -> Dict[str, Any]:
        """Get network connection statistics.

        On many systems (e.g., macOS, some Linux configs) listing all system
        connections requires elevated privileges. If permissions are
        insufficient, we degrade gracefully and log a warning instead of an
        error so the monitor continues running smoothly.
        """
        try:
            # Limit to internet sockets; avoids scanning UNIX sockets
            connections = psutil.net_connections(kind='inet')
            
            # Count connections by status
            status_counts = {}
            family_counts = {}
            type_counts = {}
            
            for conn in connections:
                # Count by status
                status = conn.status if hasattr(conn, 'status') else 'unknown'
                status_counts[status] = status_counts.get(status, 0) + 1
                
                # Count by family (IPv4/IPv6)
                family = 'IPv4' if conn.family == 2 else 'IPv6' if conn.family == 23 else 'other'
                family_counts[family] = family_counts.get(family, 0) + 1
                
                # Count by type (TCP/UDP)
                conn_type = 'TCP' if conn.type == 1 else 'UDP' if conn.type == 2 else 'other'
                type_counts[conn_type] = type_counts.get(conn_type, 0) + 1
            
            return {
                'total': len(connections),
                'by_status': status_counts,
                'by_family': family_counts,
                'by_type': type_counts
            }
            
        except psutil.AccessDenied as e:
            # Common on macOS without sudo; treat as non-fatal
            self.logger.warning(
                "Insufficient permissions to list network connections; set network.connections=false or run with elevated privileges: %s",
                e,
            )
            return {'warning': 'insufficient_permissions'}
        except Exception as e:
            self.logger.error(f"Error getting network connections: {e}")
            return {}
    
    def _get_temperature_sensors(self) -> Dict[str, Any]:
        """Get temperature sensor readings if available."""
        try:
            if hasattr(psutil, "sensors_temperatures"):
                temps = psutil.sensors_temperatures()
                if temps:
                    temperature_data = {}
                    for sensor_name, sensor_list in temps.items():
                        sensor_temps = []
                        for sensor in sensor_list:
                            temp_info = {
                                'label': sensor.label or 'unknown',
                                'current': round(sensor.current, 1),
                            }
                            if sensor.high:
                                temp_info['high'] = round(sensor.high, 1)
                            if sensor.critical:
                                temp_info['critical'] = round(sensor.critical, 1)
                            sensor_temps.append(temp_info)
                        temperature_data[sensor_name] = sensor_temps
                    return temperature_data
            
            return {'message': 'Temperature sensors not available'}
            
        except Exception as e:
            self.logger.error(f"Error getting temperature sensors: {e}")
            return {'error': str(e)}
    
    def _get_battery_info(self) -> Dict[str, Any]:
        """Get battery information if available."""
        try:
            if hasattr(psutil, "sensors_battery"):
                battery = psutil.sensors_battery()
                if battery:
                    battery_info = {
                        'percent': round(battery.percent, 1),
                        'plugged_in': battery.power_plugged,
                    }
                    
                    if battery.secsleft != psutil.POWER_TIME_UNLIMITED:
                        if battery.secsleft != psutil.POWER_TIME_UNKNOWN:
                            battery_info['time_left'] = self._format_battery_time(battery.secsleft)
                        else:
                            battery_info['time_left'] = 'unknown'
                    else:
                        battery_info['time_left'] = 'unlimited'
                    
                    return battery_info
            
            return {'message': 'Battery information not available'}
            
        except Exception as e:
            self.logger.error(f"Error getting battery info: {e}")
            return {'error': str(e)}
    
    def _format_uptime(self, seconds: float) -> str:
        """Format uptime seconds into human-readable format."""
        days = int(seconds // 86400)
        hours = int((seconds % 86400) // 3600)
        minutes = int((seconds % 3600) // 60)
        
        if days > 0:
            return f"{days}d {hours}h {minutes}m"
        elif hours > 0:
            return f"{hours}h {minutes}m"
        else:
            return f"{minutes}m"
    
    def _format_battery_time(self, seconds: int) -> str:
        """Format battery time in seconds to human-readable format."""
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        return f"{hours}h {minutes}m"
    
    def get_metric_categories(self) -> List[str]:
        """Get list of available metric categories."""
        return ['cpu', 'memory', 'disk', 'network', 'processes', 'system']
    
    def is_metric_enabled(self, category: str) -> bool:
        """Check if a specific metric category is enabled."""
        return self.config.get(category, {}).get('enabled', True)
    
    def collect_specific_metric(self, category: str) -> Optional[Dict[str, Any]]:
        """
        Collect metrics for a specific category only.
        
        Args:
            category: Metric category ('cpu', 'memory', 'disk', 'network', 'processes', 'system')
            
        Returns:
            Dictionary containing metrics for the specified category
        """
        if not self.is_metric_enabled(category):
            return None
        
        try:
            if category == 'cpu':
                return self.collect_cpu_metrics()
            elif category == 'memory':
                return self.collect_memory_metrics()
            elif category == 'disk':
                return self.collect_disk_metrics()
            elif category == 'network':
                return self.collect_network_metrics()
            elif category == 'processes':
                return self.collect_process_metrics()
            elif category == 'system':
                return self.collect_system_metrics()
            else:
                self.logger.warning(f"Unknown metric category: {category}")
                return None
                
        except Exception as e:
            self.logger.error(f"Error collecting {category} metrics: {e}")
            return {'error': str(e)}
    
    def get_system_info(self) -> Dict[str, Any]:
        """Get static system information."""
        try:
            return {
                'hostname': platform.node(),
                'platform': platform.system(),
                'platform_version': platform.version(),
                'architecture': platform.architecture(),
                'processor': platform.processor(),
                'python_version': platform.python_version(),
                'cpu_count_physical': psutil.cpu_count(logical=False),
                'cpu_count_logical': psutil.cpu_count(logical=True),
                'total_memory_gb': round(psutil.virtual_memory().total / (1024**3), 2),
                'disk_partitions': len(self._disk_partitions),
                'network_interfaces': len(self._network_interfaces)
            }
        except Exception as e:
            self.logger.error(f"Error getting system info: {e}")
            return {'error': str(e)}
    
    def validate_system_access(self) -> Dict[str, bool]:
        """
        Validate access to different system metrics.
        
        Returns:
            Dictionary indicating which metrics are accessible
        """
        access_status = {}
        
        # Test CPU access
        try:
            psutil.cpu_percent()
            access_status['cpu'] = True
        except Exception:
            access_status['cpu'] = False
        
        # Test memory access
        try:
            psutil.virtual_memory()
            access_status['memory'] = True
        except Exception:
            access_status['memory'] = False
        
        # Test disk access
        try:
            psutil.disk_usage('/')
            access_status['disk'] = True
        except Exception:
            access_status['disk'] = False
        
        # Test network access
        try:
            psutil.net_io_counters()
            access_status['network'] = True
        except Exception:
            access_status['network'] = False
        
        # Test process access
        try:
            list(psutil.process_iter())
            access_status['processes'] = True
        except Exception:
            access_status['processes'] = False
        
        return access_status
    
    def close(self):
        """Clean up resources and close the metrics collector."""
        try:
            # Clear caches
            self._disk_partitions = None
            self._network_interfaces = None
            self._last_network_stats.clear()
            self._last_disk_stats.clear()
            
            self.logger.info("MetricsCollector closed successfully")
            
        except Exception as e:
            self.logger.error(f"Error closing MetricsCollector: {e}")


class MetricsCache:
    """
    Simple caching mechanism for expensive metric operations.
    """
    
    def __init__(self, ttl: int = 60):
        """
        Initialize metrics cache.
        
        Args:
            ttl: Time-to-live for cached entries in seconds
        """
        self.ttl = ttl
        self._cache = {}
        self._timestamps = {}
    
    def get(self, key: str) -> Optional[Any]:
        """Get cached value if still valid."""
        if key not in self._cache:
            return None
        
        if time.time() - self._timestamps[key] > self.ttl:
            self.remove(key)
            return None
        
        return self._cache[key]
    
    def set(self, key: str, value: Any):
        """Store value in cache."""
        self._cache[key] = value
        self._timestamps[key] = time.time()
    
    def remove(self, key: str):
        """Remove entry from cache."""
        self._cache.pop(key, None)
        self._timestamps.pop(key, None)
    
    def clear(self):
        """Clear all cached entries."""
        self._cache.clear()
        self._timestamps.clear()
    
    def cleanup(self):
        """Remove expired entries."""
        current_time = time.time()
        expired_keys = [
            key for key, timestamp in self._timestamps.items()
            if current_time - timestamp > self.ttl
        ]
        
        for key in expired_keys:
            self.remove(key)
