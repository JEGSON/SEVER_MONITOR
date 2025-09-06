"""
Utility Functions - Common utilities and helper functions
Contains configuration loading, logging setup, validation, and formatting utilities.
"""

import yaml
import logging
import logging.handlers
import os
import sys
from pathlib import Path
from typing import Dict, Any, Optional, Union
import re
import json
from datetime import datetime, timedelta


def load_config(config_file: str) -> Dict[str, Any]:
    """
    Load configuration from YAML file with error handling.
    
    Args:
        config_file: Path to configuration file
        
    Returns:
        Configuration dictionary
        
    Raises:
        FileNotFoundError: If config file doesn't exist
        yaml.YAMLError: If config file is invalid YAML
    """
    config_path = Path(config_file)
    
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_file}")
    
    try:
        with open(config_path, 'r', encoding='utf-8') as file:
            config = yaml.safe_load(file)
            
        if config is None:
            raise yaml.YAMLError("Configuration file is empty or invalid")
            
        return config
        
    except yaml.YAMLError as e:
        raise yaml.YAMLError(f"Error parsing configuration file: {e}")


def validate_config(config: Dict[str, Any]) -> bool:
    """
    Validate configuration dictionary for required fields and correct types.
    
    Args:
        config: Configuration dictionary to validate
        
    Returns:
        True if configuration is valid
        
    Raises:
        ValueError: If configuration is invalid
    """
    required_sections = ['intervals', 'metrics', 'output', 'logging']
    
    # Check required sections exist
    for section in required_sections:
        if section not in config:
            raise ValueError(f"Missing required configuration section: {section}")
    
    # Validate intervals section
    intervals = config.get('intervals', {})
    if not isinstance(intervals, dict):
        raise ValueError("'intervals' section must be a dictionary")
    
    default_interval = intervals.get('default')
    if default_interval is not None and (not isinstance(default_interval, int) or default_interval < 1):
        raise ValueError("'intervals.default' must be a positive integer")
    
    # Validate metrics section
    metrics = config.get('metrics', {})
    if not isinstance(metrics, dict):
        raise ValueError("'metrics' section must be a dictionary")
    
    valid_metric_types = ['cpu', 'memory', 'disk', 'network', 'processes', 'system']
    for metric_type in metrics:
        if metric_type not in valid_metric_types:
            print(f"Warning: Unknown metric type '{metric_type}' in configuration")
    
    # Validate output section
    output = config.get('output', {})
    if not isinstance(output, dict):
        raise ValueError("'output' section must be a dictionary")
    
    # Validate file output if enabled
    if output.get('file', {}).get('enabled', False):
        file_config = output['file']
        if 'path' not in file_config:
            raise ValueError("'output.file.path' is required when file output is enabled")
        
        # Check if directory is writable
        file_path = Path(file_config['path'])
        try:
            file_path.parent.mkdir(parents=True, exist_ok=True)
        except PermissionError:
            raise ValueError(f"Cannot create directory for output file: {file_path.parent}")
    
    # Validate database output if enabled
    if output.get('database', {}).get('enabled', False):
        db_config = output['database']
        if 'path' not in db_config:
            raise ValueError("'output.database.path' is required when database output is enabled")
    
    # Validate logging section
    logging_config = config.get('logging', {})
    if not isinstance(logging_config, dict):
        raise ValueError("'logging' section must be a dictionary")
    
    log_level = logging_config.get('level', 'INFO')
    valid_log_levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
    if log_level not in valid_log_levels:
        raise ValueError(f"Invalid log level '{log_level}'. Must be one of: {valid_log_levels}")
    
    return True


