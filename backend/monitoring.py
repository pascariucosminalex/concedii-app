from prometheus_flask_exporter import PrometheusMetrics
from prometheus_client import Counter, Gauge, Histogram

# ===========================
# Setup Prometheus Metrics
# ===========================
def setup_metrics(app):
    metrics = PrometheusMetrics(app)
    metrics.info("concedii_app", "Aplicatie concedii monitorizata", version="1.0.0")
    return metrics


# ===========================
# Metrici definite
# ===========================

# 🔢 Counters
leaves_submitted_total = Counter(
    "leaves_submitted_total", "Numar total cereri concedii trimise"
)
logins_success_total = Counter(
    "logins_success_total", "Numar total logari reusite"
)
logins_failed_total = Counter(
    "logins_failed_total", "Numar total logari esuate"
)
leaves_approved_total = Counter(
    "leaves_approved_total", "Numar total concedii aprobate"
)
leaves_rejected_total = Counter(
    "leaves_rejected_total", "Numar total concedii respinse"
)
# Evenimente pe utilizator (pentru ferestre de timp)
leaves_approved_events_total = Counter(
    "leaves_approved_events_total",
    "Evenimente de aprobare (counter) per utilizator",
    ["email"],
)
leaves_rejected_events_total = Counter(
    "leaves_rejected_events_total",
    "Evenimente de respingere (counter) per utilizator",
    ["email"],
)
approved_leaves_total_gauge = Gauge(
    "approved_leaves_total", "Numar total de cereri aprobate"
)
rejected_leaves_total_gauge = Gauge(
    "rejected_leaves_total", "Numar total de cereri respinse"
)

# 📊 Gauges
users_total = Gauge(
    "users_total", "Numar total de utilizatori inregistrati"
)
active_leaves = Gauge(
    "active_leaves", "Numar cereri de concedii aflate in pending"
)
pending_leaves_total = Gauge(
    "pending_leaves_total", "Numar total de cereri de concediu in pending"
)
pending_leaves_by_user = Gauge(
    "pending_leaves_by_user",
    "Numar cereri de concediu in pending pe utilizator",
    ["user_id", "email"],
)

# Per-user totals from DB (stable gauges)
approved_leaves_by_user_total = Gauge(
    "approved_leaves_by_user_total",
    "Numar total de cereri aprobate per utilizator (din DB)",
    ["user_id", "email"],
)
rejected_leaves_by_user_total = Gauge(
    "rejected_leaves_by_user_total",
    "Numar total de cereri respinse per utilizator (din DB)",
    ["user_id", "email"],
)

# ⏱️ Histograme
db_query_latency = Histogram(
    "db_query_latency_seconds", "Latenta interogarilor MySQL"
)
request_processing_latency = Histogram(
    "request_processing_latency_seconds",
    "Timp de procesare per endpoint",
    ["endpoint", "method"]
)


# Incercari de inregistrare esuate (email duplicat etc.)
failed_registrations_total = Counter(
    "failed_registrations_total",
    "Numar incercari de inregistrare esuate"
)

# Erori de autentificare (token invalid, acces respins)
auth_errors_total = Counter(
    "auth_errors_total",
    "Numar erori de autentificare"
)

# Erori SQL
db_query_errors_total = Counter(
    "db_query_errors_total",
    "Numar erori SQL la interogari"
)

# Conexiuni active la MySQL
db_connections_active = Gauge(
    "db_connections_active",
    "Numar conexiuni active la MySQL"
)


# Cate requesturi primesti pe endpoint/metoda/status
http_requests_total = Counter(
    "http_requests_total",
    "Numar request-uri HTTP",
    ["method", "endpoint", "status"]
)

# Durata requesturilor pe endpoint
http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "Durata requesturilor HTTP (secunde)",
    ["endpoint"],
    buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5]
)

# Notificari Discord esuate
discord_webhook_failures_total = Counter(
    "discord_webhook_failures_total",
    "Numar notificari Discord esuate"
)
