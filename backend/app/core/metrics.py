"""Metryki operacyjne: liczniki w pamięci procesu (AU-002) i eksport Prometheus (#341, Task 25.4).

Dwie warstwy z jednym punktem wejścia:

* ``upstream_metrics`` — proste liczniki zdarzeń (``uldk.response.-1``, ``rate_limit.degraded``,
  ``ru_pog.budget_exceeded``…), wystawiane operatorowi przez ``GET /health/upstream``. Każde ``increment`` trafia
  też do Prometheusa jako ``dzialki_events_total{event=…}``, a dwa zdarzenia alarmowe mają osobne liczniki;
* metryki Prometheus w osobnym rejestrze (``registry``): żądania HTTP per trasa, czasy analiz i etapów
  orkiestratora, żądania do źródeł zewnętrznych (liczba, klasa wyniku, czas), wynik sekcji per źródło i status.

Zasady kardynalności: etykiety pochodzą wyłącznie ze stałych (szablon trasy, nazwa etapu, katalog hostów,
kod statusu, klucz sekcji) — nigdy z treści żądania, adresu działki ani tekstu odpowiedzi usługi. Host spoza
katalogu ``SOURCE_BY_HOST`` jest raportowany jako ``other`` (adresy dokumentów aktów są dowolne).

Praca wieloprocesowa: przy ``PROMETHEUS_MULTIPROC_DIR`` (ustawionym przed startem procesów, katalog czyszczony przy
starcie) ``render_metrics`` agreguje pliki wszystkich workerów; bez niej metryki są lokalne dla procesu
(jeden worker = jeden cel scrape'u).
"""

from __future__ import annotations

import os
import threading
from collections import Counter
from typing import Final

import httpx
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest, multiprocess
from prometheus_client import Counter as PromCounter
from prometheus_client import Histogram

METRICS_CONTENT_TYPE: Final[str] = CONTENT_TYPE_LATEST

#: Katalog hostów usług zewnętrznych → stała etykieta ``source`` (kardynalność ograniczona; reszta = ``other``).
SOURCE_BY_HOST: Final[dict[str, str]] = {
    "uldk.gugik.gov.pl": "uldk",
    "mapy.geoportal.gov.pl": "geoportal",
    "www.geoportal.gov.pl": "geoportal",
    "services.gugik.gov.pl": "nmt",
    "integracja.gugik.gov.pl": "gugik",
    "wody.isok.gov.pl": "isok",
    "sdi.gdos.gov.pl": "gdos",
    "usluga.zabytek.gov.pl": "nid",
    "rejestr-urbanistyczny.gov.pl": "ru",
    "wyszukiwarka.gunb.gov.pl": "gunb",
}
OTHER_SOURCE: Final[str] = "other"
OTHER_EVENT: Final[str] = "other"
#: Górna granica liczby różnych nazw zdarzeń w ``dzialki_events_total`` (ochrona przed rozrostem etykiet).
MAX_EVENT_NAMES: Final[int] = 128
#: Zdarzenia z osobnym licznikiem (alarmy z ``docs/operations/slo.md``).
_RU_BUDGET_EVENT: Final[str] = "ru_pog.budget_exceeded"
_RATE_LIMIT_DEGRADED_EVENT: Final[str] = "rate_limit.degraded"

# Podziały dopasowane do SLO: p95 analizy synchronicznej ≤ 20 s oraz pierwszej sekcji ≤ 3 s.
_ANALYSIS_BUCKETS: Final[tuple[float, ...]] = (0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 10, 15, 20, 30, 45, 60, 120)
_STAGE_BUCKETS: Final[tuple[float, ...]] = (0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 30, 60)
_HTTP_BUCKETS: Final[tuple[float, ...]] = (0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 10, 15, 20, 30, 60, 120)
_UPSTREAM_BUCKETS: Final[tuple[float, ...]] = (0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 30, 60)

registry = CollectorRegistry(auto_describe=True)

