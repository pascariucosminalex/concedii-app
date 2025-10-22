import os
import sys
import threading
import time
from typing import Optional
from mysql.connector import pooling, errors as mysql_errors

# -------------------------------------------------------
#  Importuri interne
# -------------------------------------------------------
if __package__ in (None, ""):
    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
    if CURRENT_DIR not in sys.path:
        sys.path.insert(0, CURRENT_DIR)

    from monitoring import (
        db_connections_active,
        db_query_errors_total,
        db_query_latency,
        users_total,
        active_leaves,
        pending_leaves_total,
        pending_leaves_by_user,
        approved_leaves_total_gauge,
        rejected_leaves_total_gauge,
    )
    from leave_allowances import (
        ensure_allowances_for_user,
        fetch_allowances,
        summarize_allowances_rows,
    )
else:
    from .monitoring import (
        db_connections_active,
        db_query_errors_total,
        db_query_latency,
        users_total,
        active_leaves,
        pending_leaves_total,
        pending_leaves_by_user,
        approved_leaves_total_gauge,
        rejected_leaves_total_gauge,
    )
    from .leave_allowances import (
        ensure_allowances_for_user,
        fetch_allowances,
        summarize_allowances_rows,
    )

# -------------------------------------------------------
#  Config MySQL
# -------------------------------------------------------
MYSQL_HOST = os.getenv("MYSQL_HOST")
MYSQL_USER = os.getenv("MYSQL_USER")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "concedii")
UNIT_TESTING = os.getenv("UNIT_TESTING") == "1"

if not UNIT_TESTING and not all([MYSQL_HOST, MYSQL_USER, MYSQL_PASSWORD]):
    sys.stderr.write(
        "❌ ERROR: Lipsesc variabile obligatorii de mediu (MYSQL_*)\n"
    )
    sys.exit(1)

if UNIT_TESTING:
    MYSQL_HOST = MYSQL_HOST or "mock"
    MYSQL_USER = MYSQL_USER or "mock"
    MYSQL_PASSWORD = MYSQL_PASSWORD or "mock"

# -------------------------------------------------------
#  Metrics primary flag
# -------------------------------------------------------
IS_METRICS_PRIMARY = os.getenv("METRICS_PRIMARY", "false").strip().lower() in {
    "1", "true", "yes", "on"
}

# -------------------------------------------------------
#  Pool de conexiuni MySQL
# -------------------------------------------------------
try:
    DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "4"))
except (TypeError, ValueError):
    DB_POOL_SIZE = 4

cnx_pool = (
    None
    if UNIT_TESTING
    else pooling.MySQLConnectionPool(
        pool_name="concedii_pool",
        pool_size=max(1, DB_POOL_SIZE),
        pool_reset_session=True,
        host=MYSQL_HOST,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        database=None,
        autocommit=False,
    )
)

