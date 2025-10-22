"""Helpers for managing user leave allowances."""
from __future__ import annotations

from typing import Optional

#from mysql.connector import errors as mysql_errors

try:  # pragma: no cover - import resolution helper
    from .leave_catalog import LEAVE_REASON_CATALOG
except ImportError:  # When running as a top-level module
    from leave_catalog import LEAVE_REASON_CATALOG


def _default_allocation(reason: str) -> Optional[int]:
    meta = LEAVE_REASON_CATALOG.get(reason, {})
    return meta.get("default_allocation")


def ensure_allowances_for_user(conn, user_id: int) -> None:
    """Ensure allowance rows exist for the user, back-filling remaining days."""
    with conn.cursor(dictionary=True) as cur:
        for reason, meta in LEAVE_REASON_CATALOG.items():
            cur.execute(
                "SELECT total_days, remaining_days FROM leave_allowances WHERE user_id=%s AND reason=%s",
                (user_id, reason),
            )
            row = cur.fetchone()
            if row:
                # If total_days changed (e.g., catalog update), refresh but keep remaining if already lower
                total = _default_allocation(reason)
                if total is not None and row["total_days"] != total:
                    remaining = row["remaining_days"]
                    if remaining is None:
                        remaining = total
                    else:
                        remaining = min(remaining, total)
                    cur.execute(
                        "UPDATE leave_allowances SET total_days=%s, remaining_days=%s WHERE user_id=%s AND reason=%s",
                        (total, remaining, user_id, reason),
                    )
                continue

            total = _default_allocation(reason)
            if total is None:
                remaining = None
            else:
                cur.execute(
                    """
                    SELECT COALESCE(SUM(days), 0) AS used
                    FROM leaves
                    WHERE user_id=%s AND reason=%s AND status='approved'
                    """,
                    (user_id, reason),
                )
                used = cur.fetchone()["used"]
                remaining = max(total - used, 0)

            cur.execute(
                """
                INSERT INTO leave_allowances (user_id, reason, total_days, remaining_days)
                VALUES (%s, %s, %s, %s)
                """,
                (user_id, reason, total, remaining),
            )

    conn.commit()


def update_allowance(conn, user_id: int, reason: str, delta_days: int) -> None:
    """Apply a delta (negative when approving leave) to the allowance."""
    with conn.cursor() as cur:
        total = _default_allocation(reason)
        if total is None:
            # Unlimited allowance – nothing to update
            return

        cur.execute(
            """
            UPDATE leave_allowances
            SET remaining_days = GREATEST(remaining_days - %s, 0)
            WHERE user_id=%s AND reason=%s AND remaining_days IS NOT NULL
            """,
            (delta_days, user_id, reason),
        )
    conn.commit()


def fetch_allowances(conn, user_id: int):
    with conn.cursor(dictionary=True) as cur:
        cur.execute(
            "SELECT reason, total_days, remaining_days FROM leave_allowances WHERE user_id=%s",
            (user_id,),
        )
        return cur.fetchall()


def summarize_allowances_rows(rows):
    remaining_normal = 0
    remaining_special = 0
    for row in rows:
        reason = row["reason"]
        remaining = row["remaining_days"] or 0
        meta = LEAVE_REASON_CATALOG.get(reason, {})
        if meta.get("type") == "normal" and reason == "Concediu de odihnă":
            remaining_normal = remaining
        elif meta.get("type") == "special":
            remaining_special += remaining
    return remaining_normal, remaining_special
