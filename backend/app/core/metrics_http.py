"""Middleware metryk HTTP (#341): licznik i czas żądań per szablon trasy, metoda i klasa statusu.

Czysty ASGI (jak ``RequestIdMiddleware``): nie opakowuje wyjątków ani strumieni. Wyjątek, który uciekł z aplikacji (dalej
obsłuży go ``ServerErrorMiddleware`` jako 500), jest liczony jako ``5xx``. Etykieta trasy to szablon (``/analyze/{analysis_id}``),
a nie ścieżka z żądania, więc kardynalność jest ograniczona; żądanie bez dopasowanej trasy ma etykietę ``unmatched``.
"""

from __future__ import annotations

import time
from typing import Final

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core import metrics

UNMATCHED_ROUTE: Final[str] = "unmatched"
#: Trasa samego eksportu metryk nie jest liczona (scrape co kilka sekund zaśmiecałby wykresy).
_SKIPPED_ROUTES: Final[frozenset[str]] = frozenset({"/metrics"})


def _route_template(scope: Scope) -> str:
    route = scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) else UNMATCHED_ROUTE


class MetricsMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status_code = 500

        async def send_and_capture(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, send_and_capture)
        finally:
            route = _route_template(scope)
            if route not in _SKIPPED_ROUTES:
                metrics.observe_http(scope.get("method", "GET"), route, status_code, time.perf_counter() - started)
