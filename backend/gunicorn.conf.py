"""
Production Gunicorn WSGI Server Configuration for NovaCart.

Key Level 2 Infrastructure Concepts Implemented:
1. Multi-Worker Concurrency: Multiple worker processes + threads handle concurrent requests
   (rule of thumb: 2 * CPU + 1 for sync/gthread workloads).
2. Connection Draining (`graceful_timeout`): On SIGTERM / zero-downtime deploy, Gunicorn stops
   accepting new connections and waits up to 30s for in-flight checkout requests to finish.
3. Worker Recycling (`max_requests` + `max_requests_jitter`): Periodically restarts workers
   with random jitter to prevent gradual memory bloat without restarting all workers at once.
4. Keep-Alive (`keepalive`): Reuses TCP connections behind Nginx reverse proxy.
"""
import multiprocessing
import os

_port = os.getenv("PORT", "8000")
bind = os.getenv("GUNICORN_BIND", f"0.0.0.0:{_port}")

# Worker & thread concurrency (safe default for multi-container local/cloud deployments)
workers = int(os.getenv("GUNICORN_WORKERS", max(2, min(4, multiprocessing.cpu_count()))))
worker_class = "gthread"
threads = int(os.getenv("GUNICORN_THREADS", 2))

# Timeouts & Connection Draining
timeout = int(os.getenv("GUNICORN_TIMEOUT", 30))
graceful_timeout = int(os.getenv("GUNICORN_GRACEFUL_TIMEOUT", 30))
keepalive = int(os.getenv("GUNICORN_KEEPALIVE", 5))

# Prevent memory leaks over long uptime; jitter avoids simultaneous worker restarts
max_requests = int(os.getenv("GUNICORN_MAX_REQUESTS", 1000))
max_requests_jitter = int(os.getenv("GUNICORN_MAX_REQUESTS_JITTER", 100))

# Structured stdout/stderr logging for Docker & cloud log aggregators
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("GUNICORN_LOG_LEVEL", "info")
access_log_format = (
    '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s" '
    'req_time_us=%(D)s worker_pid=%(p)s'
)
