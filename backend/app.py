from flask import Flask, request, jsonify, Blueprint
from flask_bcrypt import Bcrypt
from mysql.connector import errors as mysql_errors
import os
import sys
from datetime import datetime
from time import time
import secrets
from datetime import timedelta

if __package__ in (None, ""):
    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
    if CURRENT_DIR not in sys.path:
        sys.path.insert(0, CURRENT_DIR)

    from database import get_conn, init_db, update_gauges, start_metrics_refresher
    from notifications import send_discord, send_discord_link, set_notifications_muted, notifications_muted
    from monitoring import (
        setup_metrics,
        leaves_submitted_total,
        logins_success_total,
        logins_failed_total,
        leaves_approved_total,
        leaves_rejected_total,
        failed_registrations_total,
        auth_errors_total,
        http_requests_total,
        http_request_duration_seconds,
    )
    from leave_catalog import LEAVE_REASON_CATALOG
    from leave_allowances import ensure_allowances_for_user, fetch_allowances, update_allowance, summarize_allowances_rows
    from settings import get_bool_setting, set_bool_setting
else:
    from .database import get_conn, init_db, update_gauges, start_metrics_refresher
    from .notifications import send_discord, send_discord_link, set_notifications_muted, notifications_muted
    from .monitoring import (
        setup_metrics,
        leaves_submitted_total,
        logins_success_total,
        logins_failed_total,
        leaves_approved_total,
        leaves_rejected_total,
        failed_registrations_total,
        auth_errors_total,
        http_requests_total,
        http_request_duration_seconds,
    )
    from .leave_catalog import LEAVE_REASON_CATALOG
    from .leave_allowances import ensure_allowances_for_user, fetch_allowances, update_allowance, summarize_allowances_rows
    from .settings import get_bool_setting, set_bool_setting

# ---------------------------
# Constants
# ---------------------------
DEPARTMENTS = [
    "Human Resources",
    "Finance",
    "Information Technology",
    "Marketing",
    "Sales",
    "Operations",
    "Customer Support",
    "Legal",
    "Procurement",
    "Research & Development",
]

DISCORD_NOTIFICATIONS_SETTING = "discord_notifications_enabled"


def _coerce_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"0", "false", "no", "off", ""}:
            return False
        if lowered in {"1", "true", "yes", "on"}:
            return True
    return bool(value)

# ---------------------------
# Config & app bootstrap
# ---------------------------
app = Flask(__name__)
bcrypt = Bcrypt(app)

# Mount API under /api using a Blueprint so the external path stays stable
api = Blueprint('api', __name__)

# Initialize Prometheus metrics only on the primary metrics pod
METRICS_PRIMARY = os.getenv("METRICS_PRIMARY", "false").strip().lower() in {"1", "true", "yes", "on"}
metrics = None
if METRICS_PRIMARY:
    metrics = setup_metrics(app)

# ---------------------------
# HTTP metrics middleware
# ---------------------------
if METRICS_PRIMARY:
    @app.before_request
    def start_timer():
        request._start_time = time()

    @app.after_request
    def record_metrics(response):
        if hasattr(request, "_start_time"):
            duration = time() - request._start_time
            http_request_duration_seconds.labels(endpoint=request.path).observe(duration)

        http_requests_total.labels(
            method=request.method,
            endpoint=request.path,
            status=response.status_code
        ).inc()
        return response

# ---------------------------
# Initialize the database without blocking startup
# ---------------------------
if os.environ.get("UNIT_TESTING") != "1":
    # Run DB initialization in a background thread to avoid blocking startup
    import threading

    def _bootstrap():
        try:
            init_db(bcrypt)
            notifications_enabled = get_bool_setting(DISCORD_NOTIFICATIONS_SETTING, True)
            set_notifications_muted(not notifications_enabled)
        except Exception:
            # Keep startup resilient; log and continue
            try:
                import traceback, sys as _sys
                print("[bootstrap] init_db failed:\n" + traceback.format_exc(), file=_sys.stderr)
            except Exception:
                pass

    # Start metrics refresher only on primary metrics pod
    if METRICS_PRIMARY:
        try:
            start_metrics_refresher()
        except Exception:
            pass

    threading.Thread(target=_bootstrap, name="bootstrap-init", daemon=True).start()

