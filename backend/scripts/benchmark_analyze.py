#!/usr/bin/env python3
"""Badanie wydajności analizy działki (BK-605 / RQ6, Task 27.2): pomiar, tabele i wykresy odtwarzalne z CSV/JSON.

Skrypt mierzy działający backend przez HTTP (nie importuje ``app``) i zapisuje w katalogu wyniku:

* ``observations.csv`` — JEDNA obserwacja = jeden wiersz, także błędy i przekroczenia czasu (nigdy nie są usuwane);
* ``results.json`` — warunki pomiaru (środowisko, parametry, ziarno, liczności), statystyki per scenariusz i grupa,
  rozbicie na etapy, liczniki ``/health/upstream`` przed i po oraz lista rzeczy niemierzalnych;
* ``summary.csv``, ``stages.csv``, ``summary.md`` — tabele; ``chart-*.svg`` — wykresy (czysty Python, bez matplotlib).

Tryb ``report`` odtwarza tabele i wykresy WYŁĄCZNIE z ``observations.csv`` i ``results.json`` (bez sieci i bez backendu).

Wymaga backendu uruchomionego z ``REQUEST_TIMING_ENABLED=true`` (nagłówki ``Server-Timing``, ``X-Upstream-Requests``,
``X-Upstream-Trace``; ``backend/app/core/timing.py``). Bez nich opóźnienia są mierzone, a liczby żądań wychodzących i etapów
zostają puste (``null``, nigdy 0). Do pomiarów zalecane jest ``RATE_LIMIT_ENABLED=false`` (limit ``force_refresh`` to 5/min).

Scenariusze (``--scenarios``): ``cold`` (``POST /analyze?force_refresh=true``), ``warm`` (``POST /analyze`` po zapisaniu
wyniku), ``pdf`` (``GET /report/{id}``), ``mvt`` (kafle POG: chybienie, trafienie, 304), ``address`` (podpowiedzi z lokalnego
indeksu adresowego), ``single_flight`` (N równoległych identycznych żądań; wariant „off” wymaga ``--no-singleflight-url``).
Analiza asynchroniczna (#338) nie jest wdrożona, więc wariant sync/async nie jest mierzalny — wynik ma to jawnie.

Pomiary na żywo odpytują publiczne usługi państwowe: próby są małe, sekwencyjne (poza ``single_flight``) i rozdzielone przerwą
``--pause-seconds``. To nie jest test obciążeniowy. Opóźnienia usług zewnętrznych zmieniają się w czasie, więc wyniki na żywo są
zaszumione z natury (patrz README w katalogu wyników).

Przykład::

    python backend/scripts/benchmark_analyze.py run --base-url http://127.0.0.1:18353 --seed 353 \\
        --output-dir docs/evaluation/results/performance/2026-12-10-live
    python backend/scripts/benchmark_analyze.py report --input-dir docs/evaluation/results/performance/2026-12-10-live
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import platform
import random
import shlex
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

SCHEMA_VERSION = "1.0.0"
REPORT_KIND = "performance-benchmark"
BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_MANIFEST = BACKEND_DIR / "tests" / "fixtures" / "reference_corpus" / "manifest.json"

OBSERVATIONS_FILE = "observations.csv"
RESULTS_FILE = "results.json"
SUMMARY_CSV_FILE = "summary.csv"
STAGES_CSV_FILE = "stages.csv"
SUMMARY_MD_FILE = "summary.md"

SCENARIOS = ("cold", "warm", "pdf", "mvt", "address", "single_flight")
DEFAULT_SAMPLES = 5
DEFAULT_TIMEOUT_SECONDS = 180.0
DEFAULT_PAUSE_SECONDS = 1.0
DEFAULT_SF_CONCURRENCY = 3
DEFAULT_SF_REPEATS = 2
DEFAULT_SEED = 353
MIN_RELIABLE_P95_SAMPLES = 20

#: Działki domyślne: cztery z korpusu referencyjnego, stałe i jawne. Dwie z gmin z lokalnym POG (zasilenie demo: Bielsko-Biała,
#: Legnica) i dwie z gmin bez lokalnego POG (Kraków: plan opisowy z dokumentem; Warszawa: brak planu miejscowego).
DEFAULT_PARCELS: tuple[str, ...] = (
    "246101_1.0056.155/3",
    "026201_1.0009.1319/4",
    "126105_9.0001.580/4",
    "146510_8.0502.1/3",
)
#: Prefiksy TERC gmin zasilonych lokalnym POG w demo (``backend/app/demo_seed/plan.py``) — do podziału na warstwy (strata).
LOCAL_POG_TERC_PREFIXES: tuple[str, ...] = ("246101", "026201", "240301", "200901")
DEFAULT_ADDRESS_QUERIES: tuple[str, ...] = ("Bierna 4 Bielsko-Biała", "Sejny, Powstańców Sejneńskich 23")
MVT_ZOOMS = (11, 13, 15)

#: Rodzaj etapu (``backend/app/core/timing.py`` / orkiestrator): gdzie jest wykonywana praca. ``mixed`` — lokalnie i/lub sieciowo
#: zależnie od danych (np. POG całkowity), ``cpu`` — obliczenia w procesie API. Nieznane etapy dostają ``other``.
STAGE_KINDS: dict[str, str] = {
    "parcel_lookup": "external",
    "cache_lookup": "local_db",
    "cache_response_build": "local_db",
    "analysis_singleflight": "wrapper",
    "geometry": "cpu",
    "context_gather": "wrapper",
    "kiut_network": "external",
    "isok_flood": "external",
    "gdos_nature": "external",
    "nmt_extremes": "external",
    "kiut_coverage": "external",
    "terrain_relief": "external",
    "optional_contexts_network": "external",
    "bdot_context_local": "local_db",
    "land_cover_local": "local_db",
    "egib": "external",
    "mpzp_vector_local": "local_db",
    "mpzp_discovery_kimpzp": "external",
    "mpzp_ru_channel": "external",
    "pog_total": "wrapper",
    "pog_local_release": "local_db",
    "pog_ru_discovery": "external",
    "pog_vector_fetch": "external",
    "mpzp_zones_total": "wrapper",
    "mpzp_document_pin": "external",
    "mpzp_document_fetch": "external",
    "mpzp_parse": "cpu",
    "mpzp_ocr": "cpu",
    "mpzp_parser_audit_persist": "local_db",
    "mpzp_index_lookup": "local_db",
    "quality_completeness": "cpu",
    "save_analysis": "local_db",
    "report_snapshot_load": "local_db",
    "report_maps": "cpu",
    "report_html": "cpu",
    "report_pdf_render": "cpu",
}

OUTCOME_OK = "ok"
OUTCOME_TIMEOUT = "timeout"
OUTCOME_TRANSPORT = "transport_error"
OUTCOME_RATE_LIMITED = "rate_limited"
OUTCOME_HTTP_4XX = "http_4xx"
OUTCOME_HTTP_5XX = "http_5xx"
OUTCOME_INVALID = "invalid_body"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2


class BenchmarkError(ValueError):
    """Błąd użycia (argumenty, brak plików wejściowych)."""


# --- Statystyki -----------------------------------------------------------------------------------------------------


def percentile(values: Sequence[float], quantile: float) -> float | None:
    """Percentyl z interpolacją liniową (ranga ``(n - 1) * quantile``) — jak w ``live_smoke_corpus.py``."""
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    rank = (len(ordered) - 1) * quantile
    lower, upper = math.floor(rank), math.ceil(rank)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (rank - lower)


def latency_stats(values: Iterable[float | None]) -> dict[str, Any]:
    """``n``, min, p50, p95, max, średnia. Wartości ``None`` (brak pomiaru) są pomijane, nie liczą się jako 0."""
    data = [float(v) for v in values if v is not None]
    if not data:
        return {"n": 0, "min": None, "p50": None, "p95": None, "max": None, "mean": None}
    return {
        "n": len(data),
        "min": round(min(data), 1),
        "p50": round(percentile(data, 0.5) or 0.0, 1),
        "p95": round(percentile(data, 0.95) or 0.0, 1),
        "max": round(max(data), 1),
        "mean": round(statistics.fmean(data), 1),
    }


def recommend_budget_s(stats: Mapping[str, Any], *, margin: float = 1.5, step_s: float = 5.0) -> float | None:
    """Zalecany budżet czasu (s): większa z ``margin × p95`` i ``max``, zaokrąglona w górę do ``step_s``; ``None`` bez danych."""
    p95, maximum = stats.get("p95"), stats.get("max")
    if p95 is None or maximum is None:
        return None
    seconds = max(float(p95) * margin, float(maximum)) / 1000.0
    return math.ceil(seconds / step_s) * step_s


# --- Nagłówki pomiarowe serwera ---------------------------------------------------------------------------------------


def parse_server_timing(header: str | None) -> dict[str, Any] | None:
    """``Server-Timing`` → ``{"app_ms": float|None, "stages": {nazwa: {"ms": float, "n": int}}}``; ``None`` bez nagłówka."""
    if not header:
        return None
    app_ms: float | None = None
    stages: dict[str, dict[str, float | int]] = {}
    for part in _split_server_timing(header):
        name, _, rest = part.partition(";")
        name = name.strip()
        duration: float | None = None
        count = 1
        for attribute in rest.split(";"):
            key, _, value = attribute.strip().partition("=")
            value = value.strip().strip('"')
            if key == "dur":
                try:
                    duration = float(value)
                except ValueError:
                    duration = None
            elif key == "desc" and value.startswith("n="):
                try:
                    count = int(value[2:])
                except ValueError:
                    count = 1
        if not name or duration is None:
            continue
        if name == "app":
            app_ms = duration
        else:
            stages[name] = {"ms": duration, "n": count}
    return {"app_ms": app_ms, "stages": stages}


def _split_server_timing(header: str) -> list[str]:
    """Dzieli po przecinkach poza cudzysłowami (``desc="a, b"``)."""
    parts: list[str] = []
    current: list[str] = []
    quoted = False
    for char in header:
        if char == '"':
            quoted = not quoted
        if char == "," and not quoted:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    if current:
        parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def parse_upstream_trace(header: str | None) -> list[dict[str, Any]] | None:
    """``X-Upstream-Trace`` (JSON ``[[etap, host, liczba, ms], ...]``) → lista słowników; ``None`` bez nagłówka lub przy błędzie."""
    if not header:
        return None
    try:
        rows = json.loads(header)
    except json.JSONDecodeError:
        return None
    if not isinstance(rows, list):
        return None
    parsed: list[dict[str, Any]] = []
    for row in rows:
        if isinstance(row, list) and len(row) == 4:
            parsed.append({"stage": str(row[0]), "host": str(row[1]), "count": int(row[2]), "ms": float(row[3])})
    return parsed


def classify_outcome(status_code: int | None, error: BaseException | None = None, *, body_valid: bool = True) -> str:
    """Klasa wyniku obserwacji: ``ok`` albo jedna z klas błędu (błędy są osobną statystyką, nie są odrzucane)."""
    if error is not None:
        name = type(error).__name__
        return OUTCOME_TIMEOUT if "Timeout" in name else OUTCOME_TRANSPORT
    if status_code is None:
        return OUTCOME_TRANSPORT
    if status_code == 429:
        return OUTCOME_RATE_LIMITED
    if status_code >= 500:
        return OUTCOME_HTTP_5XX
    if status_code >= 400:
        return OUTCOME_HTTP_4XX
    return OUTCOME_OK if body_valid else OUTCOME_INVALID


# --- Obserwacje -------------------------------------------------------------------------------------------------------


@dataclass
class Observation:
    """Jedno żądanie. Pola puste (``None``) oznaczają brak pomiaru, nie zero."""

    scenario: str
    mode: str
    parcel_id: str = ""
    stratum: str = ""
    seq: int = 0
    cache_state: str = ""
    method: str = ""
    path: str = ""
    http_status: int | None = None
    outcome: str = OUTCOME_OK
    error_class: str = ""
    client_ms: float | None = None
    server_ms: float | None = None
    upstream_requests: int | None = None
    upstream_ms: float | None = None
    response_bytes: int | None = None
    analysis_status: str = ""
    analysis_id: int | None = None
    tile_cache: str = ""
    tile_features: int | None = None
    tile: str = ""
    stages: dict[str, Any] | None = None
    upstream: list[dict[str, Any]] | None = None
    started_at: str = ""
    note: str = ""

    @property
    def is_ok(self) -> bool:
        return self.outcome == OUTCOME_OK


CSV_COLUMNS: tuple[str, ...] = tuple(item.name for item in fields(Observation))
_JSON_COLUMNS = ("stages", "upstream")
_INT_COLUMNS = ("http_status", "upstream_requests", "response_bytes", "analysis_id", "tile_features", "seq")
_FLOAT_COLUMNS = ("client_ms", "server_ms", "upstream_ms")


def observation_to_row(observation: Observation) -> dict[str, str]:
    row: dict[str, str] = {}
    for column in CSV_COLUMNS:
        value = getattr(observation, column)
        if column in _JSON_COLUMNS:
            row[column] = "" if value is None else json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        elif value is None:
            row[column] = ""
        elif isinstance(value, float):
            row[column] = f"{value:.1f}"
        else:
            row[column] = str(value)
    return row


def observation_from_row(row: Mapping[str, str]) -> Observation:
    data: dict[str, Any] = {}
    for column in CSV_COLUMNS:
        raw = row.get(column, "")
        if column in _JSON_COLUMNS:
            data[column] = json.loads(raw) if raw else None
        elif column in _INT_COLUMNS:
            data[column] = int(raw) if raw != "" else None
        elif column in _FLOAT_COLUMNS:
            data[column] = float(raw) if raw != "" else None
        else:
            data[column] = raw
    data["seq"] = data["seq"] or 0
    return Observation(**data)


def write_observations(path: Path, observations: Iterable[Observation]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for observation in observations:
            writer.writerow(observation_to_row(observation))


def append_observation(path: Path, observation: Observation) -> None:
    """Dopisuje jedną obserwację od razu po pomiarze (przerwany przebieg zachowuje to, co już zmierzono)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, lineterminator="\n")
        if is_new:
            writer.writeheader()
        writer.writerow(observation_to_row(observation))


