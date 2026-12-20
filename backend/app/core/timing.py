"""Opcjonalny pomiar czasu etapów żądania i liczby żądań wychodzących (Task 27.2 / BK-605).

Ślad żądania (nagłówki poniżej) NIE jest systemem metryk: agregację i eksport Prometheus (#341) robi ``app/core/metrics.py``, a ten moduł tylko
przekazuje tam czasy etapów i żądań wychodzących. Ślad służy badaniu
wydajności (``backend/scripts/benchmark_analyze.py``) i diagnozie pojedynczego żądania. Domyślnie jest wyłączony
(``REQUEST_TIMING_ENABLED=false``): bez śladu ``stage()`` i opakowanie ``httpx`` zapisują wyłącznie metryki Prometheus (kilka
mikrosekund na wywołanie), bez nagłówków odpowiedzi.

Po włączeniu middleware zakłada ślad (``AnalysisTrace``) w ``ContextVar`` żądania. ``asyncio.to_thread`` i wątki Starlette
kopiują kontekst, a ślad jest obiektem współdzielonym (zapis pod blokadą), więc etapy z wątków roboczych i z zadań
``asyncio.gather`` trafiają do tego samego śladu. Wynik jest wystawiany WYŁĄCZNIE w nagłówkach odpowiedzi — kształt ciała
(``AnalyzeResponse``) i wersje schematów nie zmieniają się:

* ``Server-Timing`` — czas etapów (``dur`` w ms, ``desc`` = liczba wejść do etapu); etapy mogą się nakładać (równoległość), więc
  ich suma nie jest czasem żądania; ``app`` to czas do wysłania nagłówków odpowiedzi;
* ``X-Upstream-Requests`` — liczba wywołań ``httpx`` ``send`` wychodzących z procesu w trakcie żądania;
* ``X-Upstream-Trace`` — JSON ``[[etap, host, liczba, czas_ms], ...]``: żądania wychodzące per etap i host (czas = do nagłówków
  odpowiedzi, bez pobierania ciała).

Ograniczenia: licznik widzi wyłącznie ``httpx`` (jedyny klient HTTP aplikacji); przekierowania obsłużone w jednym ``send`` liczą się raz;
nagłówki ujawniają nazwy hostów publicznych usług, więc wartość domyślna (wyłączone) jest zamierzona.
"""

from __future__ import annotations

import functools
import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Final

import httpx
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core import metrics, progress

SERVER_TIMING_HEADER: Final[str] = "Server-Timing"
UPSTREAM_COUNT_HEADER: Final[str] = "X-Upstream-Requests"
UPSTREAM_TRACE_HEADER: Final[str] = "X-Upstream-Trace"
UNATTRIBUTED_STAGE: Final[str] = "unattributed"
#: Górny limit długości ``X-Upstream-Trace`` (serwery HTTP odrzucają zbyt duże nagłówki); nadmiar jest zliczany w ostatnim wpisie.
MAX_TRACE_HEADER_BYTES: Final[int] = 6000

_trace_var: ContextVar[AnalysisTrace | None] = ContextVar("analysis_trace", default=None)
_stage_var: ContextVar[str | None] = ContextVar("analysis_stage", default=None)


@dataclass
class StageStat:
    count: int = 0
    total_ms: float = 0.0
    first_start_ms: float | None = None
    last_end_ms: float = 0.0


