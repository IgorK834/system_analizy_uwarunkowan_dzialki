"""Adapter usługi WFS Ekoportalu (MKiŚ) — przecięcie działki ze strategicznymi mapami akustycznymi 2017 (BK-805, klasa „hałas”).

Kontrakt potwierdzony realnymi zapytaniami 2026-11-05 (``docs/data_sources/additional_constraints.md``): WFS 2.0.0, EPSG:2180 z
osiami (northing, easting) także w ``bbox``, poligony klas hałasu z atrybutami ``db_low``/``db_high`` (np. 55–59 dB), warstwy dla
głównych dróg, kolei i lotnisk oraz aglomeracji >100 tys. (drogi, koleje, lotnictwo, przemysł). Adres i warstwy pochodzą z zasobu
``noise_wfs`` katalogu źródeł.

Usługa jest wolna (pojedyncza warstwa 1–35 s), a poligony są duże (do kilku MB), dlatego: najpierw sprawdzane są warstwy Lden
(równolegle), a Lnight wyłącznie dla rodzajów źródeł, w których wystąpiło trafienie Lden (Lnight ≥ 50 dB pojawia się tam, gdzie
Lden ≥ 55 dB — założenie jawne w dokumentacji). Całość ma wspólny termin (``deadline_seconds``): warstwa, która go przekroczy, jest
„nie sprawdzona” (kod limitu czasu), a nie „brak przecięcia” — bez terminu dwie fazy po 45 s dawały analizę trwającą ok. 90 s.
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone

from shapely import from_wkt
from shapely.geometry.base import BaseGeometry

from app.core.data_sources import DataSourceEntry
from app.core.ru_contracts import RuContractError, parse_xml_root
from app.modules.analysis.application.additional import AdditionalServiceError, NoiseHit, OverlayFetch
from app.modules.analysis.domain.additional import (
    NOISE_LAYERS,
    NOISE_MAP_YEAR,
    REASON_CONTRACT_MISMATCH,
    REASON_SERVICE_ERROR,
    REASON_SERVICE_TIMEOUT,
    NoiseLayer,
)
from app.modules.analysis.infrastructure.gml_geometry import parse_geometry
from app.modules.imports.composition import OgcClient, OgcContractError, OgcError, OgcTransportError

RESOURCE_ROLE = "noise_wfs"
CACHE_CELL_M = 250.0  # zapytanie jest obwiednią działki rozszerzoną do siatki 250 m, więc sąsiednie działki dzielą wpis cache
CACHE_TTL_SECONDS = 7 * 24 * 3600.0  # mapy z 2017 r. są statyczne; tydzień ogranicza ryzyko przechowywania nieaktualnej odpowiedzi
CACHE_MAX_BYTES = 64 * 1024 * 1024
SRS_NAME = "urn:ogc:def:crs:EPSG::2180"
_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")
MAX_WORKERS = 7


class LayerCache:
    """Cache odpowiedzi warstw (surowe cechy GML) w pamięci procesu: LRU z limitem bajtów i TTL.

    Usługa Ekoportalu ma zimny start (warstwa głównych dróg: 35 s, po rozgrzaniu 8–9 s). Zapytanie, które nie zdążyło przed terminem
    analizy, dokańcza się w tle i zapisuje wynik tutaj — kolejna analiza tego obszaru dostaje go natychmiast zamiast „nie sprawdzono”.
    """

    def __init__(self, *, ttl_seconds: float = CACHE_TTL_SECONDS, max_bytes: int = CACHE_MAX_BYTES, clock=time.monotonic) -> None:  # type: ignore[no-untyped-def]
        self._ttl, self._max_bytes, self._clock = ttl_seconds, max_bytes, clock
        self._lock = threading.Lock()
        self._items: OrderedDict[tuple[str, str, str], tuple[float, list[bytes], str | None, int]] = OrderedDict()
        self._bytes = 0

    def get(self, key: tuple[str, str, str]) -> tuple[list[bytes], str | None] | None:
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            if self._clock() - item[0] > self._ttl:
                self._drop(key)
                return None
            self._items.move_to_end(key)
            return list(item[1]), item[2]

    def put(self, key: tuple[str, str, str], members: list[bytes], digest: str | None) -> None:
        size = sum(len(member) for member in members)
        if size > self._max_bytes:
            return  # pojedyncza odpowiedź większa niż cały cache — nie wypieramy nią reszty
        with self._lock:
            if key in self._items:
                self._drop(key)
            self._items[key] = (self._clock(), list(members), digest, size)
            self._bytes += size
            while self._bytes > self._max_bytes and self._items:
                self._drop(next(iter(self._items)))

    def _drop(self, key: tuple[str, str, str]) -> None:
        item = self._items.pop(key, None)
        if item is not None:
            self._bytes -= item[3]

    def __len__(self) -> int:
        return len(self._items)

    @property
    def size_bytes(self) -> int:
        return self._bytes


DEFAULT_CACHE = LayerCache()


def snapped_bbox(bounds: tuple[float, float, float, float], cell: float = CACHE_CELL_M) -> tuple[float, float, float, float]:
    """Obwiednia (E min, N min, E max, N max) rozszerzona na zewnątrz do siatki ``cell`` — zawsze obejmuje cały obiekt."""
    min_e, min_n, max_e, max_n = bounds
    return (
        math.floor(min_e / cell) * cell, math.floor(min_n / cell) * cell,
        max(math.ceil(max_e / cell) * cell, math.floor(min_e / cell) * cell + cell),
        max(math.ceil(max_n / cell) * cell, math.floor(min_n / cell) * cell + cell),
    )


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _int(raw: str | None) -> int | None:
    try:
        return int(float(raw)) if raw not in (None, "") else None
    except ValueError:
        return None


def parse_member(member_xml: bytes, layer: NoiseLayer, parcel: BaseGeometry) -> NoiseHit | None:
    """Trafienie z jednego poligonu klasy hałasu albo ``None``, gdy nie ma niezerowego przecięcia z działką."""
    try:
        root = parse_xml_root(member_xml)
    except RuContractError as exc:
        raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
    attributes = {_local(child.tag): (child.text or "").strip() or None for child in root if len(child) == 0}
    try:
        geometry = parse_geometry(root, holder_name="geom")
    except (ValueError, TypeError) as exc:
        raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, f"Niepoprawna geometria GML: {exc}") from exc
    if geometry is None or geometry.is_empty:
        raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, "Cecha mapy akustycznej bez geometrii.")
    if not geometry.is_valid:
        geometry = geometry.buffer(0)
    overlap = float(parcel.intersection(geometry).area)
    if overlap <= 0:
        return None
    area = float(parcel.area)
    return NoiseHit(
        source_kind=layer.source_kind, source_label=layer.source_label, indicator=layer.indicator, scope=layer.scope,
        db_low=_int(attributes.get("db_low")), db_high=_int(attributes.get("db_high")), map_year=NOISE_MAP_YEAR,
        overlap_sqm=overlap, overlap_share_pct=min(100.0, overlap / area * 100.0) if area > 0 else 0.0,
    )


class NoiseWfsSource:
    """Implementacja ``OverlayPort`` dla zasobu ``noise_wfs`` katalogu źródeł."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient, *, deadline_seconds: float = 40.0, clock=time.monotonic, cache: LayerCache | None = None) -> None:  # type: ignore[no-untyped-def]
        resources = [item for item in entry.resources if item.role == RESOURCE_ROLE]
        if len(resources) != 1:
            raise ValueError("Katalog źródeł musi mieć dokładnie jeden zasób noise_wfs.")
        declared = set(resources[0].type_names)
        self._layers = tuple(layer for layer in NOISE_LAYERS if layer.type_name in declared)
        if not self._layers:
            raise ValueError("Zasób noise_wfs nie deklaruje żadnej znanej warstwy mapy akustycznej.")
        self._client = client
        self._url = resources[0].url
        self._deadline_seconds = deadline_seconds
        self._clock = clock
        self._cache = DEFAULT_CACHE if cache is None else cache
        self.source_url: str = self._url

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role == RESOURCE_ROLE]

    def _query(self, layer: NoiseLayer, parcel: BaseGeometry, bbox: str) -> tuple[NoiseLayer, list[NoiseHit], str | None, str | None]:
        """(warstwa, trafienia, skrót odpowiedzi, kod błędu) — błąd jednej warstwy nie przerywa pozostałych.

        Odpowiedź (surowe cechy dla obwiedni na siatce) trafia do cache także wtedy, gdy analiza przestała już czekać na tę warstwę.
        """
        key = (self._url, layer.type_name, bbox)
        try:
            cached = self._cache.get(key)
            if cached is not None:
                members, digest = cached
            else:
                result = self._client.fetch_wfs(self._url, type_name=layer.type_name, srs_name=SRS_NAME, extra_params={"bbox": bbox})
                members, digest = list(result.features), result.source.content_hash
                self._cache.put(key, members, digest)
            hits = [hit for member in members if (hit := parse_member(member, layer, parcel)) is not None]
            return layer, hits, digest, None
        except AdditionalServiceError as exc:
            return layer, [], None, exc.reason_code
        except OgcContractError:
            return layer, [], None, REASON_CONTRACT_MISMATCH
        except OgcTransportError as exc:
            lowered = str(exc).casefold()
            return layer, [], None, REASON_SERVICE_TIMEOUT if any(m in lowered for m in _TIMEOUT_MARKERS) else REASON_SERVICE_ERROR
        except OgcError:
            return layer, [], None, REASON_SERVICE_ERROR

    def _run(self, layers: tuple[NoiseLayer, ...], parcel: BaseGeometry, bbox: str, deadline: float) -> list[tuple[NoiseLayer, list[NoiseHit], str | None, str | None]]:
        """Warstwy równolegle do wspólnego terminu; niedokończone są oznaczone kodem limitu czasu (wątki dokończą się same)."""
        if not layers:
            return []
        pool = ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(layers)))
        futures = {pool.submit(self._query, layer, parcel, bbox): layer for layer in layers}
        done, pending = wait(futures, timeout=max(0.0, deadline - self._clock()))
        pool.shutdown(wait=False, cancel_futures=True)
        results = [future.result() for future in done]
        results.extend((futures[future], [], None, REASON_SERVICE_TIMEOUT) for future in pending)
        order = {layer: index for index, layer in enumerate(layers)}
        return sorted(results, key=lambda item: order[item[0]])

    def intersections(self, parcel_wkt: str) -> OverlayFetch:
        parcel = from_wkt(parcel_wkt)
        if parcel.is_empty:
            raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, "Pusta geometria działki.")
        min_e, min_n, max_e, max_n = snapped_bbox(parcel.bounds)
        bbox = f"{min_n:.1f},{min_e:.1f},{max_n:.1f},{max_e:.1f},{SRS_NAME}"
        started = self._clock()
        first = self._run(tuple(layer for layer in self._layers if layer.indicator == "Lden"), parcel, bbox, started + self._deadline_seconds * 0.75)
        hit_kinds = {layer.source_kind for layer, hits, _, error in first if hits}
        failed_kinds = {layer.source_kind for layer, _, _, error in first if error}
        # Lnight: tylko tam, gdzie Lden dał trafienie, albo gdzie Lden się nie powiódł (nie wiemy, czy trafienia są).
        second_layers = tuple(layer for layer in self._layers if layer.indicator == "Lnight" and layer.source_kind in hit_kinds | failed_kinds)
        outcomes = first + self._run(second_layers, parcel, bbox, started + self._deadline_seconds)
        hits: list[NoiseHit] = [hit for _, layer_hits, _, _ in outcomes for hit in layer_hits]
        checked = tuple(layer.type_name.split(":")[-1] for layer, _, _, error in outcomes if error is None)
        failed = tuple((layer.type_name.split(":")[-1], error) for layer, _, _, error in outcomes if error is not None)
        skipped = [layer for layer in self._layers if layer.indicator == "Lnight" and layer not in second_layers]
        if not checked and failed:
            raise AdditionalServiceError(failed[0][1], "Żadna warstwa mapy akustycznej nie odpowiedziała poprawnie.")
        hashes = sorted(digest for _, _, digest, _ in outcomes if digest)
        ordered: list[NoiseHit] = sorted(hits, key=lambda item: (item.indicator, -(item.db_high or item.db_low or 0), -item.overlap_sqm))
        return OverlayFetch(
            hits=tuple(ordered),
            layers_checked=checked + tuple(f"{layer.type_name.split(':')[-1]} (pominięta: brak trafienia Lden)" for layer in skipped),
            layers_failed=failed,
            fetched_at=datetime.now(timezone.utc),
            source_url=self._url,
            artifact_sha256=hashlib.sha256("|".join(hashes).encode()).hexdigest() if hashes else None,
            request_count=len(outcomes),
        )