def read_observations(path: Path) -> list[Observation]:
    if not path.is_file():
        raise BenchmarkError(f"Brak pliku obserwacji: {path}")
    with path.open(encoding="utf-8", newline="") as handle:
        return [observation_from_row(row) for row in csv.DictReader(handle)]


# --- Agregacja ---------------------------------------------------------------------------------------------------------


LOOKUP_STAGE = "parcel_lookup"
"""Etap identyfikacji działki w ULDK: wykonywany PRZED sprawdzeniem cache, więc także trafienie w cache kosztuje jedno żądanie."""


def upstream_excluding_lookup(observation: Observation) -> int | None:
    """Żądania wychodzące bez etapu identyfikacji działki (``None`` bez śladu)."""
    if observation.upstream is None:
        return None
    return sum(entry["count"] for entry in observation.upstream if entry["stage"] != LOOKUP_STAGE)


def _group_summary(items: Sequence[Observation]) -> dict[str, Any]:
    ok = [item for item in items if item.is_ok]
    errors = Counter(item.outcome for item in items if not item.is_ok)
    upstream = [item.upstream_requests for item in ok if item.upstream_requests is not None]
    after_lookup = [value for value in (upstream_excluding_lookup(item) for item in ok) if value is not None]
    summary: dict[str, Any] = {
        "n": len(items),
        "n_ok": len(ok),
        "n_error": len(items) - len(ok),
        "errors": dict(sorted(errors.items())),
        "client_ms_ok": latency_stats(item.client_ms for item in ok),
        "client_ms_all": latency_stats(item.client_ms for item in items),
        "server_ms_ok": latency_stats(item.server_ms for item in ok),
        "upstream_requests": {
            "n": len(upstream),
            "min": min(upstream) if upstream else None,
            "p50": percentile(upstream, 0.5),
            "max": max(upstream) if upstream else None,
            "total": sum(upstream) if upstream else None,
        },
        "upstream_excluding_lookup": {
            "n": len(after_lookup),
            "min": min(after_lookup) if after_lookup else None,
            "max": max(after_lookup) if after_lookup else None,
            "total": sum(after_lookup) if after_lookup else None,
        },
        "response_bytes": latency_stats(item.response_bytes for item in ok),
    }
    statuses = Counter(item.analysis_status for item in ok if item.analysis_status)
    if statuses:
        summary["analysis_status"] = dict(sorted(statuses.items()))
    tile_states = Counter(item.tile_cache for item in ok if item.tile_cache)
    if tile_states:
        summary["tile_cache"] = dict(sorted(tile_states.items()))
    ids = {item.analysis_id for item in ok if item.analysis_id is not None}
    if ids:
        summary["distinct_analysis_ids"] = len(ids)
    return summary


LEGACY_CACHE_STATES = {"restart+force_refresh": "force_refresh"}
"""Wcześniejsze przebiegi oznaczały pierwszą próbę po restarcie osobnym stanem cache; dziś to ``note=process_cold``."""


def cache_state_of(observation: Observation) -> str:
    return LEGACY_CACHE_STATES.get(observation.cache_state, observation.cache_state)


