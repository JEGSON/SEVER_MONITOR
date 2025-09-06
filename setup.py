from pathlib import Path
from setuptools import setup


README = Path(__file__).with_name("README.md")
long_description = README.read_text(encoding="utf-8") if README.exists() else "Server monitor"


setup(
    name="server-monitor",
    version="0.1.0",
    description="Robust server performance monitor with alerts and multiple outputs",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="",
    python_requires=">=3.9",
    # Install as top-level modules from src/
    package_dir={"": "src"},
    py_modules=[
        "server_monitor",
        "metrics_collector",
        "data_handler",
        "alert_manager",
        "utils",
        "analysis",
    ],
    include_package_data=True,
    install_requires=[
        "psutil>=5.9.0",
        "PyYAML>=6.0",
        "requests>=2.28.0",
        "rich>=12.0.0",
    ],
    extras_require={
        "viz": ["pandas>=1.5.0", "matplotlib>=3.6.0", "plotly>=5.11.0"],
        "dev": ["pytest>=7.0.0", "pytest-cov>=4.0.0"],
    },
    entry_points={
        "console_scripts": [
            "server-monitor=server_monitor:main",
        ]
    },
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
)