class AnalysisTrace:
    """Etapy i żądania wychodzące jednego żądania HTTP (bezpieczne wątkowo)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started: float = time.perf_counter()
        self.stages: dict[str, StageStat] = {}
        # (etap, host) -> [liczba, suma czasu w ms]
        self.upstream: dict[tuple[str, str], list[float]] = {}

    def record_stage(self, name: str, start: float, end: float) -> None:
        with self._lock:
            stat = self.stages.setdefault(name, StageStat())
            stat.count += 1
            stat.total_ms += (end - start) * 1000.0
            start_ms = (start - self.started) * 1000.0
            if stat.first_start_ms is None or start_ms < stat.first_start_ms:
                stat.first_start_ms = start_ms
            stat.last_end_ms = max(stat.last_end_ms, (end - self.started) * 1000.0)

    def record_upstream(self, stage_name: str, host: str, duration_s: float) -> None:
        with self._lock:
            entry = self.upstream.setdefault((stage_name, host), [0.0, 0.0])
            entry[0] += 1
            entry[1] += duration_s * 1000.0

    @property
    def upstream_requests(self) -> int:
        with self._lock:
            return int(sum(entry[0] for entry in self.upstream.values()))

    def server_timing(self, total_ms: float | None = None) -> str:
        """Wartość ``Server-Timing``: ``app`` (czas od początku żądania) i etapy w kolejności pierwszego startu."""
        elapsed = total_ms if total_ms is not None else (time.perf_counter() - self.started) * 1000.0
        with self._lock:
            ordered = sorted(self.stages.items(), key=lambda item: item[1].first_start_ms or 0.0)
            parts = [f"app;dur={elapsed:.1f}"]
            parts.extend(f'{name};dur={stat.total_ms:.1f};desc="n={stat.count}"' for name, stat in ordered)
        return ", ".join(parts)

    def upstream_trace(self) -> str:
        with self._lock:
            rows = [
                [stage_name, host, int(entry[0]), round(entry[1], 1)]
                for (stage_name, host), entry in sorted(self.upstream.items())
            ]
        text = json.dumps(rows, separators=(",", ":"), ensure_ascii=True)
        if len(text) <= MAX_TRACE_HEADER_BYTES:
            return text
        kept: list[list[Any]] = []
        for row in rows:
            if len(json.dumps([*kept, row], separators=(",", ":"))) > MAX_TRACE_HEADER_BYTES - 60:
                break
            kept.append(row)
        dropped = rows[len(kept):]
        kept.append(["_truncated", "-", sum(int(r[2]) for r in dropped), round(sum(float(r[3]) for r in dropped), 1)])
        return json.dumps(kept, separators=(",", ":"), ensure_ascii=True)


def current_trace() -> AnalysisTrace | None:
    return _trace_var.get()


@contextmanager
def stage(name: str) -> Iterator[None]:
    """Mierzy etap, jeśli żądanie ma ślad; w przeciwnym razie nic nie robi (koszt: jedno odczytanie ``ContextVar``).

    Działa w kodzie synchronicznym i asynchronicznym (``with`` — nie ma ``await``). Żądania wychodzące ``httpx`` w tym etapie
    są przypisywane do najbardziej zagnieżdżonego etapu. Nazwy muszą być stałe (ograniczona kardynalność i poprawny token
    ``Server-Timing``: litery, cyfry, ``_``, ``.``, ``-``).
    """
    trace = _trace_var.get()
    token = _stage_var.set(name)
    start = time.perf_counter()
    progress.stage_started(name)
    completed = False
    try:
        yield
        completed = True
    finally:
        progress.stage_finished(name, completed)
        end = time.perf_counter()
        _stage_var.reset(token)
        if trace is not None:
            trace.record_stage(name, start, end)
        # #341: histogram etapu trafia do Prometheusa także bez śladu (``REQUEST_TIMING_ENABLED=false``).
        metrics.observe_stage(name, end - start)


class TimingMiddleware:
    """Zakłada ślad dla każdego żądania HTTP i dopisuje nagłówki pomiarowe (czysty ASGI, jak ``RequestIdMiddleware``)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        trace = AnalysisTrace()
        token = _trace_var.set(trace)

        async def send_with_timing(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                headers = MutableHeaders(scope=message)
                headers[SERVER_TIMING_HEADER] = trace.server_timing()
                headers[UPSTREAM_COUNT_HEADER] = str(trace.upstream_requests)
                headers[UPSTREAM_TRACE_HEADER] = trace.upstream_trace()
            await send(message)

        try:
            await self.app(scope, receive, send_with_timing)
        finally:
            _trace_var.reset(token)


_install_lock = threading.Lock()


def _record_outgoing(
    request: httpx.Request, started: float, response: httpx.Response | None, error: BaseException | None
) -> None:
    """Zapisuje żądanie wychodzące w śladzie żądania (jeśli jest) i w metrykach Prometheus (#341); nigdy nie rzuca."""
    duration = time.perf_counter() - started
    try:
        trace = _trace_var.get()
        if trace is not None:
            trace.record_upstream(_stage_var.get() or UNATTRIBUTED_STAGE, request.url.host, duration)
        metrics.observe_outgoing(request.url.host, duration, response.status_code if response is not None else None, error)
    except Exception:  # noqa: BLE001 - pomiar nie może zmienić wyniku żądania
        pass


def install_httpx_counter() -> None:
    """Opakowuje ``httpx.AsyncClient.send`` i ``httpx.Client.send`` tak, by żądania trafiały do śladu bieżącego żądania.

    Idempotentne. Bez śladu w kontekście (zadania w tle, import, testy bez middleware) opakowanie tylko wywołuje oryginał.
    """
    with _install_lock:
        if getattr(httpx.AsyncClient.send, "_timing_wrapped", False):
            return
        original_async = httpx.AsyncClient.send
        original_sync = httpx.Client.send

        @functools.wraps(original_async)
        async def send_async(self: httpx.AsyncClient, request: httpx.Request, **kwargs: Any) -> httpx.Response:
            started = time.perf_counter()
            response: httpx.Response | None = None
            error: BaseException | None = None
            try:
                response = await original_async(self, request, **kwargs)
                return response
            except BaseException as exc:
                error = exc
                raise
            finally:
                _record_outgoing(request, started, response, error)

        @functools.wraps(original_sync)
        def send_sync(self: httpx.Client, request: httpx.Request, **kwargs: Any) -> httpx.Response:
            started = time.perf_counter()
            response: httpx.Response | None = None
            error: BaseException | None = None
            try:
                response = original_sync(self, request, **kwargs)
                return response
            except BaseException as exc:
                error = exc
                raise
            finally:
                _record_outgoing(request, started, response, error)

        send_async._timing_wrapped = True  # type: ignore[attr-defined]
        send_sync._timing_wrapped = True  # type: ignore[attr-defined]
        httpx.AsyncClient.send = send_async  # type: ignore[method-assign]
        httpx.Client.send = send_sync  # type: ignore[method-assign]


def uninstall_httpx_counter() -> None:
    """Przywraca oryginalne ``send`` (testy)."""
    with _install_lock:
        for client in (httpx.AsyncClient, httpx.Client):
            wrapped = client.send
            original = getattr(wrapped, "__wrapped__", None)
            if getattr(wrapped, "_timing_wrapped", False) and original is not None:
                client.send = original  # type: ignore[method-assign]
