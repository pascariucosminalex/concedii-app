import logging
import os
import sys
from time import monotonic

import requests

if __package__ in (None, ""):
    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
    if CURRENT_DIR not in sys.path:
        sys.path.insert(0, CURRENT_DIR)

    from monitoring import discord_webhook_failures_total
    from settings import get_bool_setting
else:
    from .monitoring import discord_webhook_failures_total
    from .settings import get_bool_setting


LOGGER = logging.getLogger(__name__)

UNIT_TESTING = os.environ.get("UNIT_TESTING") == "1"
_ENV_WEBHOOK = os.environ.get("DISCORD_WEBHOOK")
_OVERRIDE_WEBHOOK = None
_NOTIFICATIONS_MUTED = False
_LAST_REFRESH_MONO = 0.0
_REFRESH_INTERVAL_SECONDS = 0.0


def init_notifications(webhook_url: str | None):
    """Allow setting the webhook explicitly from code."""
    global _OVERRIDE_WEBHOOK
    _OVERRIDE_WEBHOOK = webhook_url


init_notificare = init_notifications


def _current_webhook() -> str | None:
    return _OVERRIDE_WEBHOOK or _ENV_WEBHOOK


def set_notifications_muted(muted: bool) -> None:
    """Control Discord notification delivery dynamically."""
    global _NOTIFICATIONS_MUTED, _LAST_REFRESH_MONO
    _NOTIFICATIONS_MUTED = bool(muted)
    _LAST_REFRESH_MONO = 0.0
    _refresh_notifications_state(force=True)


def notifications_muted() -> bool:
    _refresh_notifications_state()
    return _NOTIFICATIONS_MUTED


def _refresh_notifications_state(force: bool = False) -> None:
    global _NOTIFICATIONS_MUTED, _LAST_REFRESH_MONO

    if UNIT_TESTING:
        return

    now = monotonic()
    if not force and now - _LAST_REFRESH_MONO < _REFRESH_INTERVAL_SECONDS:
        return

    _LAST_REFRESH_MONO = now

    try:
        enabled = get_bool_setting("discord_notifications_enabled", True)
    except Exception as exc:  # pragma: no cover - defensive logging
        LOGGER.error("Could not refresh the Discord notification state: %s", exc)
        return

    _NOTIFICATIONS_MUTED = not enabled


def send_discord(msg: str, *, critical: bool = False):
    """Send a Discord notification using the configured webhook.

    When `critical` is True, the message is sent even if notifications are muted.
    This is used for critical flows such as password reset.
    """
    _refresh_notifications_state()
    webhook = _current_webhook()

    if _NOTIFICATIONS_MUTED and not critical:
        LOGGER.debug("Discord notifications are muted; skipping message")
        return

    if not webhook:
        if not UNIT_TESTING:
            LOGGER.warning("Discord webhook is not configured")
        return

    try:
        resp = requests.post(webhook, json={"content": msg}, timeout=5)
        if resp.status_code >= 400:
            discord_webhook_failures_total.inc()
            LOGGER.error("Discord webhook error: %s %s", resp.status_code, resp.text)
    except requests.RequestException as exc:
        discord_webhook_failures_total.inc()
        LOGGER.error("Discord webhook request failed: %s", exc)


def send_discord_link(title: str, url: str, *, critical: bool = False):
    """Send a clickable link to Discord.

    When `critical` is True, muting is bypassed.
    """
    content = f"{title}: {url}"
    return send_discord(content, critical=critical)


if not UNIT_TESTING and not _current_webhook():
    sys.stderr.write("❌ ERROR: Missing DISCORD_WEBHOOK environment variable\n")
    sys.exit(1)


__all__ = [
    "init_notifications",
    "init_notificare",
    "send_discord",
    "send_discord_link",
    "set_notifications_muted",
    "notifications_muted",
]