def is_process_cold(observation: Observation) -> bool:
    """Pierwsza próba po restarcie procesu backendu (puste cache w pamięci procesu, nowe połączenia)."""
    return observation.note == "process_cold" or observation.cache_state == "restart+force_refresh"


def summarize(observations: Sequence[Observation]) -> list[dict[str, Any]]:
    """Statystyki per (scenariusz, stan cache, zakres, grupa): zakres ``all``, ``stratum`` i ``parcel``.

    Opóźnienia ``*_ok`` liczą tylko obserwacje udane; ``*_all`` wszystkie (z błędami), a błędy mają osobny licznik ``errors``.
    """
    rows: list[dict[str, Any]] = []
    keys = sorted({(item.scenario, cache_state_of(item)) for item in observations})
    for scenario, cache_state in keys:
        subset = [item for item in observations if item.scenario == scenario and cache_state_of(item) == cache_state]
        scopes: list[tuple[str, str, list[Observation]]] = [("all", "all", subset)]
        if scenario == "cold" and any(is_process_cold(item) for item in subset):
            scopes.append(("process", "restarted_first_sample", [item for item in subset if is_process_cold(item)]))
            scopes.append(("process", "repeated_samples", [item for item in subset if not is_process_cold(item)]))
        for stratum in sorted({item.stratum for item in subset if item.stratum}):
            scopes.append(("stratum", stratum, [item for item in subset if item.stratum == stratum]))
        for parcel in sorted({item.parcel_id for item in subset if item.parcel_id}):
            scopes.append(("parcel", parcel, [item for item in subset if item.parcel_id == parcel]))
        for scope, group, items in scopes:
            rows.append({"scenario": scenario, "cache_state": cache_state, "scope": scope, "group": group, **_group_summary(items)})
    return rows


def stage_decomposition(observations: Sequence[Observation], scenarios: Sequence[str] = ("cold", "pdf")) -> list[dict[str, Any]]:
    """Mediana czasu etapu per (scenariusz, działka, etap) z obserwacji udanych; etapy mogą się nakładać (równoległość).

    ``n_observations`` to liczba obserwacji, w których etap wystąpił; etap nieobecny w obserwacji nie jest liczony jako 0.
    """
    rows: list[dict[str, Any]] = []
    for scenario in scenarios:
        parcels = sorted({item.parcel_id for item in observations if item.scenario == scenario and item.is_ok and item.stages})
        for parcel in parcels:
            items = [item for item in observations if item.scenario == scenario and item.is_ok and item.stages and item.parcel_id == parcel]
            names = sorted({name for item in items for name in (item.stages or {})})
            for name in names:
                values = [float(item.stages[name]["ms"]) for item in items if item.stages and name in item.stages]
                counts = [int(item.stages[name].get("n", 1)) for item in items if item.stages and name in item.stages]
                upstream_counts = [
                    sum(entry["count"] for entry in (item.upstream or []) if entry["stage"] == name)
                    for item in items
                    if item.upstream is not None
                ]
                rows.append(
                    {
                        "scenario": scenario,
                        "parcel_id": parcel,
                        "stage": name,
                        "kind": STAGE_KINDS.get(name, "other"),
                        "n_observations": len(values),
                        "n_total": len(items),
                        "median_ms": round(percentile(values, 0.5) or 0.0, 1),
                        "max_ms": round(max(values), 1),
                        "entries_per_request": percentile(counts, 0.5),
                        "upstream_requests_median": percentile(upstream_counts, 0.5) if upstream_counts else None,
                    }
                )
    return rows


def upstream_by_host(observations: Sequence[Observation], scenario: str) -> list[dict[str, Any]]:
    """Żądania wychodzące per host w scenariuszu: mediana liczby na żądanie i mediana czasu (do nagłówków) per żądanie."""
    items = [item for item in observations if item.scenario == scenario and item.is_ok and item.upstream is not None]
    hosts = sorted({entry["host"] for item in items for entry in (item.upstream or [])})
    rows: list[dict[str, Any]] = []
    for host in hosts:
        counts = [sum(e["count"] for e in (item.upstream or []) if e["host"] == host) for item in items]
        times = [sum(e["ms"] for e in (item.upstream or []) if e["host"] == host) for item in items]
        rows.append(
            {
                "scenario": scenario,
                "host": host,
                "n_observations": len(items),
                "requests_median": percentile(counts, 0.5),
                "requests_max": max(counts),
                "time_ms_median": round(percentile(times, 0.5) or 0.0, 1),
            }
        )
    return rows


def pog_budget_rows(observations: Sequence[Observation], budget: int | None) -> list[dict[str, Any]]:
    """Żądania wychodzące etapów POG RU (``pog_ru_discovery`` + ``pog_vector_fetch``) per działka w scenariuszu ``cold``."""
    rows: list[dict[str, Any]] = []
    for parcel in sorted({item.parcel_id for item in observations if item.scenario == "cold" and item.upstream is not None}):
        counts = [
            sum(e["count"] for e in (item.upstream or []) if e["stage"] in ("pog_ru_discovery", "pog_vector_fetch"))
            for item in observations
            if item.scenario == "cold" and item.is_ok and item.parcel_id == parcel and item.upstream is not None
        ]
        if not counts:
            continue
        rows.append(
            {
                "parcel_id": parcel,
                "n": len(counts),
                "requests_min": min(counts),
                "requests_median": percentile(counts, 0.5),
                "requests_max": max(counts),
                "budget": budget,
                "within_budget": None if budget is None else max(counts) <= budget,
            }
        )
    return rows


def single_flight_rows(observations: Sequence[Observation]) -> list[dict[str, Any]]:
    """Per powtórzenie (``note`` = ``rN``): suma żądań wychodzących wszystkich N równoległych żądań i liczba różnych analiz."""
    rows: list[dict[str, Any]] = []
    for scenario in ("single_flight",):
        for cache_state in sorted({item.cache_state for item in observations if item.scenario == scenario}):
            repeats = sorted({item.note for item in observations if item.scenario == scenario and item.cache_state == cache_state})
            for repeat in repeats:
                items = [
                    item
                    for item in observations
                    if item.scenario == scenario and item.cache_state == cache_state and item.note == repeat
                ]
                ok = [item for item in items if item.is_ok]
                known = [item.upstream_requests for item in ok if item.upstream_requests is not None]
                rows.append(
                    {
                        "variant": cache_state,
                        "repeat": repeat,
                        "parcel_id": items[0].parcel_id if items else "",
                        "concurrent_requests": len(items),
                        "n_ok": len(ok),
                        "upstream_total": sum(known) if known else None,
                        "upstream_per_request": [item.upstream_requests for item in ok],
                        "distinct_analysis_ids": len({item.analysis_id for item in ok if item.analysis_id is not None}),
                        "client_ms_max": latency_stats(item.client_ms for item in ok)["max"],
                        "client_ms_p50": latency_stats(item.client_ms for item in ok)["p50"],
                    }
                )
    return rows


def build_results(
    observations: Sequence[Observation],
    *,
    meta: Mapping[str, Any],
) -> dict[str, Any]:
    """Pełny wynik (``results.json``): ``meta`` z ``run`` + wszystko, co da się policzyć z ``observations.csv``."""
    summary = summarize(observations)
    budget = meta.get("conditions", {}).get("ru_pog_request_budget")
    cold_all = next((row for row in summary if row["scenario"] == "cold" and row["scope"] == "all"), None)
    recommendations: dict[str, Any] = {}
    for row in summary:
        if row["scope"] == "all" and row["scenario"] in ("cold", "warm", "pdf"):
            recommendations[f"{row['scenario']}:{row['cache_state']}"] = {
                "p95_ms": row["client_ms_ok"]["p95"],
                "max_ms": row["client_ms_ok"]["max"],
                "recommended_budget_s": recommend_budget_s(row["client_ms_ok"]),
            }
    return {
        "kind": REPORT_KIND,
        "schema_version": SCHEMA_VERSION,
        "meta": dict(meta),
        "counts": {
            "observations": len(observations),
            "ok": sum(1 for item in observations if item.is_ok),
            "errors": sum(1 for item in observations if not item.is_ok),
            "by_scenario": dict(sorted(Counter(item.scenario for item in observations).items())),
        },
        "summary": summary,
        "stages": stage_decomposition(observations),
        "upstream_by_host": [row for scenario in ("cold", "warm", "pdf") for row in upstream_by_host(observations, scenario)],
        "pog_budget": pog_budget_rows(observations, budget),
        "single_flight": single_flight_rows(observations),
        "time_budget_recommendations": recommendations,
        "reliability_note": (
            f"p95 z n < {MIN_RELIABLE_P95_SAMPLES} obserwacji jest oszacowaniem ograniczonym przez maksimum; "
            "liczności w tabelach są pełne (n, n_ok, n_error)."
        ),
        "cold_all_present": cold_all is not None,
    }