# ---------------------------
# Endpoints
# ---------------------------
@api.post("/register")
def register():
    d = request.json
    if not d or not all(k in d for k in ["name", "email", "password", "department"]):
        failed_registrations_total.inc()
        return jsonify({"error": "Missing required fields"}), 400
    if d["department"] not in DEPARTMENTS:
        failed_registrations_total.inc()
        return jsonify({"error": "Invalid department"}), 400
    try:
        hashed = bcrypt.generate_password_hash(d["password"]).decode("utf-8")
        conn = get_conn()
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (name,email,password,department) VALUES (%s,%s,%s,%s)",
                (d["name"], d["email"].lower(), hashed, d["department"]))
            user_id = cur.lastrowid
        conn.commit()
        ensure_allowances_for_user(conn, user_id)
        allowances = fetch_allowances(conn, user_id)
        remaining_normal, remaining_special = summarize_allowances_rows(allowances)

        with conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET zile_normale=%s, zile_speciale=%s WHERE id=%s",
                (remaining_normal, remaining_special, user_id),
            )
        conn.commit()
        update_gauges(conn)
        conn.close()
        send_discord(
            f"👤 New user registered: {d['name']} ({d['email']})\n"
            f"🏢 Department: {d['department']}"
        )
        return jsonify({"msg": "User created!"})
    except mysql_errors.IntegrityError:
        failed_registrations_total.inc()
        return jsonify({"error": "Email already exists"}), 409

@api.post("/login")
def login():
    d = request.json
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM users WHERE email=%s", (d["email"].lower(),))
    user = cur.fetchone()
    conn.close()
    if user and bcrypt.check_password_hash(user["password"], d["password"]):
        logins_success_total.inc()
        send_discord(f"✅ Successful login: {user['email']}")
        return jsonify({
            "msg": "ok",
            "user_id": user["id"],
            "name": user["name"],
            "department": user.get("department", "General"),
            "admin": bool(user["admin"]),
            "normal_days": user["zile_normale"],
            "special_days": user["zile_speciale"]
        })
    else:
        logins_failed_total.inc()
        auth_errors_total.inc()
        send_discord(f"❌ Failed login for {d.get('email', '?')}")
        return jsonify({"error": "Invalid credentials"}), 401


@api.post("/password/reset/request")
def password_reset_request():
    d = request.get_json(silent=True) or {}
    email = (d.get("email") or "").strip().lower()
    if not email:
        return jsonify({"error": "Email is required"}), 400

    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT id, email, name FROM users WHERE email=%s", (email,))
    user = cur.fetchone()

    # Always behave as if OK to avoid user enumeration
    token = secrets.token_hex(32)
    expires = datetime.utcnow() + timedelta(hours=1)
    reset_link = None
    if user:
        with conn.cursor() as c2:
            c2.execute(
                """
                INSERT INTO password_resets(token, user_id, expires_at, used)
                VALUES(%s,%s,%s,0)
                """,
                (token, user["id"], expires),
            )
        conn.commit()

        base_url = os.getenv("FRONTEND_BASE_URL") or os.getenv("PUBLIC_BASE_URL") or request.host_url.rstrip("/")
        reset_link = f"{base_url.rstrip('/')}/reset.html?token={token}"
        # Critical delivery: always send the link even if notifications are muted.
        send_discord_link("🔐 Password reset", reset_link, critical=True)

    conn.close()
    # Optionally return the link in the response when explicitly allowed by env.
    include_link = os.getenv("ALLOW_RESET_LINK_IN_RESPONSE", "0").strip().lower() in {"1","true","yes","on"}
    body = {"msg": "If the email exists, a reset link has been sent"}
    if include_link and reset_link:
        body["reset_link"] = reset_link
    return jsonify(body)


@api.post("/password/reset/confirm")
def password_reset_confirm():
    d = request.get_json(silent=True) or {}
    token = (d.get("token") or "").strip()
    new_password = d.get("password")
    if not token or not new_password:
        return jsonify({"error": "Missing token or password"}), 400

    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT user_id, expires_at, used FROM password_resets WHERE token=%s",
        (token,),
    )
    row = cur.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Invalid token"}), 400
    if row["used"]:
        conn.close()
        return jsonify({"error": "Token already used"}), 400
    if datetime.utcnow() > row["expires_at"]:
        conn.close()
        return jsonify({"error": "Token expired"}), 400

    hashed = bcrypt.generate_password_hash(new_password).decode("utf-8")
    with conn.cursor() as c2:
        c2.execute("UPDATE users SET password=%s WHERE id=%s", (hashed, row["user_id"]))
        c2.execute("UPDATE password_resets SET used=1 WHERE token=%s", (token,))
    conn.commit()
    conn.close()
    send_discord("✅ Password reset completed successfully")
    return jsonify({"msg": "Password updated"})

