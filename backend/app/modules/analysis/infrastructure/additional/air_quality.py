"""Adapter API GIOŚ — najbliższe stacje pomiarowe i ich bieżący indeks jakości powietrza (BK-805, klasa „jakość powietrza”).

Kontrakt potwierdzony 2026-11-05 (``docs/data_sources/additional_constraints.md``): ``station/findAll`` (288 stacji, współrzędne
WGS84, JSON-LD) oraz ``aqindex/getIndex/<id>`` (kategoria indeksu i kategorie wskaźników NO2/PM10/PM2.5/O3/SO2). API zwraca JSON-LD
przy domyślnym nagłówku ``Accept`` (``application/json`` daje HTTP 406). Wynik jest KONTEKSTEM punktowym: stacja nie opisuje działki,
a bieżący indeks nie jest średnią roczną. Lista stacji jest cache'owana w procesie (24 h), indeksy nie są cache'owane.
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from datetime import datetime, timezone
from typing import Any

from app.core.data_sources import DataSourceEntry
from app.modules.analysis.application.additional import AdditionalServiceError, AirFetch, AirStation
from app.modules.analysis.domain.additional import (
    AIR_STATION_COUNT,
    AIR_STATION_RADIUS_KM,
    REASON_CONTRACT_MISMATCH,
    REASON_SERVICE_ERROR,
    REASON_SERVICE_TIMEOUT,
)
from app.modules.imports.composition import OgcClient, OgcContractError, OgcError, OgcTransportError

RESOURCE_ROLE = "gios_rest"
STATIONS_TTL_SECONDS = 24 * 3600
_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")
POLLUTANTS = ("SO2", "NO2", "PM10", "PM2.5", "O3")
_EARTH_RADIUS_KM = 6371.0088

_cache_lock = threading.Lock()
_stations_cache: tuple[float, tuple[dict, ...], str] | None = None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def reset_cache() -> None:
    global _stations_cache
    with _cache_lock:
        _stations_cache = None


class GiosAirQualitySource:
    """Implementacja ``AirQualityPort`` dla zasobu ``gios_rest`` katalogu źródeł (adres bazowy ``…/pjp-api/v1/rest``)."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient, *, clock=time.monotonic) -> None:  # type: ignore[no-untyped-def]
        resources = [item for item in entry.resources if item.role == RESOURCE_ROLE]
        if len(resources) != 1:
            raise ValueError("Katalog źródeł musi mieć dokładnie jeden zasób gios_rest.")
        self._client = client
        self._base = resources[0].url.rstrip("/")
        self._clock = clock
        self.source_url: str = self._base

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role == RESOURCE_ROLE]

    def _get(self, path: str, params: dict[str, str] | None = None) -> tuple[dict, str | None]:
        try:
            result = self._client.fetch_resource(f"{self._base}/{path}", params=params or {}, operation=f"GIOS:{path.split('/')[0]}")
        except OgcContractError as exc:
            raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
        except OgcTransportError as exc:
            lowered = str(exc).casefold()
            raise AdditionalServiceError(REASON_SERVICE_TIMEOUT if any(m in lowered for m in _TIMEOUT_MARKERS) else REASON_SERVICE_ERROR, str(exc)) from exc
        except OgcError as exc:
            raise AdditionalServiceError(REASON_SERVICE_ERROR, str(exc)) from exc
        try:
            payload = json.loads(result.content)
        except (ValueError, RecursionError) as exc:
            raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, "Odpowiedź GIOŚ nie jest JSON-em.") from exc
        if not isinstance(payload, dict):
            raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, "Odpowiedź GIOŚ ma nieoczekiwany kształt.")
        return payload, result.source.content_hash

    def _stations(self) -> tuple[tuple[dict, ...], str | None, int]:
        global _stations_cache
        with _cache_lock:
            cached = _stations_cache
        if cached is not None and self._clock() - cached[0] < STATIONS_TTL_SECONDS:
            return cached[1], cached[2], 0
        payload, digest = self._get("station/findAll", {"size": "500", "page": "0"})
        rows = payload.get("Lista stacji pomiarowych")
        if not isinstance(rows, list):
            raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, "Brak listy stacji w odpowiedzi GIOŚ.")
        stations = tuple(row for row in rows if isinstance(row, dict))
        with _cache_lock:
            _stations_cache = (self._clock(), stations, digest or "")
        return stations, digest, 1

    def nearby(self, latitude: float, longitude: float) -> AirFetch:
        stations, stations_digest, requests = self._stations()
        ranked: list[tuple[float, dict]] = []
        for row in stations:
            try:
                lat, lon = float(row["WGS84 φ N"]), float(row["WGS84 λ E"])
            except (KeyError, TypeError, ValueError):
                continue
            distance = haversine_km(latitude, longitude, lat, lon)
            if distance <= AIR_STATION_RADIUS_KM:
                ranked.append((distance, row))
        ranked.sort(key=lambda item: (item[0], int(item[1].get("Identyfikator stacji") or 0)))
        hashes = [stations_digest] if stations_digest else []
        picked: list[AirStation] = []
        for distance, row in ranked[:AIR_STATION_COUNT]:
            station_id = int(row["Identyfikator stacji"])
            payload, digest = self._get(f"aqindex/getIndex/{station_id}")
            requests += 1
            if digest:
                hashes.append(digest)
            raw_index = payload.get("AqIndex")
            index: dict[str, Any] = raw_index if isinstance(raw_index, dict) else {}
            category = index.get("Nazwa kategorii indeksu")
            category = None if category in (None, "", "Brak indeksu") else str(category)
            pollutants = tuple((code, index.get(f"Nazwa kategorii indeksu dla wskaźnika {code}") or index.get(f"Nazwa kategorii indeksu dla wskażnika {code}")) for code in POLLUTANTS)
            picked.append(
                AirStation(
                    station_id=station_id, name=str(row.get("Nazwa stacji") or station_id), city=row.get("Nazwa miasta"), distance_km=round(distance, 2),
                    index_category=category, index_calculated_at=index.get("Data wykonania obliczeń indeksu"),
                    pollutant_categories=tuple((code, str(value) if value else None) for code, value in pollutants),
                )
            )
        return AirFetch(
            stations=tuple(picked), stations_in_radius=len(ranked), radius_km=AIR_STATION_RADIUS_KM, fetched_at=datetime.now(timezone.utc),
            source_url=self._base, artifact_sha256=hashlib.sha256("|".join(sorted(hashes)).encode()).hexdigest() if hashes else None,
            request_count=requests,
        )
