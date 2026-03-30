from prometheus_flask_exporter import PrometheusMetrics
from prometheus_client import Counter, Gauge, Histogram

# ===========================
# Setup Prometheus Metrics
# ===========================
def setup_metrics(app):
    metrics = PrometheusMetrics(app)
    metrics.info("leave_app", "Leave management application metrics", version="1.0.0")
    return metrics


# ===========================
# Defined metrics
# ===========================

# Counters
leaves_submitted_total = Counter(
    "leaves_submitted_total", "Total submitted leave requests"
)
logins_success_total = Counter(
    "logins_success_total", "Total successful logins"
)
logins_failed_total = Counter(
    "logins_failed_total", "Total failed logins"
)
leaves_approved_total = Counter(
    "leaves_approved_total", "Total approved leave requests"
)
leaves_rejected_total = Counter(
    "leaves_rejected_total", "Total rejected leave requests"
)
# Per-user events for time-window analysis
leaves_approved_events_total = Counter(
    "leaves_approved_events_total",
    "Approval events per user",
    ["email"],
)
leaves_rejected_events_total = Counter(
    "leaves_rejected_events_total",
    "Rejection events per user",
    ["email"],
)
approved_leaves_total_gauge = Gauge(
    "approved_leaves_total", "Total approved requests"
)
rejected_leaves_total_gauge = Gauge(
    "rejected_leaves_total", "Total rejected requests"
)

# Gauges
users_total = Gauge(
    "users_total", "Total registered users"
)
active_leaves = Gauge(
    "active_leaves", "Number of leave requests currently pending"
)
pending_leaves_total = Gauge(
    "pending_leaves_total", "Total pending leave requests"
)
pending_leaves_by_user = Gauge(
    "pending_leaves_by_user",
    "Pending leave requests by user",
    ["user_id", "email"],
)

# Per-user totals from DB (stable gauges)
approved_leaves_by_user_total = Gauge(
    "approved_leaves_by_user_total",
    "Total approved requests per user from the database",
    ["user_id", "email"],
)
rejected_leaves_by_user_total = Gauge(
    "rejected_leaves_by_user_total",
    "Total rejected requests per user from the database",
    ["user_id", "email"],
)

# Histograms
db_query_latency = Histogram(
    "db_query_latency_seconds", "MySQL query latency"
)
request_processing_latency = Histogram(
    "request_processing_latency_seconds",
    "Request processing time per endpoint",
    ["endpoint", "method"]
)


# Failed registration attempts (duplicate email, etc.)
failed_registrations_total = Counter(
    "failed_registrations_total",
    "Total failed registration attempts"
)

# Authentication errors (invalid token, denied access)
auth_errors_total = Counter(
    "auth_errors_total",
    "Total authentication errors"
)

# SQL errors
db_query_errors_total = Counter(
    "db_query_errors_total",
    "Total SQL query errors"
)

# Active MySQL connections
db_connections_active = Gauge(
    "db_connections_active",
    "Number of active MySQL connections"
)


# HTTP requests by endpoint, method, and status
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"]
)

# Request duration per endpoint
http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["endpoint"],
    buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5]
)

# Failed Discord notifications
discord_webhook_failures_total = Counter(
    "discord_webhook_failures_total",
    "Total failed Discord notifications"
)