# --- Tabele ------------------------------------------------------------------------------------------------------------


def _flat_summary_row(row: Mapping[str, Any]) -> dict[str, Any]:
    ok, allv = row["client_ms_ok"], row["client_ms_all"]
    up = row["upstream_requests"]
    return {
        "scenario": row["scenario"],
        "cache_state": row["cache_state"],
        "scope": row["scope"],
        "group": row["group"],
        "n": row["n"],
        "n_ok": row["n_ok"],
        "n_error": row["n_error"],
        "errors": ";".join(f"{k}={v}" for k, v in row["errors"].items()),
        "ok_p50_ms": ok["p50"],
        "ok_p95_ms": ok["p95"],
        "ok_max_ms": ok["max"],
        "all_p50_ms": allv["p50"],
        "all_p95_ms": allv["p95"],
        "all_max_ms": allv["max"],
        "server_p50_ms": row["server_ms_ok"]["p50"],
        "upstream_min": up["min"],
        "upstream_p50": up["p50"],
        "upstream_max": up["max"],
        "upstream_total": up["total"],
        "upstream_excl_lookup_max": row["upstream_excluding_lookup"]["max"],
        "upstream_excl_lookup_total": row["upstream_excluding_lookup"]["total"],
        "bytes_p50": row["response_bytes"]["p50"],
        "bytes_max": row["response_bytes"]["max"],
    }


def write_table_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: ("" if value is None else value) for key, value in row.items()})


def _ms(value: object) -> str:
    return "—" if value is None else f"{float(value):,.0f}".replace(",", " ")  # type: ignore[arg-type]


def _num(value: object) -> str:
    if value is None:
        return "—"
    number = float(value)  # type: ignore[arg-type]
    return str(int(number)) if number == int(number) else f"{number:.1f}"


