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


def init_notificare(webhook_url: str | None):
    """Permite setarea explicită a webhook-ului din cod."""
    global _OVERRIDE_WEBHOOK
    _OVERRIDE_WEBHOOK = webhook_url


def _current_webhook() -> str | None:
    return _OVERRIDE_WEBHOOK or _ENV_WEBHOOK


def set_notifications_muted(muted: bool) -> None:
    """Controlează livrarea notificărilor Discord dinamic."""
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
        LOGGER.error("Nu pot actualiza statusul notificărilor Discord: %s", exc)
        return

    _NOTIFICATIONS_MUTED = not enabled


def send_discord(msg: str, *, critical: bool = False):
    """Trimite notificare pe Discord folosind webhook-ul configurat.

    Dacă `critical` este True, mesajul se trimite chiar dacă notificările
    sunt dezactivate (muted). Folosit pentru fluxuri critice precum resetarea parolei.
    """
    _refresh_notifications_state()
    webhook = _current_webhook()

    if _NOTIFICATIONS_MUTED and not critical:
        LOGGER.debug("Discord notifications muted – mesaj ignorat")
        return

    if not webhook:
        if not UNIT_TESTING:
            LOGGER.warning("Discord webhook nu este configurat")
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
    """Trimite un mesaj cu link clicabil către Discord.

    Dacă `critical` este True, ocolește muting-ul notificărilor.
    """
    content = f"{title}: {url}"
    return send_discord(content, critical=critical)


if not UNIT_TESTING and not _current_webhook():
    sys.stderr.write("❌ ERROR: Lipsește variabila de mediu DISCORD_WEBHOOK\n")
    sys.exit(1)


__all__ = [
    "init_notificare",
    "send_discord",
    "send_discord_link",
    "set_notifications_muted",
    "notifications_muted",
]