@api.post("/leave")
def new_leave():
    d = request.json
    if not d or not all(key in d for key in ["user_id", "start", "end", "reason"]):
        return jsonify({"error": "Incomplete leave request data"}), 400

    reason = d["reason"]
    reason_meta = LEAVE_REASON_CATALOG.get(reason)
    if not reason_meta:
        return jsonify({"error": "Invalid leave reason"}), 400

    leave_type = d.get("type") or reason_meta["type"]
    leave_type = leave_type.lower()

    if leave_type not in ("normal", "special"):
        return jsonify({"error": "Invalid leave type"}), 400

    start = datetime.strptime(d["start"], "%Y-%m-%d").date()
    end = datetime.strptime(d["end"], "%Y-%m-%d").date()
    days = (end - start).days + 1

    if days <= 0:
        return jsonify({"error": "Invalid leave date range"}), 400

    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT id, name, email, department FROM users WHERE id=%s", (d["user_id"],))
    user = cur.fetchone()

    if not user:
        conn.close()
        return jsonify({"error": "User not found"}), 404

    ensure_allowances_for_user(conn, user["id"])

    cur.close()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT total_days, remaining_days FROM leave_allowances WHERE user_id=%s AND reason=%s",
        (user["id"], reason),
    )
    allowance = cur.fetchone()

    remaining = allowance["remaining_days"] if allowance else None
    if remaining is not None and days > remaining:
        conn.close()
        return jsonify({"error": f"You need {days - remaining} more days for {reason}."}), 400

    cur.execute(
        "INSERT INTO leaves (user_id,start,end,type,reason,days) VALUES (%s,%s,%s,%s,%s,%s)",
        (user["id"], start, end, leave_type, reason, days),
    )
    conn.commit()
    leaves_submitted_total.inc()
    update_gauges(conn)
    conn.close()

    send_discord(
        f"📢 New leave request\n"
        f"👤 {user['name']} ({user['email']})\n"
        f"🏢 Department: {user.get('department', 'General')}\n"
        f"📅 {start} → {end}\n"
        f"🕒 Type: {leave_type}, Days: {days}\n"
        f"📌 Reason: {reason}"
    )

    return jsonify({"msg": "Request submitted!"})

@api.get("/leaves/<int:user_id>")
def my_leaves(user_id):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    # Return user's leaves with pending first, then the rest, newest first
    cur.execute(
        """
        SELECT * FROM leaves
        WHERE user_id=%s
        ORDER BY (LOWER(status)='pending') DESC, id DESC
        """,
        (user_id,)
    )
    rows = cur.fetchall()
    conn.close()
    return jsonify(rows or [])

@api.get("/balance/<int:user_id>")
def balance(user_id):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT id FROM users WHERE id=%s", (user_id,))
    user_exists = cur.fetchone()
    if not user_exists:
        conn.close()
        return jsonify({"error": "User not found"}), 404

    ensure_allowances_for_user(conn, user_id)
    rows = fetch_allowances(conn, user_id)
    conn.close()

    allowances = {}
    for row in rows:
        allowances[row["reason"]] = {
            "total": row["total_days"],
            "remaining": row["remaining_days"],
        }

    normal_remaining, special_remaining = summarize_allowances_rows(rows)

    return jsonify({
        "normal_days": normal_remaining,
        "special_days": special_remaining,
        "allowances": allowances,
    })


# ---------------------------
# Admin endpoints
# ---------------------------
@api.get("/admin/notifications/discord")
def get_discord_notifications_state():
    enabled = get_bool_setting(DISCORD_NOTIFICATIONS_SETTING, True)
    set_notifications_muted(not enabled)
    return jsonify({"enabled": enabled})


@api.post("/admin/notifications/discord")
def set_discord_notifications_state():
    data = request.get_json(silent=True) or {}
    if "enabled" not in data:
        return jsonify({"error": "The 'enabled' parameter is required"}), 400

    enabled = _coerce_bool(data["enabled"])
    set_bool_setting(DISCORD_NOTIFICATIONS_SETTING, enabled)
    set_notifications_muted(not enabled)

    return jsonify({"enabled": enabled})


@api.get("/admin/leaves")
def admin_leaves_compat():
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT l.id, u.name, u.email, u.department, l.start, l.end, l.type, l.reason, l.days, l.status
        FROM leaves l
        JOIN users u ON u.id = l.user_id
        WHERE LOWER(l.status) = 'pending'
        ORDER BY l.id DESC
    """)
    rows = cur.fetchall()
    conn.close()
    return jsonify(rows or [])

@api.get("/admin/leaves/all")
def all_leaves():
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT l.id, u.name, u.email, u.department, l.start, l.end, l.type, l.reason, l.days, l.status
        FROM leaves l
        JOIN users u ON u.id = l.user_id
        ORDER BY l.id DESC
    """)
    rows = cur.fetchall()
    conn.close()
    return jsonify(rows or [])

