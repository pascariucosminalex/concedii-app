"""Gunicorn configuration for production-ready deployment."""
import logging
import multiprocessing
import os

_port = os.getenv('PORT', '5000')
bind = os.getenv('GUNICORN_BIND', f'0.0.0.0:{_port}')
workers = int(os.getenv('GUNICORN_WORKERS', str(multiprocessing.cpu_count() * 2 + 1)))
worker_class = os.getenv('GUNICORN_WORKER_CLASS', 'sync')
accesslog = os.getenv('GUNICORN_ACCESSLOG', '-')
errorlog = os.getenv('GUNICORN_ERRORLOG', '-')
loglevel = os.getenv('GUNICORN_LOG_LEVEL', 'info')
keepalive = int(os.getenv('GUNICORN_KEEPALIVE', '5'))
timeout = int(os.getenv('GUNICORN_TIMEOUT', '30'))
preload_app = os.getenv('GUNICORN_PRELOAD', 'false').lower() == 'true'


class AccessLogFilter(logging.Filter):
    """Filter healthcheck and metrics hits out of the access log."""

    def __init__(self, name: str = ""):
        super().__init__(name)
        raw = os.getenv('GUNICORN_ACCESSLOG_EXCLUDE', '/healthz,/metrics')
        self._paths = tuple(p.strip() for p in raw.split(',') if p.strip())
        raw_agents = os.getenv(
            'GUNICORN_ACCESSLOG_EXCLUDE_AGENTS',
            'kube-probe/,Blackbox Exporter/',
        )
        self._agents = tuple(agent.strip().lower() for agent in raw_agents.split(',') if agent.strip())

    def filter(self, record: logging.LogRecord) -> bool:  # pragma: no cover - integrated by Gunicorn
        request = ""
        status_code = ""
        user_agent = ""

        if isinstance(record.args, dict):
            request = record.args.get('r', '') or ""
            status_code = record.args.get('s', '') or ""
            user_agent = record.args.get('a', '') or ""
        elif record.args:
            request = record.args[0] or ""

        def _is_success(code: str) -> bool:
            try:
                value = int(code)
            except (TypeError, ValueError):
                return False
            return 200 <= value < 400

        matches_path = any(path and f" {path}" in request for path in self._paths)
        ua_lower = user_agent.lower()
        matches_probe_agent = any(agent in ua_lower for agent in self._agents)

        if _is_success(status_code) and (matches_path or matches_probe_agent):
            return False
        return True


def on_starting(server):  # pragma: no cover - hook Gunicorn
    logging.getLogger('gunicorn.access').addFilter(AccessLogFilter())