def setup_logging(level: str = 'INFO', log_file: str = None, 
                 max_size: str = '10MB', backup_count: int = 3) -> logging.Logger:
    """
    Set up logging with console and optional file output.
    
    Args:
        level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_file: Path to log file (optional)
        max_size: Maximum size of log file before rotation
        backup_count: Number of backup files to keep
        
    Returns:
        Configured logger instance
    """
    # Create logger
    logger = logging.getLogger('ServerMonitor')
    logger.setLevel(getattr(logging, level.upper()))
    
    # Clear existing handlers to avoid duplicates
    logger.handlers.clear()
    
    # Create formatter
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    
    # File handler with rotation if specified
    if log_file:
        try:
            log_path = Path(log_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            
            max_bytes = parse_size_string(max_size)
            file_handler = logging.handlers.RotatingFileHandler(
                log_file,
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding='utf-8'
            )
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
            
        except Exception as e:
            logger.warning(f"Could not set up file logging: {e}")
    
    return logger


def parse_size_string(size_str: str) -> int:
    """
    Parse size string like '10MB', '1GB' into bytes.
    
    Args:
        size_str: Size string (e.g., '10MB', '1GB', '500KB')
        
    Returns:
        Size in bytes
        
    Raises:
        ValueError: If size string is invalid
    """
    size_str = size_str.strip().upper()
    
    # Regular expression to match number and unit
    match = re.match(r'^(\d+(?:\.\d+)?)\s*([KMGT]?B?)$', size_str)
    
    if not match:
        raise ValueError(f"Invalid size format: {size_str}")
    
    number, unit = match.groups()
    number = float(number)
    
    # Convert to bytes
    multipliers = {
        'B': 1,
        'KB': 1024,
        'MB': 1024**2,
        'GB': 1024**3,
        'TB': 1024**4,
        '': 1,  # Default to bytes
        'K': 1024,
        'M': 1024**2,
        'G': 1024**3,
        'T': 1024**4
    }
    
    multiplier = multipliers.get(unit, 1)
    return int(number * multiplier)


def format_bytes(bytes_value: Union[int, float], precision: int = 2) -> str:
    """
    Format bytes into human-readable format.
    
    Args:
        bytes_value: Number of bytes
        precision: Decimal places for formatting
        
    Returns:
        Human-readable string (e.g., '1.5 GB', '256 MB')
    """
    if bytes_value == 0:
        return "0 B"
    
    units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB']
    bytes_value = abs(bytes_value)
    
    for i, unit in enumerate(units):
        if bytes_value < 1024 or i == len(units) - 1:
            break
        bytes_value /= 1024
    
    return f"{bytes_value:.{precision}f} {unit}"


def format_duration(seconds: Union[int, float]) -> str:
    """
    Format duration in seconds to human-readable format.
    
    Args:
        seconds: Duration in seconds
        
    Returns:
        Human-readable duration string
    """
    if seconds < 0:
        return "Invalid duration"
    
    # Convert to timedelta for easy formatting
    td = timedelta(seconds=int(seconds))
    
    days = td.days
    hours, remainder = divmod(td.seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if seconds or not parts:  # Show seconds if no other parts or if it's the only part
        parts.append(f"{seconds}s")
    
    return " ".join(parts)


def format_percentage(value: Union[int, float], precision: int = 1) -> str:
    """
    Format percentage value with proper formatting.
    
    Args:
        value: Percentage value (0-100)
        precision: Decimal places
        
    Returns:
        Formatted percentage string
    """
    return f"{value:.{precision}f}%"


def safe_divide(numerator: Union[int, float], denominator: Union[int, float], 
                default: Union[int, float] = 0) -> float:
    """
    Safely divide two numbers, returning default value if division by zero.
    
    Args:
        numerator: Numerator value
        denominator: Denominator value
        default: Default value to return if denominator is zero
        
    Returns:
        Division result or default value
    """
    if denominator == 0:
        return default
    return numerator / denominator


def clamp(value: Union[int, float], min_val: Union[int, float], 
          max_val: Union[int, float]) -> Union[int, float]:
    """
    Clamp value between minimum and maximum bounds.
    
    Args:
        value: Value to clamp
        min_val: Minimum allowed value
        max_val: Maximum allowed value
        
    Returns:
        Clamped value
    """
    return max(min_val, min(value, max_val))


def get_color_for_percentage(percentage: float, reverse: bool = False) -> str:
    """
    Get color code for percentage value (useful for console output).
    
    Args:
        percentage: Percentage value (0-100)
        reverse: If True, high values are good (green), if False, high values are bad (red)
        
    Returns:
        ANSI color code string
    """
    # ANSI color codes
    colors = {
        'green': '\033[92m',
        'yellow': '\033[93m',
        'red': '\033[91m',
        'reset': '\033[0m'
    }
    
    if reverse:
        # Higher values are better (e.g., for free space)
        if percentage >= 70:
            return colors['green']
        elif percentage >= 30:
            return colors['yellow']
        else:
            return colors['red']
    else:
        # Lower values are better (e.g., for CPU usage)
        if percentage <= 50:
            return colors['green']
        elif percentage <= 80:
            return colors['yellow']
        else:
            return colors['red']


def create_progress_bar(percentage: float, width: int = 20, 
                       filled_char: str = '█', empty_char: str = '░') -> str:
    """
    Create a text-based progress bar for percentage values.
    
    Args:
        percentage: Percentage value (0-100)
        width: Width of progress bar in characters
        filled_char: Character for filled portion
        empty_char: Character for empty portion
        
    Returns:
        Progress bar string
    """
    filled_width = int((percentage / 100) * width)
    empty_width = width - filled_width
    
    return f"{filled_char * filled_width}{empty_char * empty_width}"


def validate_file_path(file_path: str, create_dirs: bool = True) -> bool:
    """
    Validate file path and optionally create directories.
    
    Args:
        file_path: Path to validate
        create_dirs: Whether to create parent directories if they don't exist
        
    Returns:
        True if path is valid and accessible
    """
    try:
        path = Path(file_path)
        
        # Create parent directories if requested
        if create_dirs:
            path.parent.mkdir(parents=True, exist_ok=True)
        
        # Check if parent directory exists and is writable
        if not path.parent.exists():
            return False
        
        # Test write permissions by creating a temporary file
        test_file = path.parent / f".test_write_{os.getpid()}"
        try:
            test_file.touch()
            test_file.unlink()
            return True
        except (PermissionError, OSError):
            return False
            
    except Exception:
        return False


def is_port_available(port: int, host: str = 'localhost') -> bool:
    """
    Check if a network port is available.
    
    Args:
        port: Port number to check
        host: Host to check on
        
    Returns:
        True if port is available
    """
    import socket
    
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(1)
            result = sock.connect_ex((host, port))
            return result != 0  # Port is available if connection failed
    except Exception:
        return False


def get_system_info() -> Dict[str, Any]:
    """
    Get basic system information.
    
    Returns:
        Dictionary containing system information
    """
    import platform
    import psutil
    
    try:
        return {
            'hostname': platform.node(),
            'platform': platform.system(),
            'platform_release': platform.release(),
            'platform_version': platform.version(),
            'architecture': platform.machine(),
            'processor': platform.processor(),
            'python_version': platform.python_version(),
            'cpu_cores': psutil.cpu_count(logical=False),
            'cpu_threads': psutil.cpu_count(logical=True),
            'memory_total': psutil.virtual_memory().total,
            'boot_time': datetime.fromtimestamp(psutil.boot_time()).isoformat()
        }
    except Exception as e:
        return {'error': str(e)}


def sanitize_filename(filename: str) -> str:
    """
    Sanitize filename by removing/replacing invalid characters.
    
    Args:
        filename: Original filename
        
    Returns:
        Sanitized filename safe for filesystem
    """
    # Remove or replace invalid characters
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        filename = filename.replace(char, '_')
    
    # Remove leading/trailing spaces and dots
    filename = filename.strip(' .')
    
    # Ensure filename is not empty
    if not filename:
        filename = 'unnamed'
    
    # Limit length to reasonable size
    if len(filename) > 255:
        filename = filename[:255]
    
    return filename


def deep_merge_dicts(base_dict: Dict[str, Any], update_dict: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deep merge two dictionaries, with update_dict values taking precedence.
    
    Args:
        base_dict: Base dictionary
        update_dict: Dictionary with updates
        
    Returns:
        Merged dictionary
    """
    result = base_dict.copy()
    
    for key, value in update_dict.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge_dicts(result[key], value)
        else:
            result[key] = value
    
    return result


def retry_operation(func, max_retries: int = 3, delay: float = 1.0, 
                   backoff_multiplier: float = 2.0, logger: logging.Logger = None):
    """
    Retry operation with exponential backoff.
    
    Args:
        func: Function to retry
        max_retries: Maximum number of retry attempts
        delay: Initial delay between retries in seconds
        backoff_multiplier: Multiplier for delay on each retry
        logger: Logger for error messages
        
    Returns:
        Result of successful function call
        
    Raises:
        Exception: Last exception if all retries failed
    """
    import time
    
    last_exception = None
    current_delay = delay
    
    for attempt in range(max_retries + 1):
        try:
            return func()
        except Exception as e:
            last_exception = e
            
            if attempt < max_retries:
                if logger:
                    logger.warning(f"Operation failed (attempt {attempt + 1}/{max_retries + 1}): {e}")
                    logger.info(f"Retrying in {current_delay:.1f} seconds...")
                
                time.sleep(current_delay)
                current_delay *= backoff_multiplier
            else:
                if logger:
                    logger.error(f"Operation failed after {max_retries + 1} attempts: {e}")
    
    raise last_exception


def calculate_percentile(values: list, percentile: float) -> float:
    """
    Calculate percentile value from a list of numbers.
    
    Args:
        values: List of numeric values
        percentile: Percentile to calculate (0-100)
        
    Returns:
        Percentile value
    """
    if not values:
        return 0.0
    
    sorted_values = sorted(values)
    n = len(sorted_values)
    
    if percentile <= 0:
        return sorted_values[0]
    if percentile >= 100:
        return sorted_values[-1]
    
    index = (percentile / 100) * (n - 1)
    lower_index = int(index)
    upper_index = min(lower_index + 1, n - 1)
    
    if lower_index == upper_index:
        return sorted_values[lower_index]
    
    # Linear interpolation
    weight = index - lower_index
    return sorted_values[lower_index] * (1 - weight) + sorted_values[upper_index] * weight


def json_serial(obj):
    """
    JSON serializer for objects not serializable by default json code.
    
    Args:
        obj: Object to serialize
        
    Returns:
        JSON serializable representation
    """
    if isinstance(obj, datetime):
        return obj.isoformat()
    elif isinstance(obj, timedelta):
        return obj.total_seconds()
    elif hasattr(obj, '__dict__'):
        return obj.__dict__
    else:
        return str(obj)


def load_json_config(config_file: str) -> Dict[str, Any]:
    """
    Load configuration from JSON file.
    
    Args:
        config_file: Path to JSON configuration file
        
    Returns:
        Configuration dictionary
    """
    config_path = Path(config_file)
    
    if not config_path.exists():
        raise FileNotFoundError(f"JSON configuration file not found: {config_file}")
    
    try:
        with open(config_path, 'r', encoding='utf-8') as file:
            config = json.load(file)
            
        if config is None:
            raise json.JSONDecodeError("Configuration file is empty or invalid", "", 0)
            
        return config
        
    except json.JSONDecodeError as e:
        raise json.JSONDecodeError(f"Error parsing JSON configuration file: {e}", e.doc, e.pos)


def save_config(config: Dict[str, Any], config_file: str, format: str = 'yaml') -> bool:
    """
    Save configuration to file.
    
    Args:
        config: Configuration dictionary to save
        config_file: Path to save configuration
        format: File format ('yaml' or 'json')
        
    Returns:
        True if saved successfully
    """
    try:
        config_path = Path(config_file)
        config_path.parent.mkdir(parents=True, exist_ok=True)
        
        if format.lower() == 'yaml':
            with open(config_path, 'w', encoding='utf-8') as file:
                yaml.dump(config, file, default_flow_style=False, indent=2)
        elif format.lower() == 'json':
            with open(config_path, 'w', encoding='utf-8') as file:
                json.dump(config, file, indent=2, default=json_serial)
        else:
            raise ValueError(f"Unsupported format: {format}")
        
        return True
        
    except Exception as e:
        print(f"Error saving configuration: {e}")
        return False


def get_default_config() -> Dict[str, Any]:
    """
    Get default configuration dictionary.
    
    Returns:
        Default configuration dictionary
    """
    return {
        'intervals': {
            'default': 5,
            'cpu': 1,
            'memory': 2,
            'disk': 10,
            'network': 3,
            'processes': 5
        },
        'metrics': {
            'cpu': {'enabled': True, 'per_core': True, 'load_average': True},
            'memory': {'enabled': True, 'physical': True, 'swap': True},
            'disk': {'enabled': True, 'usage': True, 'io_stats': False},
            'network': {'enabled': True, 'interfaces': 'all', 'connections': False},
            'processes': {'enabled': True, 'top_cpu': 5, 'top_memory': 5},
            'system': {'enabled': True, 'uptime': True, 'users': False}
        },
        'output': {
            'console': {'enabled': True, 'format': 'table', 'colors': True},
            'file': {'enabled': False, 'format': 'csv', 'path': 'data/metrics.csv'},
            'database': {'enabled': False, 'type': 'sqlite', 'path': 'data/metrics.db'}
        },
        'logging': {
            'level': 'INFO',
            'file': 'logs/monitor.log',
            'max_size': '10MB',
            'backup_count': 3
        },
        'alerts': {
            'enabled': False,
            'config_file': 'config/alert_thresholds.yaml'
        }
    }


def validate_metric_thresholds(thresholds: Dict[str, Any]) -> bool:
    """
    Validate alert threshold configuration.
    
    Args:
        thresholds: Threshold configuration dictionary
        
    Returns:
        True if thresholds are valid
        
    Raises:
        ValueError: If thresholds are invalid
    """
    required_metrics = ['cpu', 'memory', 'disk', 'network']
    
    for metric in required_metrics:
        if metric not in thresholds:
            raise ValueError(f"Missing threshold configuration for metric: {metric}")
        
        metric_config = thresholds[metric]
        if not isinstance(metric_config, dict):
            raise ValueError(f"Threshold configuration for '{metric}' must be a dictionary")
        
        # Check for required threshold types
        for threshold_type in metric_config:
            threshold_data = metric_config[threshold_type]
            
            if 'warning' not in threshold_data or 'critical' not in threshold_data:
                raise ValueError(f"Missing 'warning' or 'critical' threshold for {metric}.{threshold_type}")
            
            warning = threshold_data['warning']
            critical = threshold_data['critical']
            
            if not isinstance(warning, (int, float)) or not isinstance(critical, (int, float)):
                raise ValueError(f"Threshold values must be numeric for {metric}.{threshold_type}")
            
            if warning >= critical:
                raise ValueError(f"Warning threshold must be less than critical threshold for {metric}.{threshold_type}")
    
    return True


def format_table_data(data: Dict[str, Any], max_width: int = 80) -> str:
    """
    Format dictionary data into a readable table format.
    
    Args:
        data: Data dictionary to format
        max_width: Maximum width of the table
        
    Returns:
        Formatted table string
    """
    if not data:
        return "No data available"
    
    lines = []
    
    def add_section(section_name: str, section_data: Any, indent: int = 0):
        prefix = "  " * indent
        
        if isinstance(section_data, dict):
            lines.append(f"{prefix}{section_name}:")
            for key, value in section_data.items():
                add_section(key, value, indent + 1)
        elif isinstance(section_data, list):
            lines.append(f"{prefix}{section_name}: [{len(section_data)} items]")
            for i, item in enumerate(section_data[:3]):  # Show first 3 items
                add_section(f"[{i}]", item, indent + 1)
            if len(section_data) > 3:
                lines.append(f"{prefix}  ... and {len(section_data) - 3} more")
        else:
            # Format the value based on its type
            if isinstance(section_data, float):
                formatted_value = f"{section_data:.2f}"
            else:
                formatted_value = str(section_data)
            
            lines.append(f"{prefix}{section_name}: {formatted_value}")
    
    for key, value in data.items():
        add_section(key, value)
    
    return "\n".join(lines)


class ConfigManager:
    """
    Configuration manager for handling configuration files and validation.
    """
    
    def __init__(self, config_file: str):
        self.config_file = Path(config_file)
        self.config = {}
        self.load_config()
    
    def load_config(self):
        """Load configuration from file."""
        try:
            if self.config_file.suffix.lower() == '.json':
                self.config = load_json_config(str(self.config_file))
            else:
                self.config = load_config(str(self.config_file))
        except (FileNotFoundError, yaml.YAMLError, json.JSONDecodeError):
            # Use default configuration if file doesn't exist or is invalid
            self.config = get_default_config()
            self.save_config()
    
    def save_config(self):
        """Save current configuration to file."""
        format = 'json' if self.config_file.suffix.lower() == '.json' else 'yaml'
        save_config(self.config, str(self.config_file), format)
    
    def get(self, key: str, default=None):
        """Get configuration value using dot notation."""
        keys = key.split('.')
        value = self.config
        
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        
        return value
    
    def set(self, key: str, value):
        """Set configuration value using dot notation."""
        keys = key.split('.')
        target = self.config
        
        for k in keys[:-1]:
            if k not in target:
                target[k] = {}
            target = target[k]
        
        target[keys[-1]] = value
    
    def validate(self):
        """Validate current configuration."""
        return validate_config(self.config)
    
    def merge(self, other_config: Dict[str, Any]):
        """Merge another configuration into current one."""
        self.config = deep_merge_dicts(self.config, other_config)
    
    def to_dict(self) -> Dict[str, Any]:
        """Get configuration as dictionary."""
        return self.config.copy()


# Global constants and defaults
DEFAULT_MONITORING_INTERVAL = 5
DEFAULT_LOG_LEVEL = 'INFO'
DEFAULT_DATA_RETENTION_DAYS = 30
DEFAULT_MAX_MEMORY_BUFFER = 1000

# Color constants for console output
class Colors:
    """ANSI color codes for console output."""
    RED = '\033[91m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    MAGENTA = '\033[95m'
    CYAN = '\033[96m'
    WHITE = '\033[97m'
    RESET = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'


def print_colored(text: str, color: str = Colors.RESET, bold: bool = False):
    """Print colored text to console."""
    prefix = Colors.BOLD if bold else ''
    print(f"{prefix}{color}{text}{Colors.RESET}")


def print_success(text: str):
    """Print success message in green."""
    print_colored(text, Colors.GREEN)


def print_warning(text: str):
    """Print warning message in yellow."""
    print_colored(text, Colors.YELLOW)


def print_error(text: str):
    """Print error message in red."""
    print_colored(text, Colors.RED, bold=True)


def print_info(text: str):
    """Print info message in blue."""
    print_colored(text, Colors.BLUE)