def _process_leave_action(conn, leave, action):
    """Apply an approval/rejection to a leave request and return the status message."""
    action = action.lower()

    if action not in {"approved", "rejected"}:
        raise ValueError("Invalid action")

    if leave["status"] == action:
        return None

    if action == "approved":
        ensure_allowances_for_user(conn, leave["user_id"])
        update_allowance(conn, leave["user_id"], leave.get("reason", "Annual leave"), leave["days"])
        allowances = fetch_allowances(conn, leave["user_id"])
        remaining_normal, remaining_special = summarize_allowances_rows(allowances)

        with conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET zile_normale=%s, zile_speciale=%s WHERE id=%s",
                (remaining_normal, remaining_special, leave["user_id"]),
            )
        leave["zile_normale"] = remaining_normal
        leave["zile_speciale"] = remaining_special
        leaves_approved_total.inc()
        # event counter per email for 24h windows
        try:
            from monitoring import leaves_approved_events_total
            if leave.get("email"):
                leaves_approved_events_total.labels(email=leave["email"]).inc()
        except Exception:
            pass
        status_msg = "✅ APPROVED"
    else:
        leaves_rejected_total.inc()
        try:
            from monitoring import leaves_rejected_events_total
            if leave.get("email"):
                leaves_rejected_events_total.labels(email=leave["email"]).inc()
        except Exception:
            pass
        status_msg = "❌ REJECTED"

    with conn.cursor() as cur:
        cur.execute("UPDATE leaves SET status=%s WHERE id=%s", (action, leave["id"]))

    leave["status"] = action
    return status_msg


def _send_leave_discord(status_msg, leave):
    send_discord(
        f"{status_msg}\n"
        f"👤 {leave['name']} ({leave['email']})\n"
        f"🏢 Department: {leave.get('department', 'General')}\n"
        f"📅 {leave['start']} → {leave['end']}\n"
        f"🕒 Type: {leave['type']}, Days: {leave['days']}\n"
        f"📌 Reason: {leave.get('reason', 'n/a')}"
    )


@api.post("/admin/leaves/<int:leave_id>/<action>")
def update_leave(leave_id, action):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT l.id, l.user_id, l.days, l.type, l.reason, l.start, l.end, l.status,
               u.name, u.email, u.department, u.zile_normale, u.zile_speciale
        FROM leaves l JOIN users u ON u.id=l.user_id
        WHERE l.id=%s
    """, (leave_id,))
    leave = cur.fetchone()

    if not leave:
        conn.close()
        return jsonify({"error": "Leave request not found"}), 404

    try:
        status_msg = _process_leave_action(conn, leave, action)
    except ValueError as exc:
        conn.close()
        return jsonify({"error": str(exc)}), 400

    conn.commit()
    update_gauges(conn)
    conn.close()

    if status_msg:
        _send_leave_discord(status_msg, leave)

    return jsonify({
        "msg": f"Leave {leave_id} {action.lower()}",
        "normal_days": leave.get("zile_normale"),
        "special_days": leave.get("zile_speciale")
    })


@api.post("/admin/leaves/bulk")
def bulk_update_leaves():
    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "").lower()

    if action not in {"approved", "rejected"}:
        return jsonify({"error": "Invalid action"}), 400

    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT l.id, l.user_id, l.days, l.type, l.reason, l.start, l.end, l.status,
               u.name, u.email, u.department, u.zile_normale, u.zile_speciale
        FROM leaves l JOIN users u ON u.id=l.user_id
        WHERE LOWER(l.status) = 'pending'
        ORDER BY l.id ASC
    """)
    leaves = cur.fetchall()

    if not leaves:
        conn.close()
        return jsonify({"processed": 0, "msg": "There are no pending requests"})

    processed = 0
    notifications = []
    for leave in leaves:
        status_msg = _process_leave_action(conn, leave, action)
        if not status_msg:
            continue
        processed += 1
        notifications.append((status_msg, leave))

    if processed:
        conn.commit()
        update_gauges(conn)
        for status_msg, leave in notifications:
            _send_leave_discord(status_msg, leave)
    conn.close()

    return jsonify({"processed": processed, "msg": f"{processed} requests marked as {action}"})

# ---------------------------
# Healthcheck endpoint
# ---------------------------
@api.get("/healthz")
def healthz():
    return jsonify({"status": "ok"}), 200

# ---------------------------
# Main
# ---------------------------
if __name__ == "__main__":
    debug_enabled = os.getenv("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=debug_enabled)

# Register blueprint at /api for all environments (also when imported by WSGI)
app.register_blueprint(api, url_prefix="/api")
