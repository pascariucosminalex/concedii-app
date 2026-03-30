import logging
import os
from typing import Optional

from mysql.connector import errors as mysql_errors

if __package__ in (None, ""):
    from database import get_conn
else:
    from .database import get_conn

LOGGER = logging.getLogger(__name__)
UNIT_TESTING = os.environ.get("UNIT_TESTING") == "1"
_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


def get_setting(name: str, default: Optional[str] = None) -> Optional[str]:
    if UNIT_TESTING:
        return default
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT value FROM app_settings WHERE name=%s", (name,))
            row = cur.fetchone()
            if row:
                return row[0]
    except mysql_errors.Error as exc:
        LOGGER.error("Could not read setting %s: %s", name, exc)
    finally:
        conn.close()
    return default


def set_setting(name: str, value: str) -> None:
    if UNIT_TESTING:
        LOGGER.debug("Ignoring setting %s in UNIT_TESTING mode", name)
        return
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO app_settings (name, value) VALUES (%s, %s) "
                "ON DUPLICATE KEY UPDATE value=VALUES(value)",
                (name, value),
            )
        conn.commit()
    except mysql_errors.Error as exc:
        LOGGER.error("Could not save setting %s: %s", name, exc)
        conn.rollback()
        raise
    finally:
        conn.close()


def get_bool_setting(name: str, default: bool = False) -> bool:
    raw = get_setting(name)
    if raw is None:
        return default
    lowered = raw.strip().lower()
    if lowered in _TRUE_VALUES:
        return True
    if lowered in _FALSE_VALUES:
        return False
    return default


def set_bool_setting(name: str, value: bool) -> None:
    set_setting(name, "1" if value else "0")


__all__ = [
    "get_setting",
    "set_setting",
    "get_bool_setting",
    "set_bool_setting",
]
