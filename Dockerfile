FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy source and configs
COPY . .

# Create data/logs volumes
VOLUME ["/app/data", "/app/logs"]

# Make the Python app the entrypoint so additional args are appended
ENTRYPOINT ["python", "src/server_monitor.py"]
# Default arguments (can be overridden/extended at runtime)
CMD ["-c", "config/monitor_config.yaml"]