# -------------------------------------------------------
#  Helpers
# -------------------------------------------------------
def get_conn(select_db: bool = True):
    """Returnează o conexiune MySQL din pool."""
    if UNIT_TESTING:
        raise RuntimeError("Conexiunile la DB sunt dezactivate în modul de test.")

    conn = cnx_pool.get_connection()
    db_connections_active.set(cnx_pool._cnx_queue.qsize())

    if select_db:
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{MYSQL_DATABASE}`")
            cur.execute(f"USE `{MYSQL_DATABASE}`")

    return conn


def update_gauges(conn):
    """Actualizează metricile Prometheus legate de utilizatori și concedii."""
    with conn.cursor() as cur:
        try:
            # Total utilizatori
            cur.execute("SELECT COUNT(*) FROM users")
            users_total.set(cur.fetchone()[0])

            # Pending leaves
            cur.execute("SELECT COUNT(*) FROM leaves WHERE status='pending'")
            pending_total = cur.fetchone()[0]
            active_leaves.set(pending_total)
            pending_leaves_total.set(pending_total)

            # Approved / Rejected
            cur.execute("SELECT COUNT(*) FROM leaves WHERE status='approved'")
            approved_leaves_total_gauge.set(cur.fetchone()[0])
            cur.execute("SELECT COUNT(*) FROM leaves WHERE status='rejected'")
            rejected_leaves_total_gauge.set(cur.fetchone()[0])

            # Pending by user
            if hasattr(pending_leaves_by_user, "clear"):
                pending_leaves_by_user.clear()
            else:  # fallback pentru versiuni mai vechi de prometheus_client
                pending_leaves_by_user._metrics.clear()

            cur.execute(
                """
                SELECT u.id, u.email, COUNT(*)
                FROM leaves l
                JOIN users u ON u.id = l.user_id
                WHERE l.status='pending'
                GROUP BY u.id, u.email
                """
            )
            for user_id, email, pending_count in cur.fetchall() or []:
                pending_leaves_by_user.labels(
                    user_id=str(user_id), email=email or ""
                ).set(pending_count)

        except mysql_errors.Error:
            db_query_errors_total.inc()


def init_db(bcrypt_instance):
    """Inițializează structura bazei de date și utilizatorul admin."""
    if UNIT_TESTING:
        return

    conn = get_conn(select_db=False)
    try:
        with db_query_latency.time():
            with conn.cursor() as cur:
                cur.execute(f"CREATE DATABASE IF NOT EXISTS `{MYSQL_DATABASE}`")
                cur.execute(f"USE `{MYSQL_DATABASE}`")

                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        name VARCHAR(100) NOT NULL,
                        email VARCHAR(100) NOT NULL UNIQUE,
                        password VARCHAR(128) NOT NULL,
                        department VARCHAR(100) NOT NULL DEFAULT 'General',
                        zile_normale INT NOT NULL DEFAULT 21,
                        zile_speciale INT NOT NULL DEFAULT 3,
                        admin BOOLEAN NOT NULL DEFAULT FALSE
                    )
                    """
                )

                cur.execute("SHOW COLUMNS FROM users LIKE 'department'")
                if cur.fetchone() is None:
                    cur.execute(
                        """
                        ALTER TABLE users
                        ADD COLUMN department VARCHAR(100)
                        NOT NULL DEFAULT 'General' AFTER email
                        """
                    )

                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS leaves (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        user_id INT NOT NULL,
                        start DATE NOT NULL,
                        end DATE NOT NULL,
                        type VARCHAR(20) NOT NULL,
                        reason VARCHAR(100)
                            NOT NULL DEFAULT 'Concediu de odihnă',
                        days INT NOT NULL,
                        status VARCHAR(20) NOT NULL DEFAULT 'pending',
                        FOREIGN KEY (user_id)
                            REFERENCES users(id) ON DELETE CASCADE,
                        INDEX(status)
                    )
                    """
                )

                cur.execute("SHOW COLUMNS FROM leaves LIKE 'reason'")
                if cur.fetchone() is None:
                    cur.execute(
                        """
                        ALTER TABLE leaves
                        ADD COLUMN reason VARCHAR(100)
                        NOT NULL DEFAULT 'Concediu de odihnă' AFTER type
                        """
                    )

                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS leave_allowances (
                        user_id INT NOT NULL,
                        reason VARCHAR(100) NOT NULL,
                        total_days INT NULL,
                        remaining_days INT NULL,
                        PRIMARY KEY (user_id, reason),
                        FOREIGN KEY (user_id)
                            REFERENCES users(id) ON DELETE CASCADE
                    )
                    """
                )

                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS app_settings (
                        name VARCHAR(100) PRIMARY KEY,
                        value VARCHAR(255) NOT NULL
                    )
                    """
                )

                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS password_resets (
                        token VARCHAR(64) PRIMARY KEY,
                        user_id INT NOT NULL,
                        expires_at DATETIME NOT NULL,
                        used BOOLEAN NOT NULL DEFAULT FALSE,
                        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                        INDEX(user_id),
                        INDEX(expires_at)
                    )
                    """
                )

                cur.execute(
                    """
                    INSERT INTO app_settings (name, value)
                    VALUES (%s, %s)
                    ON DUPLICATE KEY UPDATE value=value
                    """,
                    ("discord_notifications_enabled", "1"),
                )

                cur.execute("SELECT id FROM users WHERE email=%s", ("admin",))
                if cur.fetchone() is None:
                    hashed_admin = (
                        bcrypt_instance.generate_password_hash("Cosmin123")
                        .decode("utf-8")
                    )
                    cur.execute(
                        """
                        INSERT INTO users
                        (name, email, password, department, admin)
                        VALUES (%s,%s,%s,%s,%s)
                        """,
                        ("Administrator", "admin", hashed_admin, "Management", True),
                    )

        conn.commit()

        # Actualizează allowance-uri pentru toți utilizatorii
        if not UNIT_TESTING:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM users")
                user_ids = [row[0] for row in cur.fetchall()]

            for user_id in user_ids:
                ensure_allowances_for_user(conn, user_id)
                allowances = fetch_allowances(conn, user_id)
                rem_norm, rem_spec = summarize_allowances_rows(allowances)
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE users
                        SET zile_normale=%s, zile_speciale=%s
                        WHERE id=%s
                        """,
                        (rem_norm, rem_spec, user_id),
                    )
                conn.commit()

        update_gauges(conn)

    except mysql_errors.Error:
        db_query_errors_total.inc()
    finally:
        conn.close()


_refresh_thread = None


def start_metrics_refresher(interval_seconds: Optional[int] = None) -> None:
    """Rulează un thread care actualizează periodic metricile DB."""
    global _refresh_thread

    if UNIT_TESTING or not IS_METRICS_PRIMARY:
        return

    if _refresh_thread and _refresh_thread.is_alive():
        return

    interval = interval_seconds or int(os.getenv("METRICS_REFRESH_INTERVAL", "30"))
    interval = max(5, interval)

    def _loop():
        while True:
            try:
                conn = get_conn()
                try:
                    update_gauges(conn)
                finally:
                    conn.close()
            except Exception:
                pass
            time.sleep(interval)

    _refresh_thread = threading.Thread(
        target=_loop, name="metrics-refresher", daemon=True
    )
    _refresh_thread.start()


__all__ = [
    "get_conn",
    "init_db",
    "update_gauges",
    "start_metrics_refresher",
    "MYSQL_DATABASE",
]
