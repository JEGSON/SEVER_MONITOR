


import argparse
import logging
import signal
import sys
import time
import threading
from pathlib import Path
from typing import Dict, Any, Optional, List


from metrics_collector import MetricsCollector
from alert_manager import AlertManager
from data_handler import DataHandler
from utils import setup_logging, load_config, validate_config, deep_merge_dicts


class ServerMonitor:
    """
    Main server monitoring class that orchestrates all monitoring activities.
    
    This class manages the lifecycle of monitoring operations, coordinates
    between different components, and handles graceful shutdown.
    """

    def __init__(self, config_file: str = None, **kwargs):
        """
        Initialize the ServerMonitor.
        
        Args:
            config_file: Path to configuration file
            **kwargs: Override configuration parameters
        """
        self.config_file = config_file or "config/monitor_config.yaml"
        self.config = self._load_configuration(**kwargs)
        self.logger = self._setup_logging()

        # Core Components
        self.metrics_collector = None
        self.alert_manager = None
        self.data_handler = None

        # Runtime state
        self.is_running = False
        self.monitoring_thread = None
        self.shutdown_event = threading.Event()

        # Performance Tracking
        self.start_time = None
        self.metrics_collected = 0
        self.errors_count = 0

        # Initialize components
        self._initialize_components()
        self._setup_signal_handlers()

    def _load_configuration(self, **kwargs) -> Dict[str, Any]:
        
        """
        Load and validate configuration from file and overrides.       """
 
        try:
            config = load_config(self.config_file)

            # Apply command-line overrides with deep-merge for nested dicts
            for key, value in kwargs.items():
                if value is None:
                    continue
                if isinstance(value, dict) and isinstance(config.get(key), dict):
                    config[key] = deep_merge_dicts(config.get(key, {}), value)
                else:
                    config[key] = value

            # Validate configuration
            validate_config(config)
            return config
        
        except Exception as e:
            print(f"Error loading configuration: {e}")
            sys.exit(1)


    def _setup_logging(self) -> logging.Logger:
        """Set up logging based on configuration."""
        return setup_logging(
            level=self.config.get('logging', {}).get('level', 'INFO'),
            log_file=self.config.get('logging', {}).get('file', 'logs/monitor.log'),
            max_size=self.config.get('logging', {}).get('max_size', '10MB'),
            backup_count=self.config.get('logging', {}).get('backup_count', 3)
        )
    
    def _initialize_components(self):
        """Initialize core components of the monitoring system."""
        try:
            self.logger.info("Initializing components...")

            # Initialize Metrics Collector
            self.metrics_collector = MetricsCollector(
                config=self.config.get('metrics', {}),
                intervals=self.config.get('intervals', {}),
                logger=self.logger
            )
            
            # Initialize data Handler
            self.data_handler = DataHandler(
                config=self.config.get('output', {}),
                logger=self.logger
            )

            # Initialize Alert Manager if enabled
            if self.config.get('alerts', {}).get('enabled', False):
                self.alert_manager = AlertManager(
                    config=self.config.get('alerts', {}),
                    logger=self.logger
                )

            self.logger.info("Components initialized successfully.")    


        except Exception as e:
            self.logger.error(f"Error initializing components: {e}")
            raise


    def _setup_signal_handlers(self):        
        """Set up signal handlers for graceful shutdown."""
        def signal_handler(signum, frame):
            self.logger.info(f"Received signal {signum}, initiating shutdown...")
            self.stop()

        signal.signal(signal.SIGINT, signal_handler)    
        signal.signal(signal.SIGTERM, signal_handler)

    def start(self, daemon: bool = False) -> bool:
        """
        Start the monitoring process.
        
        Args:
            daemon: Run as a daemon thread if True
        Returns:
            True if started successfully, False otherwise
        """
        if self.is_running:
            self.logger.warning("Monitoring is already running.")
            return False

        try:
            self.logger.info("Starting monitoring process...")
            self.is_running = True
            self.start_time = time.time()
            
            # start monitoring in seperate thread
            if daemon:
                self.monitoring_thread = threading.Thread(
                    target=self._monitoring_loop,
                    name="MonitoringThread",
                    daemon=True
                )
                self.monitoring_thread.start()
                self.logger.info("Monitor started in daemon mode")
            else:
                # Run in main thread
                self._monitoring_loop()
            
            return True
        
        except Exception as e:
            self.logger.error(f"Error starting monitoring: {e}")
            self.is_running = False
            return False
        

    def stop(self):
        """Stop the monitoring process gracefully."""
        if not self.is_running:
            self.logger.warning("Monitoring is not running.")
            return

        self.logger.info("Stopping monitoring process...")    
        self.is_running = False
        self.shutdown_event.set()


        # Wait for monitoring thread to finish
        if self.monitoring_thread and self.monitoring_thread.is_alive():
            self.monitoring_thread.join(timeout=5)


        # Cleanup components
        self._cleanup_components()    

        # Log final stats
        runtime = time.time() - self.start_time if self.start_time else 0
        self.logger.info(f"Monitoring stopped. Runtime: {runtime:.2f}s, "
                         f"Metrics Collected: {self.metrics_collected}, "
                         f"Errors: {self.errors_count}")
        

    def _monitoring_loop(self):
        """Main monitoring loop that collects and processes metrics."""
        self.logger.info("Monitoring loop started")
        
        default_interval = self.config.get('intervals', {}).get('default', 5)
        console_cfg = self.config.get('output', {}).get('console', {})
        live_enabled = console_cfg.get('enabled', True) and console_cfg.get('format', 'table') == 'table' and console_cfg.get('live', True)

        live = None
        console = None
        if live_enabled:
            try:
                from rich.console import Console
                from rich.live import Live
                console = Console()
                placeholder = self._build_table({'system': {'uptime': {'seconds': 0}}})
                live = Live(placeholder, console=console, refresh_per_second=4)
                live.start()
            except Exception as e:
                self.logger.warning(f"Live console not available, falling back to static table: {e}")
                live = None

        while self.is_running and not self.shutdown_event.is_set():
            try:
                cycle_start = time.time()
                
                # Collect metrics
                metrics = self.metrics_collector.collect_all_metrics()
                
                if metrics:
                    # Process and store metrics
                    self.data_handler.store_metrics(metrics)
                    
                    # Check for alerts
                    if self.alert_manager:
                        self.alert_manager.check_alerts(metrics)
                    
                    # Display metrics if console output enabled
                    if self.config.get('output', {}).get('console', {}).get('enabled', True):
                        if live:
                            try:
                                table = self._build_table(metrics)
                                live.update(table, refresh=True)
                            except Exception:
                                pass
                        else:
                            self._display_metrics(metrics)
                    
                    self.metrics_collected += 1
                
                # Calculate sleep time to maintain interval
                cycle_time = time.time() - cycle_start
                sleep_time = max(0, default_interval - cycle_time)
                
                if sleep_time > 0:
                    self.shutdown_event.wait(timeout=sleep_time)
                
            except Exception as e:
                self.errors_count += 1
                self.logger.error(f"Error in monitoring loop: {e}")
                
                # Sleep before retrying
                if not self.shutdown_event.wait(timeout=1):
                    continue
        
        if live:
            try:
                live.stop()
            except Exception:
                pass
        self.logger.info("Monitoring loop ended")
    def _display_metrics(self, metrics: Dict[str, Any]):
        """Display metrics to console based on configuration."""
        try:
            output_config = self.config.get('output', {}).get('console', {})
            format_type = output_config.get('format', 'table')
            
            if format_type == 'table':
                self._display_table_format(metrics, output_config.get('colors', True))
            elif format_type == 'json':
                self._display_json_format(metrics)
            else:
                self._display_simple_format(metrics)
                
        except Exception as e:
            self.logger.error(f"Error displaying metrics: {e}")
    
    def _display_table_format(self, metrics: Dict[str, Any], colors: bool = True):
        """Display metrics in formatted table (non-live)."""
        from rich.console import Console
        console = Console()
        console.print(self._build_table(metrics))

    def _build_table(self, metrics: Dict[str, Any]):
        from rich.table import Table
        # Optional utils for nicer display
        try:
            from utils import create_progress_bar
        except Exception:
            create_progress_bar = None
        table = Table(title="System Performance Metrics")
        table.add_column("Metric")
        table.add_column("Value", justify="right")
        table.add_column("Notes")

        cpu = (metrics.get('cpu') or {})
        cpu_pct = cpu.get('usage_percent')
        table.add_row("CPU %", f"{cpu_pct:.1f}%" if isinstance(cpu_pct, (int, float)) else "-", "")

        # CPU cores and per-core preview
        phys = cpu.get('core_count')
        logi = cpu.get('logical_cores')
        if isinstance(phys, int) or isinstance(logi, int):
            table.add_row("CPU cores", f"{phys or '-'} phys / {logi or '-'} log", "")
        per_core = cpu.get('per_core_usage') if isinstance(cpu, dict) else None
        if isinstance(per_core, list) and per_core:
            preview = per_core[: min(8, len(per_core))]
            if create_progress_bar:
                bars = [create_progress_bar(float(p), width=8) for p in preview if isinstance(p, (int, float))]
                table.add_row("CPU per-core", " ".join(bars) if bars else "-", f"first {len(preview)} cores")
            else:
                pct = [f"{float(p):.0f}%" for p in preview if isinstance(p, (int, float))]
                table.add_row("CPU per-core", ", ".join(pct) if pct else "-", f"first {len(preview)} cores")

        mem = (metrics.get('memory') or {}).get('physical', {}) if isinstance(metrics.get('memory'), dict) else {}
        mem_pct = mem.get('usage_percent')
        mem_used = mem.get('used_gb')
        mem_avail = mem.get('available_gb')
        mem_note = []
        if isinstance(mem_used, (int, float)):
            mem_note.append(f"used {mem_used:.2f} GB")
        if isinstance(mem_avail, (int, float)):
            mem_note.append(f"avail {mem_avail:.2f} GB")
        table.add_row("Memory %", f"{mem_pct:.1f}%" if isinstance(mem_pct, (int, float)) else "-", ", ".join(mem_note))

        disk = (metrics.get('disk') or {})
        usage = disk.get('usage') if isinstance(disk, dict) else None
        disk_pct = None
        if isinstance(usage, dict) and usage:
            vals = [v.get('usage_percent') for v in usage.values() if isinstance(v, dict) and isinstance(v.get('usage_percent'), (int, float))]
            if vals:
                disk_pct = sum(vals) / len(vals)
        table.add_row("Disk %", f"{disk_pct:.1f}%" if isinstance(disk_pct, (int, float)) else "-", "avg across mounts")

        # Disk I/O rates (aggregate)
        io_stats = disk.get('io_stats') if isinstance(disk, dict) else None
        if isinstance(io_stats, dict) and io_stats:
            try:
                r = sum((d.get('read_rate_mbps', 0.0) for d in io_stats.values() if isinstance(d, dict)))
                w = sum((d.get('write_rate_mbps', 0.0) for d in io_stats.values() if isinstance(d, dict)))
                table.add_row("Disk I/O", f"r={r:.2f} MB/s w={w:.2f} MB/s", "aggregate")
            except Exception:
                pass

        net = (metrics.get('network') or {})
        interfaces = net.get('interfaces') if isinstance(net, dict) else None
        total_sent = total_recv = None
        if isinstance(interfaces, dict):
            sent_vals = [v.get('bytes_sent') for v in interfaces.values() if isinstance(v, dict) and isinstance(v.get('bytes_sent'), (int, float))]
            recv_vals = [v.get('bytes_recv') for v in interfaces.values() if isinstance(v, dict) and isinstance(v.get('bytes_recv'), (int, float))]
            if sent_vals:
                total_sent = int(sum(sent_vals))
            if recv_vals:
                total_recv = int(sum(recv_vals))
        table.add_row("Network bytes", f"sent={total_sent} recv={total_recv}" if total_sent is not None and total_recv is not None else "-", "cumulative")

        # Network rates (aggregate)
        if isinstance(interfaces, dict):
            try:
                up = sum((v.get('bytes_sent_rate', 0.0) for v in interfaces.values() if isinstance(v, dict)))
                down = sum((v.get('bytes_recv_rate', 0.0) for v in interfaces.values() if isinstance(v, dict)))
                # Show in KB/s if small, otherwise MB/s
                if up < 1024 * 1024 and down < 1024 * 1024:
                    table.add_row("Net rate", f"up={up/1024:.1f} KB/s down={down/1024:.1f} KB/s", "aggregate")
                else:
                    table.add_row("Net rate", f"up={up/(1024**2):.2f} MB/s down={down/(1024**2):.2f} MB/s", "aggregate")
            except Exception:
                pass

        procs = (metrics.get('processes') or {})
        total_proc = procs.get('total_count') if isinstance(procs, dict) else None
        table.add_row("Processes", str(total_proc) if isinstance(total_proc, (int, float)) else "-", "")

        sysinfo = (metrics.get('system') or {})
        upt = sysinfo.get('uptime', {}) if isinstance(sysinfo, dict) else {}
        up_sec = upt.get('seconds') if isinstance(upt, dict) else None
        table.add_row("Uptime (s)", str(int(up_sec)) if isinstance(up_sec, (int, float)) else "-", "")

        temps = sysinfo.get('temperature') if isinstance(sysinfo, dict) else None
        if isinstance(temps, dict) and temps:
            table.add_row("Temp sensors", str(len(temps)), "system")
        battery = sysinfo.get('battery') if isinstance(sysinfo, dict) else None
        if isinstance(battery, dict) and 'percent' in battery:
            table.add_row("Battery", f"{battery.get('percent')}%", "plugged" if battery.get('plugged_in') else "on battery")

        return table
    
    def _display_json_format(self, metrics: Dict[str, Any]):
        """Display metrics in JSON format."""
        import json
        print(json.dumps(metrics, indent=2, default=str))
    
    def _display_simple_format(self, metrics: Dict[str, Any]):
        """Display metrics in simple text format."""
        timestamp = metrics.get('timestamp', 'Unknown')
        print(f"[{timestamp}] System Metrics:")
        
        for category, data in metrics.items():
            if category != 'timestamp' and isinstance(data, dict):
                print(f"  {category.upper()}:")
                for key, value in data.items():
                    print(f"    {key}: {value}")
    
    def _cleanup_components(self):
        """Clean up all components during shutdown."""
        try:
            if self.data_handler:
                self.data_handler.close()
            
            if self.alert_manager:
                self.alert_manager.close()
            
            if self.metrics_collector:
                self.metrics_collector.close()
                
        except Exception as e:
            self.logger.error(f"Error during cleanup: {e}")
    
    def get_status(self) -> Dict[str, Any]:
        """Get current monitoring status."""
        runtime = time.time() - self.start_time if self.start_time else 0
        
        return {
            'running': self.is_running,
            'uptime': runtime,
            'metrics_collected': self.metrics_collected,
            'errors': self.errors_count,
            'config_file': self.config_file,
            'components': {
                'metrics_collector': self.metrics_collector is not None,
                'data_handler': self.data_handler is not None,
                'alert_manager': self.alert_manager is not None
            }
        }
    
    def get_current_metrics(self) -> Optional[Dict[str, Any]]:
        """Get current system metrics without storing them."""
        if not self.metrics_collector:
            return None
        
        try:
            return self.metrics_collector.collect_all_metrics()
        except Exception as e:
            self.logger.error(f"Error collecting current metrics: {e}")
            return None


