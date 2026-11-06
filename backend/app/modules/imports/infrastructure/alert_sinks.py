"""Kanały alertów importu (BK-806): log strukturalny i opcjonalny webhook — bez sekretów w logach.

Adres webhooka bywa sekretem (token w ścieżce lub zapytaniu), więc w logach pojawia się wyłącznie host; błąd wysyłki loguje typ
wyjątku, nigdy URL ani treść odpowiedzi. Awaria kanału nie przerywa harmonogramu (``dispatch_alerts`` ją połyka).
"""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

import httpx

from app.modules.imports.application.scheduler import AlertMessage, AlertSink

logger = logging.getLogger("app.imports.alerts")


class _DropSecretUrl(logging.Filter):
    """Odrzuca wpisy innych bibliotek (httpx loguje pełny adres żądania na INFO), które zawierają adres webhooka."""

    def __init__(self, secret: str) -> None:
        super().__init__()
        self._secret = secret

    def filter(self, record: logging.LogRecord) -> bool:
        return self._secret not in record.getMessage()


def redact_url(url: str) -> str:
    """``https://host`` bez ścieżki, zapytania i danych logowania — jedyna forma dopuszczona w logach."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.hostname or 'unknown'}" if parts.scheme else "<invalid-url>"


class LogAlertSink:
    def emit(self, message: AlertMessage) -> None:
        logger.warning("ALERT %s kind=%s state=%s value=%s", message.key, message.kind, message.state, dict(message.value))


class WebhookAlertSink:
    def __init__(self, url: str, *, client: httpx.Client | None = None, timeout_seconds: float = 5.0) -> None:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("Webhook alertów wymaga adresu https.")
        self._url = url
        self._host = redact_url(url)
        self._client = client or httpx.Client(timeout=timeout_seconds, follow_redirects=False)
        for name in ("httpx", "httpcore"):
            logging.getLogger(name).addFilter(_DropSecretUrl(url))

    def emit(self, message: AlertMessage) -> None:
        body = {
            "key": message.key, "kind": message.kind, "state": message.state, "summary": message.summary,
            "value": dict(message.value), "at": message.at.isoformat(),
        }
        try:
            response = self._client.post(self._url, json=body)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Webhook alertów %s nie przyjął alertu (%s)", self._host, type(exc).__name__)
            raise


def build_alert_sinks(webhook_url: str = "") -> list[AlertSink]:
    sinks: list[AlertSink] = [LogAlertSink()]
    if webhook_url.strip():
        sinks.append(WebhookAlertSink(webhook_url.strip()))
    return sinks