def render_markdown(results: Mapping[str, Any]) -> str:
    """``summary.md``: tabele generowane z ``results.json`` (jedyne źródło liczb w README)."""
    meta = results["meta"]
    lines: list[str] = [
        f"# Wyniki pomiaru wydajności — {meta.get('label', '')}",
        "",
        f"Tryb: **{meta.get('mode')}**, ziarno: {meta.get('seed')}, data: {meta.get('started_at', '')[:19]}Z, "
        f"obserwacji: {results['counts']['observations']} (udanych {results['counts']['ok']}, błędów {results['counts']['errors']}).",
        "",
        "Czasy w ms z perspektywy klienta (do ostatniego bajtu odpowiedzi). `ok` = tylko obserwacje udane; `n_err` = błędy i "
        "przekroczenia czasu, liczone osobno (nie są usuwane). p95 przy n < 20 jest oszacowaniem ograniczonym przez max.",
        "",
        "## Statystyki per scenariusz",
        "",
        "| scenariusz | stan cache | zakres | grupa | n | n_ok | n_err | p50 | p95 | max | żądania upstream (min/p50/max) | w tym poza identyfikacją (max) | bajty p50 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in results["summary"]:
        if row["scope"] == "parcel":
            continue
        up = row["upstream_requests"]
        lines.append(
            f"| {row['scenario']} | {row['cache_state'] or '—'} | {row['scope']} | {row['group']} | {row['n']} | {row['n_ok']} | "
            f"{row['n_error']} | {_ms(row['client_ms_ok']['p50'])} | {_ms(row['client_ms_ok']['p95'])} | "
            f"{_ms(row['client_ms_ok']['max'])} | {_num(up['min'])}/{_num(up['p50'])}/{_num(up['max'])} | "
            f"{_num(row['upstream_excluding_lookup']['max'])} | {_ms(row['response_bytes']['p50'])} |"
        )
    lines += ["", "## Statystyki per działka", "", "| scenariusz | stan cache | działka | n | n_ok | n_err | p50 | p95 | max | upstream p50 | bajty p50 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for row in results["summary"]:
        if row["scope"] != "parcel":
            continue
        lines.append(
            f"| {row['scenario']} | {row['cache_state'] or '—'} | {row['group']} | {row['n']} | {row['n_ok']} | {row['n_error']} | "
            f"{_ms(row['client_ms_ok']['p50'])} | {_ms(row['client_ms_ok']['p95'])} | {_ms(row['client_ms_ok']['max'])} | "
            f"{_num(row['upstream_requests']['p50'])} | {_ms(row['response_bytes']['p50'])} |"
        )
    errors = [row for row in results["summary"] if row["scope"] == "all" and row["n_error"]]
    lines += ["", "## Błędy i przekroczenia czasu (osobna statystyka)", ""]
    if errors:
        lines += ["| scenariusz | stan cache | n | n_err | klasy |", "|---|---|---|---|---|"]
        lines += [f"| {r['scenario']} | {r['cache_state'] or '—'} | {r['n']} | {r['n_error']} | {r['errors']} |" for r in errors]
    else:
        lines.append("Brak błędów ani przekroczeń czasu w tym przebiegu.")
    stages = results.get("stages", [])
    lines += ["", "## Rozbicie na etapy (mediana ms; etapy mogą się nakładać)", ""]
    if stages:
        lines += ["| scenariusz | działka | etap | rodzaj | n | mediana | max | wejść/żądanie | żądań upstream (mediana) |", "|---|---|---|---|---|---|---|---|---|"]
        for row in sorted(stages, key=lambda r: (r["scenario"], r["parcel_id"], -r["median_ms"])):
            lines.append(
                f"| {row['scenario']} | {row['parcel_id']} | {row['stage']} | {row['kind']} | {row['n_observations']}/{row['n_total']} | "
                f"{_ms(row['median_ms'])} | {_ms(row['max_ms'])} | {_num(row['entries_per_request'])} | {_num(row['upstream_requests_median'])} |"
            )
    else:
        lines.append("Brak danych o etapach (backend bez `REQUEST_TIMING_ENABLED=true`).")
    hosts = results.get("upstream_by_host", [])
    if hosts:
        lines += ["", "## Żądania wychodzące per host (mediana na żądanie)", "", "| scenariusz | host | żądań (mediana) | żądań (max) | czas do nagłówków, ms (mediana) |", "|---|---|---|---|---|"]
        lines += [
            f"| {h['scenario']} | {h['host']} | {_num(h['requests_median'])} | {h['requests_max']} | {_ms(h['time_ms_median'])} |"
            for h in hosts
        ]
    budget_rows = results.get("pog_budget", [])
    if budget_rows:
        lines += ["", "## Budżet zapytań POG RU (żądania w etapach `pog_ru_discovery` + `pog_vector_fetch`, scenariusz cold)", "", "| działka | n | min | mediana | max | budżet | w budżecie |", "|---|---|---|---|---|---|---|"]
        lines += [
            f"| {b['parcel_id']} | {b['n']} | {b['requests_min']} | {_num(b['requests_median'])} | {b['requests_max']} | {_num(b['budget'])} | "
            f"{'—' if b['within_budget'] is None else ('tak' if b['within_budget'] else 'NIE')} |"
            for b in budget_rows
        ]
    flights = results.get("single_flight", [])
    if flights:
        lines += ["", "## Single-flight (N równoległych identycznych żądań `force_refresh=true`)", "", "| wariant | powtórzenie | działka | N | n_ok | żądania upstream łącznie | per żądanie | różnych analiz | czas p50 | czas max |", "|---|---|---|---|---|---|---|---|---|---|"]
        lines += [
            f"| {f['variant']} | {f['repeat']} | {f['parcel_id']} | {f['concurrent_requests']} | {f['n_ok']} | {_num(f['upstream_total'])} | "
            f"{f['upstream_per_request']} | {f['distinct_analysis_ids']} | {_ms(f['client_ms_p50'])} | {_ms(f['client_ms_max'])} |"
            for f in flights
        ]
    recommendations = results.get("time_budget_recommendations", {})
    if recommendations:
        lines += ["", "## Zalecany budżet czasu (max z 1,5 × p95 i max; zaokrąglenie w górę do 5 s)", "", "| scenariusz:stan | p95 ms | max ms | zalecany budżet s |", "|---|---|---|---|"]
        lines += [f"| {k} | {_ms(v['p95_ms'])} | {_ms(v['max_ms'])} | {_num(v['recommended_budget_s'])} |" for k, v in recommendations.items()]
    not_measured = meta.get("not_measured", [])
    if not_measured:
        lines += ["", "## Niemierzalne", ""]
        lines += [f"* **{item['scenario']}** — {item['reason']}" for item in not_measured]
    lines.append("")
    return "\n".join(lines)


# --- Wykresy SVG (czysty Python) ---------------------------------------------------------------------------------------

#: Paleta bezpieczna dla daltonistów (Okabe–Ito); informacja nigdy nie opiera się wyłącznie na kolorze (etykiety wartości).
SERIES_COLORS = ("#0072B2", "#E69F00", "#6B6B6B")
_TEXT = "#222222"
_GRID = "#D0D0D0"


def _fmt_axis(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ")


def svg_grouped_hbars(
    title: str,
    subtitle: str,
    rows: Sequence[tuple[str, Sequence[tuple[str, float | None]]]],
    *,
    unit: str,
    log_scale: bool = False,
) -> str:
    """Poziomy wykres słupkowy grupowany: wiersz = kategoria, słupki = serie (np. p50, p95, max). Wartość ``None`` = brak danych."""
    series_names: list[str] = []
    for _, values in rows:
        for name, _value in values:
            if name not in series_names:
                series_names.append(name)
    all_values = [v for _, values in rows for _, v in values if v is not None and v > 0]
    maximum = max(all_values) if all_values else 1.0
    minimum = min(all_values) if all_values else 1.0
    label_w, plot_w, bar_h, gap, group_gap = 330, 520, 14, 3, 14
    top, left = 70, label_w
    group_h = len(series_names) * (bar_h + gap)
    height = top + len(rows) * (group_h + group_gap) + 50
    width = label_w + plot_w + 90

    if log_scale:
        lo = 10 ** math.floor(math.log10(max(minimum, 1.0)))
        hi = 10 ** math.ceil(math.log10(max(maximum, lo * 10)))

        def scale(value: float) -> float:
            return plot_w * (math.log10(max(value, lo)) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))

        ticks = [lo * 10**i for i in range(int(math.log10(hi / lo)) + 1)]
    else:
        hi = maximum * 1.05

        def scale(value: float) -> float:
            return plot_w * value / hi

        step = 10 ** math.floor(math.log10(hi / 4)) if hi > 0 else 1
        ticks = [step * i for i in range(int(hi / step) + 1)]

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
        f'aria-label="{escape(title)}" font-family="DejaVu Sans, Arial, sans-serif" font-size="11">',
        f"<title>{escape(title)}</title>",
        f'<rect width="{width}" height="{height}" fill="#FFFFFF"/>',
        f'<text x="10" y="20" font-size="14" font-weight="bold" fill="{_TEXT}">{escape(title)}</text>',
        f'<text x="10" y="38" fill="{_TEXT}">{escape(subtitle)}</text>',
    ]
    for index, name in enumerate(series_names):  # legenda
        x = 10 + index * 90
        out.append(f'<rect x="{x}" y="46" width="10" height="10" fill="{SERIES_COLORS[index % len(SERIES_COLORS)]}"/>')
        out.append(f'<text x="{x + 14}" y="55" fill="{_TEXT}">{escape(name)}</text>')
    for tick in ticks:
        x = left + scale(tick)
        out.append(f'<line x1="{x:.1f}" y1="{top - 6}" x2="{x:.1f}" y2="{height - 40}" stroke="{_GRID}" stroke-width="1"/>')
        out.append(f'<text x="{x:.1f}" y="{height - 26}" text-anchor="middle" fill="{_TEXT}">{_fmt_axis(tick)}</text>')
    axis_label = f"{unit}{' (skala logarytmiczna)' if log_scale else ''}"
    out.append(f'<text x="{left + plot_w / 2:.0f}" y="{height - 8}" text-anchor="middle" fill="{_TEXT}">{escape(axis_label)}</text>')
    for row_index, (label, values) in enumerate(rows):
        y0 = top + row_index * (group_h + group_gap)
        out.append(f'<text x="{label_w - 8}" y="{y0 + group_h / 2 + 4:.1f}" text-anchor="end" fill="{_TEXT}">{escape(label)}</text>')
        for series_index, name in enumerate(series_names):
            value = dict(values).get(name)
            y = y0 + series_index * (bar_h + gap)
            color = SERIES_COLORS[series_index % len(SERIES_COLORS)]
            if value is None:
                out.append(f'<text x="{left + 4}" y="{y + bar_h - 3}" fill="#777777">brak danych</text>')
                continue
            length = max(scale(value), 1.0)
            out.append(f'<rect x="{left}" y="{y}" width="{length:.1f}" height="{bar_h}" fill="{color}"/>')
            out.append(f'<text x="{left + length + 4:.1f}" y="{y + bar_h - 3}" fill="{_TEXT}">{_fmt_axis(value)}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def build_charts(results: Mapping[str, Any]) -> dict[str, str]:
    """Nazwa pliku → SVG; wyłącznie z ``results`` (a więc z CSV/JSON)."""
    charts: dict[str, str] = {}
    mode = results["meta"].get("mode", "")
    summary = results["summary"]

    def latency_rows(scenarios: Sequence[str], scope: str = "parcel") -> list[tuple[str, list[tuple[str, float | None]]]]:
        rows: list[tuple[str, list[tuple[str, float | None]]]] = []
        for row in summary:
            if row["scenario"] in scenarios and row["scope"] == scope and row["n_ok"]:
                stats = row["client_ms_ok"]
                label = f"{row['scenario']}:{row['cache_state'] or '-'} {row['group']} (n={row['n_ok']}" + (f", err={row['n_error']})" if row["n_error"] else ")")
                rows.append((label, [("p50", stats["p50"]), ("p95", stats["p95"]), ("max", stats["max"])]))
        return rows

    rows = latency_rows(("cold", "warm"))
    if rows:
        charts["chart-analyze-latency.svg"] = svg_grouped_hbars(
            f"POST /analyze: zimny start (force_refresh) i cache ({mode})",
            "Czas odpowiedzi klienta, tylko obserwacje udane; błędy w osobnej tabeli. Skala logarytmiczna.",
            rows,
            unit="ms",
            log_scale=True,
        )
    rows = latency_rows(("pdf",))
    if rows:
        charts["chart-pdf-latency.svg"] = svg_grouped_hbars(f"Raport PDF ({mode})", "GET /report/{id}, czas klienta, obserwacje udane.", rows, unit="ms")
    tile_rows = latency_rows(("mvt",), scope="all")
    if tile_rows:
        charts["chart-mvt-tiles.svg"] = svg_grouped_hbars(
            f"Kafle MVT POG: chybienie, trafienie, 304 ({mode})",
            "Stan cache z nagłówka X-Tile-Cache; 304 = rewalidacja ETag. Skala logarytmiczna.",
            tile_rows,
            unit="ms",
            log_scale=True,
        )
    cold_stages = [row for row in results.get("stages", []) if row["scenario"] == "cold" and row["kind"] != "wrapper"]
    if cold_stages:
        parcels = sorted({row["parcel_id"] for row in cold_stages})
        top_names: list[str] = []
        for parcel in parcels:
            ranked = sorted((r for r in cold_stages if r["parcel_id"] == parcel), key=lambda r: -r["median_ms"])[:6]
            for item in ranked:
                if item["stage"] not in top_names:
                    top_names.append(item["stage"])
        stage_rows: list[tuple[str, list[tuple[str, float | None]]]] = []
        for name in top_names:
            values: list[tuple[str, float | None]] = []
            for parcel in parcels[:3]:
                match = next((r for r in cold_stages if r["parcel_id"] == parcel and r["stage"] == name), None)
                values.append((parcel, match["median_ms"] if match else None))
            stage_rows.append((f"{name} [{STAGE_KINDS.get(name, 'other')}]", values))
        charts["chart-stage-decomposition.svg"] = svg_grouped_hbars(
            f"Rozbicie czasu zimnej analizy na etapy ({mode})",
            "Mediana czasu etapu (ms); etapy równoległe nakładają się, więc nie sumują się do czasu żądania. Do 3 działek.",
            stage_rows,
            unit="ms",
        )
    flights = results.get("single_flight", [])
    if flights:
        grouped: dict[str, list[float]] = {}
        for flight in flights:
            if flight["upstream_total"] is not None:
                grouped.setdefault(flight["variant"], []).append(float(flight["upstream_total"]))
        rows_sf = [(f"{variant} (N={flights[0]['concurrent_requests']})", [("żądań upstream łącznie (mediana)", percentile(values, 0.5))]) for variant, values in sorted(grouped.items())]
        if rows_sf:
            charts["chart-single-flight.svg"] = svg_grouped_hbars(
                f"Single-flight: żądania wychodzące przy N równoległych żądaniach ({mode})",
                "Suma żądań wychodzących wszystkich N żądań dla tej samej działki.",
                rows_sf,
                unit="liczba żądań",
            )
    return charts


# --- Zapis i odtwarzanie ----------------------------------------------------------------------------------------------


def write_outputs(output_dir: Path, observations: Sequence[Observation], meta: Mapping[str, Any]) -> dict[str, Any]:
    """Zapisuje ``observations.csv`` (jeśli to ``run``), ``results.json``, tabele i wykresy. Zwraca ``results``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    results = build_results(observations, meta=meta)
    (output_dir / RESULTS_FILE).write_text(json.dumps(results, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_table_csv(output_dir / SUMMARY_CSV_FILE, [_flat_summary_row(row) for row in results["summary"]])
    write_table_csv(output_dir / STAGES_CSV_FILE, results["stages"])
    (output_dir / SUMMARY_MD_FILE).write_text(render_markdown(results), encoding="utf-8")
    for stale in output_dir.glob("chart-*.svg"):
        stale.unlink()
    for name, svg in build_charts(results).items():
        (output_dir / name).write_text(svg, encoding="utf-8")
    return results


def regenerate(input_dir: Path, output_dir: Path | None = None) -> dict[str, Any]:
    """Odtwarza tabele i wykresy z ``observations.csv`` + ``results.json`` (jedynie ``meta`` jest brane z JSON)."""
    results_path = input_dir / RESULTS_FILE
    if not results_path.is_file():
        raise BenchmarkError(f"Brak pliku wyniku: {results_path}")
    meta = json.loads(results_path.read_text(encoding="utf-8")).get("meta", {})
    observations = read_observations(input_dir / OBSERVATIONS_FILE)
    target = output_dir or input_dir
    if target != input_dir:
        write_observations(target / OBSERVATIONS_FILE, observations)
    return write_outputs(target, observations, meta)


# --- Pomiar (sieć) ----------------------------------------------------------------------------------------------------


@dataclass
class ParcelContext:
    parcel_id: str
    stratum: str
    analysis_id: int | None = None
    token: str | None = field(default=None, repr=False)
    lon: float | None = None
    lat: float | None = None


def stratum_of(parcel_id: str) -> str:
    """``local_pog`` — gmina zasilona lokalnym POG w demo; ``external`` — pozostałe (POG z usług zewnętrznych albo brak)."""
    return "local_pog" if parcel_id.split("_", 1)[0].startswith(LOCAL_POG_TERC_PREFIXES) else "external"


def select_parcels(requested: Sequence[str] | None, manifest: Path | None, count: int | None, seed: int) -> list[str]:
    """Stała lista (domyślna ``DEFAULT_PARCELS`` albo ``--parcels``); ``--random-parcels N`` losuje z korpusu deterministycznie."""
    if count is None:
        return list(requested) if requested else list(DEFAULT_PARCELS)
    if manifest is None or not manifest.is_file():
        raise BenchmarkError(f"Brak manifestu korpusu: {manifest}")
    cases = json.loads(manifest.read_text(encoding="utf-8"))["cases"]
    identifiers = sorted(str(case["parcel_identifier"]) for case in cases)
    if count > len(identifiers):
        raise BenchmarkError(f"Korpus ma {len(identifiers)} działek, żądano {count}")
    return sorted(random.Random(seed).sample(identifiers, count))


def tile_xy(lon: float, lat: float, zoom: int) -> tuple[int, int]:
    """Numer kafla XYZ (Web Mercator) dla WGS84."""
    n = 2**zoom
    x = int((lon + 180.0) / 360.0 * n)
    lat_rad = math.radians(lat)
    y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def geojson_center(geometry: Mapping[str, Any]) -> tuple[float, float] | None:
    """Środek obwiedni współrzędnych GeoJSON (Feature albo geometria; lon, lat)."""
    if isinstance(geometry.get("geometry"), Mapping):  # Feature (tak zwraca API: ``parcel.geometry_geojson``)
        return geojson_center(geometry["geometry"])
    coords: list[tuple[float, float]] = []

    def walk(node: Any) -> None:
        if isinstance(node, list) and node and isinstance(node[0], (int, float)):
            coords.append((float(node[0]), float(node[1])))
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(geometry.get("coordinates"))
    if not coords:
        return None
    lons, lats = [c[0] for c in coords], [c[1] for c in coords]
    return (min(lons) + max(lons)) / 2.0, (min(lats) + max(lats)) / 2.0


def neighbour_tiles(x: int, y: int, zoom: int, rng: random.Random, count: int) -> list[tuple[int, int]]:
    """Kafel działki i ``count - 1`` sąsiadów z otoczenia 3×3 (wybór deterministyczny z ``rng``): każdy kafel to osobne chybienie."""
    n = 2**zoom
    ring = [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if (dx, dy) != (0, 0) and 0 <= x + dx < n and 0 <= y + dy < n]
    rng.shuffle(ring)
    return [(x, y), *ring[: max(count - 1, 0)]]


class Runner:
    """Wykonuje żądania i zbiera obserwacje; cała sieć jest tutaj (reszta modułu jest czysta)."""

    def __init__(self, client: Any, *, mode: str, pause_seconds: float, log: Any = None, sink: Path | None = None) -> None:
        self.client = client
        self.sink = sink
        self.mode = mode
        self.pause_seconds = pause_seconds
        self.observations: list[Observation] = []
        self._lock = threading.Lock()
        self._log = log or (lambda message: print(message, file=sys.stderr, flush=True))

    def log(self, message: str) -> None:
        self._log(message)

    def request(
        self,
        scenario: str,
        method: str,
        path: str,
        *,
        parcel: ParcelContext | None = None,
        seq: int = 0,
        cache_state: str = "",
        json_body: Any = None,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        note: str = "",
        tile: str = "",
        client: Any = None,
        pause: bool = True,
    ) -> tuple[Observation, Any]:
        import httpx  # lokalnie: testy czystych funkcji nie wymagają sieci

        active = client or self.client
        observation = Observation(
            scenario=scenario,
            mode=self.mode,
            parcel_id=parcel.parcel_id if parcel else "",
            stratum=parcel.stratum if parcel else "",
            seq=seq,
            cache_state=cache_state,
            method=method,
            path=path,
            started_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            note=note,
            tile=tile,
        )
        response = None
        error: BaseException | None = None
        started = time.perf_counter()
        try:
            response = active.request(method, path, json=json_body, params=params, headers=headers)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            error = exc
        observation.client_ms = round((time.perf_counter() - started) * 1000.0, 1)
        body: Any = None
        body_valid = True
        if response is not None:
            observation.http_status = response.status_code
            observation.response_bytes = len(response.content)
            timing = parse_server_timing(response.headers.get("server-timing"))
            if timing is not None:
                observation.server_ms = timing["app_ms"]
                observation.stages = timing["stages"]
            trace = parse_upstream_trace(response.headers.get("x-upstream-trace"))
            count_header = response.headers.get("x-upstream-requests")
            if trace is not None and count_header is not None:
                observation.upstream = trace
                observation.upstream_requests = int(count_header)
                observation.upstream_ms = round(sum(entry["ms"] for entry in trace), 1)
            observation.tile_cache = response.headers.get("x-tile-cache", "")
            features = response.headers.get("x-pog-tile-features")
            observation.tile_features = int(features) if features and features.isdigit() else None
            if "application/json" in response.headers.get("content-type", "") and response.content:
                try:
                    body = response.json()
                except ValueError:
                    body_valid = False
        else:
            observation.error_class = type(error).__name__ if error else ""
        observation.outcome = classify_outcome(observation.http_status, error, body_valid=body_valid)
        if isinstance(body, dict):
            status = body.get("status")
            observation.analysis_status = status if isinstance(status, str) else ""
            analysis_id = body.get("analysis_id")
            observation.analysis_id = analysis_id if isinstance(analysis_id, int) else None
        with self._lock:
            self.observations.append(observation)
            if self.sink is not None:
                append_observation(self.sink, observation)
        if pause and self.pause_seconds > 0:
            time.sleep(self.pause_seconds)
        return observation, (body if body is not None else response)

    # -- scenariusze ---------------------------------------------------------------------------------------------

    def analyze(self, parcel: ParcelContext, *, scenario: str, seq: int, cache_state: str, force: bool, note: str = "", client: Any = None, pause: bool = True) -> Observation:
        observation, body = self.request(
            scenario,
            "POST",
            "/analyze",
            parcel=parcel,
            seq=seq,
            cache_state=cache_state,
            json_body={"method": "parcel_id", "parcel_identifier": parcel.parcel_id},
            params={"force_refresh": "true", "wait": "true"} if force else {"wait": "true"},  # #338: synchronicznie
            note=note,
            client=client,
            pause=pause,
        )
        if observation.is_ok and isinstance(body, dict):
            parcel.analysis_id = body.get("analysis_id") or parcel.analysis_id
            parcel.token = body.get("access_token") or parcel.token
            geometry = (body.get("parcel") or {}).get("geometry_geojson")
            center = geojson_center(geometry) if isinstance(geometry, dict) else None
            if center is not None:
                parcel.lon, parcel.lat = center
        return observation

    def run_cold(self, parcels: Sequence[ParcelContext], samples: int, restart: Any = None) -> None:
        for parcel in parcels:
            if restart is not None:
                restart()
            for seq in range(1, samples + 1):
                # Stan cache jest ten sam (``force_refresh``); pierwsza próba po restarcie ma znacznik ``process_cold`` w ``note``.
                note = "process_cold" if (restart is not None and seq == 1) else ""
                observation = self.analyze(parcel, scenario="cold", seq=seq, cache_state="force_refresh", force=True, note=note)
                self.log(f"[cold] {parcel.parcel_id} #{seq}: {observation.outcome} {observation.client_ms} ms, upstream={observation.upstream_requests}")

    def run_warm(self, parcels: Sequence[ParcelContext], samples: int) -> None:
        for parcel in parcels:
            # Zawsze świeże wypełnienie tuż przed próbami: wynik ``partial`` jest w cache tylko 15 min, więc wynik z fazy ``cold``
            # mógł już wygasnąć. Jeśli cache jest świeży, to żądanie samo jest trafieniem; w przeciwnym razie liczy analizę.
            setup = self.analyze(parcel, scenario="setup", seq=0, cache_state="populate", force=False)
            self.log(f"[setup] {parcel.parcel_id}: {setup.outcome} {setup.client_ms} ms")
            for seq in range(1, samples + 1):
                observation = self.analyze(parcel, scenario="warm", seq=seq, cache_state="cache_hit", force=False)
                if observation.stages is not None and "analysis_singleflight" in observation.stages:
                    # Etap ``analysis_singleflight`` występuje tylko przy chybieniu cache: nie udajemy trafienia.
                    observation.cache_state = "cache_miss_unexpected"
                self.log(f"[warm] {parcel.parcel_id} #{seq}: {observation.outcome} {observation.client_ms} ms, upstream={observation.upstream_requests}")

    def run_pdf(self, parcels: Sequence[ParcelContext], samples: int) -> None:
        for parcel in parcels:
            if parcel.analysis_id is None or parcel.token is None:
                self.analyze(parcel, scenario="setup", seq=0, cache_state="populate", force=False)
            if parcel.analysis_id is None or parcel.token is None:
                self.log(f"[pdf] {parcel.parcel_id}: brak analysis_id/tokenu — pominięto (nie jest to wynik 0)")
                continue
            for seq in range(1, samples + 1):
                observation, _ = self.request(
                    "pdf",
                    "GET",
                    f"/report/{parcel.analysis_id}",
                    parcel=parcel,
                    seq=seq,
                    cache_state="snapshot",
                    headers={"X-Analysis-Token": parcel.token},
                )
                self.log(f"[pdf] {parcel.parcel_id} #{seq}: {observation.outcome} {observation.client_ms} ms, {observation.response_bytes} B")

    def run_mvt(self, parcels: Sequence[ParcelContext], samples: int, rng: random.Random) -> None:
        observation, body = self.request("setup", "GET", "/api/v1/map/pog/state", cache_state="state", pause=False)
        if not observation.is_ok or not isinstance(body, dict) or "state_id" not in body:
            self.log(f"[mvt] brak stanu POG ({observation.outcome}) — kafle niemierzalne")
            return
        state_id = int(body["state_id"])
        for parcel in parcels:
            if parcel.lon is None or parcel.lat is None:
                self.analyze(parcel, scenario="setup", seq=0, cache_state="populate", force=False)
            if parcel.lon is None or parcel.lat is None:
                self.log(f"[mvt] {parcel.parcel_id}: brak współrzędnych — pominięto")
                continue
            for zoom in MVT_ZOOMS:
                px, py = tile_xy(parcel.lon, parcel.lat, zoom)
                tiles = neighbour_tiles(px, py, zoom, rng, count=3)
                for tx, ty in tiles:
                    path = f"/api/v1/map/pog/states/{state_id}/{zoom}/{tx}/{ty}.mvt"
                    label = f"{zoom}/{tx}/{ty}"
                    first, _ = self.request("mvt", "GET", path, parcel=parcel, seq=1, cache_state="first_request", tile=label, pause=False)
                    etag = None
                    for seq in range(2, samples + 2):
                        hit, _ = self.request("mvt", "GET", path, parcel=parcel, seq=seq, cache_state="repeat_request", tile=label, pause=False)
                    # rewalidacja ETag (przeglądarka): odpowiedź 304 bez treści
                    etag = self._etag(path)
                    if etag:
                        self.request("mvt", "GET", path, parcel=parcel, seq=1, cache_state="revalidate_304", tile=label, headers={"If-None-Match": etag}, pause=False)
                    self.log(f"[mvt] {label}: first={first.tile_cache or first.outcome} {first.client_ms} ms ({first.response_bytes} B), repeat={hit.tile_cache} {hit.client_ms} ms")

    def _etag(self, path: str) -> str | None:
        try:
            response = self.client.get(path)
        except Exception:  # noqa: BLE001 - pomocnicze pobranie ETag; brak = pomijamy 304
            return None
        return response.headers.get("etag")

    def run_address(self, queries: Sequence[str], samples: int) -> None:
        for query in queries:
            for seq in range(1, samples + 1):
                observation, body = self.request("address", "GET", "/api/v1/search/addresses", seq=seq, cache_state="local_index", params={"q": query}, note=query)
                count = len(body.get("results", [])) if isinstance(body, dict) else None
                self.log(f"[address] {query!r} #{seq}: {observation.outcome} {observation.client_ms} ms, wyników={count}")

    def run_single_flight(self, parcel: ParcelContext, concurrency: int, repeats: int, *, variant: str, client_factory: Any) -> None:
        for repeat in range(1, repeats + 1):
            barrier = threading.Barrier(concurrency)
            threads: list[threading.Thread] = []

            def worker(index: int, repeat: int = repeat) -> None:
                client = client_factory()
                try:
                    barrier.wait(timeout=30)
                    self.analyze(parcel, scenario="single_flight", seq=index, cache_state=variant, force=True, note=f"r{repeat}", client=client, pause=False)
                finally:
                    client.close()

            for index in range(1, concurrency + 1):
                thread = threading.Thread(target=worker, args=(index,), daemon=True)
                threads.append(thread)
                thread.start()
            for thread in threads:
                thread.join()
            group = [o for o in self.observations if o.scenario == "single_flight" and o.cache_state == variant and o.note == f"r{repeat}"]
            self.log(f"[single_flight:{variant}] {parcel.parcel_id} r{repeat}: upstream={[o.upstream_requests for o in group]} ids={[o.analysis_id for o in group]}")
            if self.pause_seconds > 0:
                time.sleep(self.pause_seconds)


def collect_environment(image_refs: Sequence[str]) -> dict[str, Any]:
    """Środowisko klienta pomiaru; obrazy serwera przez ``docker image inspect`` (najlepsze starania, brak = ``null``)."""

    def run(*command: str) -> str | None:
        try:
            return subprocess.run(command, check=True, capture_output=True, text=True, timeout=20).stdout.strip() or None
        except (OSError, subprocess.SubprocessError):
            return None

    environment: dict[str, Any] = {
        "client": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu_count": os.cpu_count(),
            "processor": platform.processor() or None,
        },
        "docker": {
            "server_version": run("docker", "version", "--format", "{{.Server.Version}}"),
            "server_arch": run("docker", "version", "--format", "{{.Server.Os}}/{{.Server.Arch}}"),
            "ncpu": run("docker", "info", "--format", "{{.NCPU}}"),
            "mem_total_bytes": run("docker", "info", "--format", "{{.MemTotal}}"),
        },
        "images": {ref: run("docker", "image", "inspect", "--format", "{{.Id}} {{.Created}}", ref) for ref in image_refs},
        "git": {
            "commit": run("git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"),
            "dirty": bool(run("git", "-C", str(REPO_ROOT), "status", "--porcelain", "--untracked-files=no")),
        },
    }
    try:
        import httpx

        environment["client"]["httpx"] = httpx.__version__
    except ImportError:  # pragma: no cover - httpx jest wymagany do run
        environment["client"]["httpx"] = None
    return environment


def fetch_counters(client: Any, admin_key: str | None) -> dict[str, Any] | None:
    """Liczniki ``GET /health/upstream`` (klucz administracyjny) albo ``None`` — nigdy 0 zamiast braku."""
    if not admin_key:
        return None
    try:
        response = client.get("/health/upstream", headers={"X-Admin-Key": admin_key})
        return dict(response.json().get("counters", {})) if response.status_code == 200 else None
    except Exception:  # noqa: BLE001 - liczniki są dodatkiem diagnostycznym
        return None


def counters_delta(before: Mapping[str, int] | None, after: Mapping[str, int] | None) -> dict[str, int] | None:
    if before is None or after is None:
        return None
    return {key: after[key] - before.get(key, 0) for key in sorted(after) if after[key] - before.get(key, 0) != 0}


def wait_ready(client: Any, timeout_s: float = 120.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if client.get("/health/ready").status_code == 200:
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1.0)
    return False


def run_benchmark(args: argparse.Namespace) -> int:
    import httpx

    timeout = httpx.Timeout(args.timeout, connect=10.0)

    def new_client(base_url: str | None = None) -> Any:
        return httpx.Client(base_url=(base_url or args.base_url).rstrip("/"), timeout=timeout)

    scenarios = [name.strip() for name in args.scenarios.split(",") if name.strip()]
    unknown = sorted(set(scenarios) - set(SCENARIOS))
    if unknown:
        raise BenchmarkError(f"Nieznane scenariusze: {unknown}; dostępne: {list(SCENARIOS)}")
    parcel_ids = select_parcels(args.parcels.split(",") if args.parcels else None, Path(args.manifest) if args.manifest else None, args.random_parcels, args.seed)
    rng = random.Random(args.seed)
    order = list(parcel_ids)
    if args.shuffle:
        rng.shuffle(order)
    parcels = [ParcelContext(parcel_id=item, stratum=stratum_of(item)) for item in order]
    client = new_client()
    if not wait_ready(client, 30):
        print(f"Backend {args.base_url} nie odpowiada na /health/ready.", file=sys.stderr)
        return EXIT_FAILED
    started_at = datetime.now(UTC)
    output_dir = Path(args.output_dir)
    sink = output_dir / OBSERVATIONS_FILE
    sink.unlink(missing_ok=True)  # świeży przebieg; obserwacje są dopisywane na bieżąco, a na końcu plik jest zapisany w całości
    runner = Runner(client, mode=args.mode, pause_seconds=args.pause_seconds, sink=sink)
    counters_before = fetch_counters(client, args.admin_key)

    def restart() -> None:
        if not args.restart_command:
            return
        runner.log(f"[restart] {args.restart_command}")
        subprocess.run(shlex.split(args.restart_command), check=True, timeout=300)
        time.sleep(2.0)
        if not wait_ready(client, 180):
            raise BenchmarkError("Backend nie wrócił po restarcie")

    restart_hook = restart if args.restart_command else None
    for scenario in SCENARIOS:
        if scenario not in scenarios:
            continue
        if scenario == "cold":
            runner.run_cold(parcels, args.samples, restart_hook)
        elif scenario == "warm":
            runner.run_warm(parcels, args.samples)
        elif scenario == "pdf":
            runner.run_pdf(parcels, args.samples)
        elif scenario == "mvt":
            runner.run_mvt(parcels, args.samples, rng)
        elif scenario == "address":
            runner.run_address(DEFAULT_ADDRESS_QUERIES, args.samples)
        elif scenario == "single_flight":
            target = parcels[0]
            runner.run_single_flight(target, args.sf_concurrency, args.sf_repeats, variant="singleflight_on", client_factory=new_client)
            if args.no_singleflight_url:
                runner.run_single_flight(
                    target, args.sf_concurrency, args.sf_repeats, variant="singleflight_off", client_factory=lambda: new_client(args.no_singleflight_url)
                )
            else:
                runner.log("[single_flight] brak --no-singleflight-url: wariant bez single-flight nie został zmierzony")
    counters_after = fetch_counters(client, args.admin_key)
    not_measured = [
        {
            "scenario": "async_analysis",
            "reason": "Analiza asynchroniczna (#338, Task 25.1) nie jest wdrożona — porównanie wariantu synchronicznego i asynchronicznego jest niemierzalne.",
        }
    ]
    if "single_flight" in scenarios and not args.no_singleflight_url:
        not_measured.append({"scenario": "single_flight_off", "reason": "Nie podano --no-singleflight-url (backend z ANALYSIS_SINGLEFLIGHT_ENABLED=false)."})
    instrumented = any(item.upstream_requests is not None for item in runner.observations)
    if not instrumented:
        not_measured.append({"scenario": "upstream_requests_and_stages", "reason": "Backend bez REQUEST_TIMING_ENABLED=true: brak nagłówków Server-Timing/X-Upstream-*."})
    meta = {
        "label": args.label or f"{args.mode} {started_at:%Y-%m-%d}",
        "mode": args.mode,
        "seed": args.seed,
        "started_at": started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "finished_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "conditions": {
            "base_url_host": args.base_url.split("//", 1)[-1].split("/", 1)[0],
            "scenarios": scenarios,
            "samples_per_parcel": args.samples,
            "parcels": [{"parcel_id": p.parcel_id, "stratum": p.stratum} for p in parcels],
            "pause_seconds": args.pause_seconds,
            "timeout_seconds": args.timeout,
            "restart_command_used": bool(args.restart_command),
            "single_flight": {"concurrency": args.sf_concurrency, "repeats": args.sf_repeats},
            "ru_pog_request_budget": args.ru_pog_budget,
            "mvt_zooms": list(MVT_ZOOMS),
            "instrumented": instrumented,
            "notes": args.note or [],
        },
        "environment": collect_environment(args.image_ref or []),
        "counters_before": counters_before,
        "counters_after": counters_after,
        # Po restarcie procesu liczniki zaczynają od zera, więc różnica przed/po byłaby bez znaczenia.
        "counters_delta": None if args.restart_command else counters_delta(counters_before, counters_after),
        "not_measured": not_measured,
    }
    write_observations(sink, runner.observations)
    results = write_outputs(output_dir, runner.observations, meta)
    failed = results["counts"]["errors"]
    print(json.dumps({"output_dir": str(output_dir), **results["counts"]}, ensure_ascii=False), file=sys.stdout)
    return EXIT_OK if not failed else EXIT_FAILED


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Badanie wydajności /analyze, PDF i kafli MVT (BK-605).")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Wykonaj pomiar i zapisz wyniki.")
    run.add_argument("--base-url", required=True)
    run.add_argument("--output-dir", required=True)
    run.add_argument("--mode", choices=["live", "frozen"], default="live", help="live = publiczne usługi; frozen = zamrożone odpowiedzi (tests/e2e_server.py).")
    run.add_argument("--label", default="")
    run.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Ziarno: kolejność działek (--shuffle), losowanie z korpusu, wybór sąsiednich kafli.")
    run.add_argument("--samples", type=int, default=DEFAULT_SAMPLES)
    run.add_argument("--scenarios", default=",".join(SCENARIOS))
    run.add_argument("--parcels", default="", help="Lista identyfikatorów po przecinku (domyślnie stała lista DEFAULT_PARCELS).")
    run.add_argument("--random-parcels", type=int, default=None, help="Zamiast stałej listy: N działek z korpusu wylosowanych z ziarnem.")
    run.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    run.add_argument("--shuffle", action="store_true", help="Przetasuj kolejność działek ziarnem.")
    run.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    run.add_argument("--pause-seconds", type=float, default=DEFAULT_PAUSE_SECONDS)
    run.add_argument("--restart-command", default="", help="Polecenie restartu backendu przed pierwszą próbą każdej działki (zimny proces).")
    run.add_argument("--no-singleflight-url", default="", help="Adres backendu z ANALYSIS_SINGLEFLIGHT_ENABLED=false (wariant porównawczy).")
    run.add_argument("--sf-concurrency", type=int, default=DEFAULT_SF_CONCURRENCY)
    run.add_argument("--sf-repeats", type=int, default=DEFAULT_SF_REPEATS)
    run.add_argument("--admin-key", default=os.environ.get("BENCHMARK_ADMIN_KEY", ""), help="Klucz X-Admin-Key do liczników /health/upstream (opcjonalnie).")
    run.add_argument("--ru-pog-budget", type=int, default=None, help="Wartość RU_POG_REQUEST_BUDGET działającego backendu (do tabeli budżetu).")
    run.add_argument("--image-ref", action="append", help="Obraz Dockera do zapisania w środowisku (powtarzalne).")
    run.add_argument("--note", action="append", help="Dowolna uwaga o warunkach (powtarzalne).")
    report = commands.add_parser("report", help="Odtwórz tabele i wykresy z observations.csv i results.json.")
    report.add_argument("--input-dir", required=True)
    report.add_argument("--output-dir", default="")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "report":
            results = regenerate(Path(args.input_dir), Path(args.output_dir) if args.output_dir else None)
            print(json.dumps({"input_dir": args.input_dir, **results["counts"]}, ensure_ascii=False))
            return EXIT_OK
        if args.samples < 1 or args.sf_concurrency < 2 or args.sf_repeats < 1:
            raise BenchmarkError("--samples >= 1, --sf-concurrency >= 2, --sf-repeats >= 1")
        return run_benchmark(args)
    except BenchmarkError as exc:
        print(f"Błąd: {exc}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