http_requests = PromCounter(
    "dzialki_http_requests_total",
    "Żądania HTTP API wg szablonu trasy, metody i klasy statusu (2xx…5xx).",
    ["method", "route", "status_class"],
    registry=registry,
)
http_duration = Histogram(
    "dzialki_http_request_duration_seconds",
    "Czas obsługi żądania HTTP (do wysłania ostatniego fragmentu odpowiedzi).",
    ["method", "route"],
    buckets=_HTTP_BUCKETS,
    registry=registry,
)
analyses = PromCounter(
    "dzialki_analyses_total",
    "Zakończone analizy działek wg pochodzenia wyniku (hit/miss cache) i statusu odpowiedzi.",
    ["cache", "status"],
    registry=registry,
)
analysis_duration = Histogram(
    "dzialki_analysis_duration_seconds",
    "Czas analizy w orkiestratorze od startu do zapisu (bez narzutu HTTP).",
    ["cache"],
    buckets=_ANALYSIS_BUCKETS,
    registry=registry,
)
stage_duration = Histogram(
    "dzialki_stage_duration_seconds",
    "Czas etapu orkiestratora (etapy mogą się zagnieżdżać i nakładać; suma nie jest czasem analizy).",
    ["stage"],
    buckets=_STAGE_BUCKETS,
    registry=registry,
)
source_requests = PromCounter(
    "dzialki_source_requests_total",
    "Żądania wychodzące do źródeł zewnętrznych wg źródła i wyniku (2xx, 3xx, 4xx, 5xx, timeout, error).",
    ["source", "outcome"],
    registry=registry,
)
source_duration = Histogram(
    "dzialki_source_request_duration_seconds",
    "Czas żądania wychodzącego do źródła (do nagłówków odpowiedzi albo do błędu).",
    ["source"],
    buckets=_UPSTREAM_BUCKETS,
    registry=registry,
)
section_results = PromCounter(
    "dzialki_section_results_total",
    "Wyniki sekcji świeżych analiz wg sekcji, źródła z katalogu i statusu jakości (available, unavailable, error…).",
    ["section", "source", "status"],
    registry=registry,
)
events = PromCounter(
    "dzialki_events_total",
    "Zdarzenia z liczników procesu (upstream_metrics), np. uldk.response.-1.",
    ["event"],
    registry=registry,
)
ru_budget_exceeded = PromCounter(
    "dzialki_ru_budget_exceeded_total",
    "Analizy, w których odmówiono żądania do Rejestru Urbanistycznego po wyczerpaniu budżetu (RU_POG_REQUEST_BUDGET).",
    registry=registry,
)
analysis_jobs = PromCounter(
    "dzialki_analysis_jobs_total",
    "Zakończone zadania analizy asynchronicznej wg wyniku (succeeded, failed, cancelled, released).",
    ["outcome"],
    registry=registry,
)
analysis_first_section = Histogram(
    "dzialki_analysis_first_section_seconds",
    "Czas od utworzenia zadania analizy do ukończenia pierwszej sekcji (łącznie z oczekiwaniem w kolejce); SLO: p95 <= 3 s.",
    buckets=_ANALYSIS_BUCKETS,
    registry=registry,
)
analysis_first_response = Histogram(
    "dzialki_analysis_first_response_seconds",
    "Czas obsługi POST /analyze w trybie asynchronicznym do pierwszej odpowiedzi (accepted = 202, cache_hit = 200 z cache); SLO: p95 <= 1 s.",
    ["result"],
    buckets=_STAGE_BUCKETS,
    registry=registry,
)
for _result in ("accepted", "cache_hit"):  # serie istnieją od startu (alarm i dashboard nie widzą „braku metryki”)
    analysis_first_response.labels(_result)
analysis_queue_wait = Histogram(
    "dzialki_analysis_job_queue_wait_seconds",
    "Czas od utworzenia zadania analizy do podjęcia go przez worker.",
    buckets=_ANALYSIS_BUCKETS,
    registry=registry,
)
rate_limit_degraded = PromCounter(
    "dzialki_rate_limit_degraded_total",
    "Decyzje limitera podjęte z licznika lokalnego z powodu niedostępności wspólnego licznika w PostgreSQL.",
    registry=registry,
)


def status_class(status_code: int) -> str:
    return f"{status_code // 100}xx"


def source_for_host(host: str | None) -> str:
    if not host:
        return OTHER_SOURCE
    return SOURCE_BY_HOST.get(host.lower(), OTHER_SOURCE)


def observe_http(method: str, route: str, status_code: int, seconds: float) -> None:
    http_requests.labels(method, route, status_class(status_code)).inc()
    http_duration.labels(method, route).observe(seconds)


def observe_stage(name: str, seconds: float) -> None:
    stage_duration.labels(name).observe(seconds)


def observe_outgoing(host: str | None, seconds: float, status_code: int | None, error: BaseException | None) -> None:
    """Żądanie wychodzące: klasa statusu odpowiedzi albo ``timeout``/``error`` przy wyjątku transportu."""
    source = source_for_host(host)
    if status_code is not None:
        outcome = status_class(status_code)
    elif isinstance(error, httpx.TimeoutException):
        outcome = "timeout"
    else:
        outcome = "error"
    source_requests.labels(source, outcome).inc()
    source_duration.labels(source).observe(seconds)


def observe_analysis(cache: str, status: str, seconds: float) -> None:
    analyses.labels(cache, status).inc()
    analysis_duration.labels(cache).observe(seconds)


def observe_job(outcome: str) -> None:
    analysis_jobs.labels(outcome).inc()


def observe_first_response(result: str, seconds: float) -> None:
    analysis_first_response.labels(result).observe(max(0.0, seconds))


def observe_first_section(seconds: float) -> None:
    analysis_first_section.observe(max(0.0, seconds))


def observe_queue_wait(seconds: float) -> None:
    analysis_queue_wait.observe(max(0.0, seconds))


def observe_section(section: str, source: str | None, status: str) -> None:
    section_results.labels(section, source or "none", status).inc()


def render_metrics() -> bytes:
    """Treść ``GET /metrics`` (format tekstowy Prometheus); w trybie wieloprocesowym — agregat wszystkich workerów."""
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        aggregated = CollectorRegistry()
        multiprocess.MultiProcessCollector(aggregated)
        return generate_latest(aggregated)
    return generate_latest(registry)


class CounterRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: Counter[str] = Counter()
        self._event_names: set[str] = set()

    def increment(self, name: str, amount: int = 1) -> None:
        if amount <= 0:
            return
        with self._lock:
            self._counters[name] += amount
            label = self._event_label(name)
        events.labels(label).inc(amount)
        if name == _RU_BUDGET_EVENT:
            ru_budget_exceeded.inc(amount)
        elif name == _RATE_LIMIT_DEGRADED_EVENT:
            rate_limit_degraded.inc(amount)

    def _event_label(self, name: str) -> str:
        """Nazwa zdarzenia jako etykieta; po ``MAX_EVENT_NAMES`` różnych nazwach nowe trafiają do ``other``."""
        if name in self._event_names:
            return name
        if len(self._event_names) >= MAX_EVENT_NAMES:
            return OTHER_EVENT
        self._event_names.add(name)
        return name

    def snapshot(self) -> dict[str, int]:
        """Kopia liczników posortowana po nazwie (do diagnostyki i testów)."""
        with self._lock:
            return dict(sorted(self._counters.items()))

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()


# Liczniki odpowiedzi usług zewnętrznych, np. ``uldk.response.-1``.
upstream_metrics = CounterRegistry()