def create_argument_parser():
    """Create command-line argument parser."""
    parser = argparse.ArgumentParser(
        description="Robust Server Performance Monitor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python server_monitor.py                          # Basic monitoring
  python server_monitor.py --config custom.yaml    # Custom config
  python server_monitor.py --interval 10 --daemon  # Background monitoring
  python server_monitor.py --metrics cpu,memory    # Monitor specific metrics
        """
    )
    
    parser.add_argument(
        '--config', '-c',
        help='Configuration file path (default: config/monitor_config.yaml)',
        default='config/monitor_config.yaml'
    )
    
    parser.add_argument(
        '--interval', '-i',
        type=int,
        help='Monitoring interval in seconds (default: 5)',
        default=None
    )
    
    parser.add_argument(
        '--metrics', '-m',
        help='Comma-separated list of metrics to monitor (cpu,memory,disk,network)',
        default=None
    )
    
    parser.add_argument(
        '--output', '-o',
        choices=['console', 'csv', 'json', 'database'],
        help='Output format',
        default=None
    )
    
    parser.add_argument(
        '--file', '-f',
        help='Output file path',
        default=None
    )
    
    parser.add_argument(
        '--alerts',
        action='store_true',
        help='Enable alerts',
        default=None
    )
    
    parser.add_argument(
        '--daemon', '-d',
        action='store_true',
        help='Run in daemon mode (background)',
        default=False
    )
    
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Enable verbose output',
        default=False
    )
    
    # Live dashboard toggles
    parser.add_argument(
        '--live',
        dest='live',
        action='store_true',
        help='Enable live in-place console dashboard',
        default=None
    )
    parser.add_argument(
        '--no-live',
        dest='live',
        action='store_false',
        help='Disable live in-place console dashboard'
    )
    
    parser.add_argument(
        '--version',
        action='version',
        version='Server Monitor 1.0.0'
    )
    
    return parser


def main():
    """Main entry point for the server monitor application."""
    parser = create_argument_parser()
    args = parser.parse_args()
    
    # Prepare configuration overrides from command line arguments
    overrides = {}
    
    if args.interval:
        overrides['intervals'] = {'default': args.interval}
    
    if args.metrics:
        # Parse metrics list and enable only specified ones
        enabled_metrics = args.metrics.split(',')
        metrics_config = {}
        for metric in enabled_metrics:
            metrics_config[metric.strip()] = {'enabled': True}
        overrides['metrics'] = metrics_config
    
    if args.output:
        overrides['output'] = {args.output: {'enabled': True}}
    
    if args.file:
        if args.output in ['csv', 'json']:
            overrides['output'] = {args.output: {'enabled': True, 'path': args.file}}
    
    if args.alerts is not None:
        overrides['alerts'] = {'enabled': args.alerts}
    
    if args.verbose:
        overrides['logging'] = {'level': 'DEBUG'}
    
    if args.live is not None:
        overrides.setdefault('output', {})
        # Deep-merge will keep other outputs (csv/json/database)
        overrides['output'] = {'console': {'enabled': True, 'live': args.live}}
    
    try:
        # Create and start monitor
        monitor = ServerMonitor(config_file=args.config, **overrides)
        
        print("Starting Server Performance Monitor...")
        print(f"Configuration: {args.config}")
        print(f"Daemon mode: {'Yes' if args.daemon else 'No'}")
        print("Press Ctrl+C to stop monitoring\n")
        
        success = monitor.start(daemon=args.daemon)
        
        if success and args.daemon:
            # Keep main thread alive for daemon mode
            try:
                while monitor.is_running:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
        
        print("\nShutting down monitor...")
        monitor.stop()
        
    except KeyboardInterrupt:
        print("\nMonitoring interrupted by user")
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
