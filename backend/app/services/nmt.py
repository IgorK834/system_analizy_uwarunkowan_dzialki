"""Serwis NMT (GUGiK) — rzeźba terenu działki na podstawie Numerycznego Modelu Terenu.

Różnica wysokości na działce jest wejściem do oceny warunków zabudowy: wpływa na
koszt niwelacji, odwodnienie, potrzebę zabezpieczenia skarp i posadowienie
budynku. Sekcja jest informacyjna, nie prawna — brak danych o rzeźbie terenu nie
unieważnia analizy, ale nie może też udawać, że teren jest płaski.

Kontrakt usługi potwierdzono realnymi zapytaniami 2026-07-30 (fixtures
``tests/fixtures/source_contracts/nmt_getminmaxbypolygon*.txt``). Ustalenia:

1. **Protokół to zwykły GET, bez autoryzacji, a odpowiedź to ``text/plain``** w
   formacie ``Klucz<TAB>wartość`` — nie JSON.
2. **Współrzędne w WKT są w kolejności ``(easting, northing)`` EPSG:2180**, czyli
   dokładnie w konwencji geometrii kanonicznej systemu — WKT działki przekazujemy
   bez żadnej transformacji. Uwaga: to NIE jest ta sama konwencja, co w
   ``GetHByXY``, gdzie parametr ``x`` oznacza northing (nazewnictwo PUWG92).
   Potwierdzone eksperymentalnie: ``GetHByXY&x=486000&y=637000`` zwraca 114,7 m
   (Warszawa), a ``GetMinMaxByPolygon`` dla ``POLYGON((637000 486000, ...))``
   zwraca Hmin 112,3 / Hmax 115,7 — czyli tę samą lokalizację przy odwróconych
   liczbach.
3. **Błędy i brak pokrycia mają status HTTP 200.** Błąd wejścia to wiersz
   ``error<TAB>Niepoprawny poligon``, a brak danych wysokościowych to sentinel
   ``Hmin 2500`` / ``Hmax 0`` (wraz z ``POINT(0 0 2500)``). Bez jawnego
   rozpoznania obu przypadków adapter zwróciłby różnicę wysokości -2500 m.

Zapytanie ``GetMinMaxByPolygon`` przyjmuje pełny, wielowierzchołkowy WKT działki
oraz ``MULTIPOLYGON``, więc geometrii nie trzeba upraszczać. Ustalenia z 2026-12-24
(zapytania na żywo, t408):

4. **Limit powierzchni 100 000 m² na zapytanie** (pole netto, po odjęciu otworów; suma części
   multipoligonu). Przekroczenie to ``error<TAB>Powierzchnia poligonu (X) większa niż 100000 m2`` ze
   statusem 200 — niezależnie od liczby wierzchołków. Adapter nie wysyła takiego zapytania
   (``PARCEL_AREA_EXCEEDS_SERVICE_LIMIT``); ``fetch_terrain_extremes_in_parts`` dzieli obrys na
   części mieszczące się w limicie.
5. **Zbyt długi adres GET kończy się HTTP 414** (zaobserwowano dla 13 403 znaków, 6 516 przechodzi).
   Usługa przyjmuje ten sam formularz metodą POST (nieudokumentowaną — strona usługi pokazuje
   tylko GET; potwierdzone zapytaniami), więc długie zapytania idą jako POST.
6. **Usługa próbkuje teren siatką zależną od powierzchni** (ok. 900 punktów: 4 m dla 1 ha, 11 m dla
   10 ha), więc Hmin/Hmax to skrajne wartości próbek, a nie ciągłej powierzchni.
7. ``MULTIPOLYGON`` z częścią bez danych obok części z danymi nie doczekał się odpowiedzi
   (timeout 45 i 60 s), dlatego części obrysu są wysyłane osobno.

Adres rzeczywistego zapytania zawiera cały wielokąt (dla 76 wierzchołków ok. 2,9 kB, dla
134 wierzchołków ok. 4,9 kB), więc nie nadaje się na ``SourceMetadata.source_url``: trafia
do bazy, raportu i pakietu audytowego. Provenance zapisuje adres bazowy usługi i skróconą
informację o zapytaniu (``polygon_sha256``, ``vertex_count``) — wystarcza do ustalenia, o jaką
geometrię pytano, bez przenoszenia jej. Pełne parametry są tylko w logu na poziomie DEBUG.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Final
from urllib.parse import urlencode

import httpx
import shapely
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry

from app.core.settings import settings
from app.schemas.analyze import SourceMetadata
from app.services.dataset_dates import response_dataset_date

logger = logging.getLogger(__name__)

NMT_TIMEOUT_S: Final[float] = 15.0
NMT_SOURCE_NAME: Final[str] = "NMT"
NMT_SOURCE_ID: Final[str] = "nmt"
_AVAILABLE_CONFIDENCE: Final[float] = 0.9
_AREA_MISMATCH_CONFIDENCE: Final[float] = 0.5

# Kody przyczyn niedostępności przenoszone do ``TerrainResult.reason_code``.
REASON_TIMEOUT: Final[str] = "SERVICE_TIMEOUT"
REASON_HTTP_ERROR: Final[str] = "SERVICE_HTTP_ERROR"
REASON_REPORTED_ERROR: Final[str] = "SERVICE_REPORTED_ERROR"
REASON_INVALID_RESPONSE: Final[str] = "INVALID_RESPONSE"
REASON_NO_COVERAGE: Final[str] = "NO_COVERAGE_SENTINEL"
REASON_AREA_LIMIT: Final[str] = "PARCEL_AREA_EXCEEDS_SERVICE_LIMIT"
REASON_PARTIAL_COVERAGE: Final[str] = "PARTIAL_COVERAGE"

# Limit usługi (potwierdzony odpowiedzią o błędzie 2026-12-24) i granice podziału obrysu.
SERVICE_AREA_LIMIT_M2: Final[float] = 100_000.0
MAX_PARTS: Final[int] = 100  # ok. 990 ha; większe obrysy nie są dzielone
PARTS_CONCURRENCY: Final[int] = 3
PARTS_DEADLINE_S: Final[float] = 90.0
# Dłuższy adres idzie jako POST (domyślny limit linii żądania Apache to 8190 bajtów).
_MAX_GET_URL_LENGTH: Final[int] = 8000
_AREA_ERROR_MARKER: Final[str] = "większa niż"
# Część bez żadnego punktu siatki i mniejsza niż 1 m² to okruch podziału, a nie brak pokrycia.
_UNSAMPLEABLE_PART_M2: Final[float] = 1.0

# Klucze odpowiedzi tekstowej usługi.
_ERROR_KEY: Final[str] = "error"
_MIN_KEY: Final[str] = "hmin"
_MAX_KEY: Final[str] = "hmax"
_GRID_KEY: Final[str] = "grid size [m]"
_POINTS_KEY: Final[str] = "points count"
_AREA_KEY: Final[str] = "polygon area"

# Dopuszczalna względna rozbieżność pola powierzchni raportowanego przez usługę
# wobec pola geometrii wysłanej w zapytaniu. Zgodność pola jest tanim testem
# integralności: gdyby usługa zinterpretowała współrzędne inaczej (np. odwrotna
# kolejność osi) albo obcięła geometrię, pole natychmiast by się rozjechało.
_AREA_MISMATCH_TOLERANCE_RATIO: Final[float] = 0.01


class NmtServiceUnavailableError(Exception):
    """Usługa NMT nie odpowiedziała, zwróciła błąd albo odpowiedź bez wysokości.

    Obejmuje też błędy raportowane ze statusem HTTP 200 w polu ``error``, bo dla
    wywołującego są nieodróżnialne od awarii transportu. Wyjątek niesie kod
    przyczyny i provenance nieudanej próby, aby niepełny wynik nadal wskazywał,
    kiedy i o co pytano usługę.
    """

    def __init__(
        self,
        message: str,
        *,
        reason_code: str = REASON_INVALID_RESPONSE,
        source_metadata: SourceMetadata | None = None,
    ) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.source_metadata = source_metadata


@dataclass(frozen=True)
class TerrainExtremes:
    """Skrajne wysokości terenu w obrysie działki i wynikające z nich deniwelacje."""

    min_height_m: float
    max_height_m: float
    height_difference_m: float
    grid_size_m: float | None
    sampled_points: int | None
    source_metadata: SourceMetadata
    warnings: list[str] = field(default_factory=list)
    part_count: int = 1  # >1: skrajne wartości złożone z części obrysu


@dataclass(frozen=True)
class TerrainNoCoverage:
    """Usługa odpowiedziała poprawnie, ale nie ma danych wysokościowych obszaru.

    To fakt o pokryciu danych, a nie pomiar: wysokości pozostają nieznane i nie
    wolno ich utożsamiać z płaskim terenem. Metryki próbkowania i provenance są
    zachowane, bo dokumentują, o co i kiedy pytano usługę.
    """

    grid_size_m: float | None
    sampled_points: int | None
    source_metadata: SourceMetadata
    warnings: list[str] = field(default_factory=list)


TerrainMeasurement = TerrainExtremes | TerrainNoCoverage


async def fetch_terrain_extremes(
    parcel_geometry: BaseGeometry,
    client: httpx.AsyncClient | None = None,
) -> TerrainMeasurement:
    """Pobiera minimalną i maksymalną wysokość terenu w obrysie działki.

    Geometria wejściowa musi być w EPSG:2180 w kolejności ``(easting, northing)``,
    czyli w tej samej konwencji, w której geometrię zwraca ULDK — WKT jest
    przekazywany do usługi bez transformacji.

    Zwraca ``TerrainNoCoverage``, gdy usługa odpowiedziała poprawnie, ale nie ma
    danych wysokościowych dla tego obszaru (sentinel ``Hmin=2500``/``Hmax=0``).
    To nie jest awaria, tylko fakt o pokryciu danych, dlatego nie podnosi
    wyjątku. Timeout, błąd HTTP, błąd zgłoszony przez usługę w polu ``error``
    oraz odpowiedź bez wysokości podnoszą ``NmtServiceUnavailableError``.
    """
    polygon_wkt = parcel_geometry.wkt
    source_url = _provenance_url(parcel_geometry, polygon_wkt)
    if parcel_geometry.area > SERVICE_AREA_LIMIT_M2:
        raise _area_limit_error(source_url)

    if client is not None:
        return await _measure(client, parcel_geometry, polygon_wkt, source_url)
    async with httpx.AsyncClient() as owned_client:
        return await _measure(owned_client, parcel_geometry, polygon_wkt, source_url)


async def _measure(
    client: httpx.AsyncClient,
    geometry: BaseGeometry,
    polygon_wkt: str,
    source_url: str,
) -> TerrainMeasurement:
    params = {"request": "GetMinMaxByPolygon", "polygon": polygon_wkt}
    response_text, dates = await _fetch_nmt_response_text(client, params, source_url)
    fetched_at = datetime.now(timezone.utc)
    result = _build_terrain_extremes(response_text, geometry, source_url, fetched_at)
    return replace(result, source_metadata=result.source_metadata.model_copy(update=dates))


def _area_limit_error(source_url: str) -> NmtServiceUnavailableError:
    return NmtServiceUnavailableError(
        "Powierzchnia działki przekracza limit 10 ha na zapytanie usługi NMT.",
        reason_code=REASON_AREA_LIMIT,
        source_metadata=_failure_source(source_url, datetime.now(timezone.utc), None),
    )


def partition_for_service(geometry: BaseGeometry) -> list[Polygon]:
    """Dzieli obrys na wielokąty o polu ≤ 100 000 m², które razem pokrywają go dokładnie.

    Kolejne cięcia prostopadłe do dłuższego boku obwiedni dzielą pole proporcjonalnie, więc
    liczba części jest bliska ``pole / limit``. Geometria nie jest upraszczana ani przesuwana;
    nowe wierzchołki leżą na krawędziach obrysu i na liniach cięcia.
    """
    return _bisect(geometry, _required_parts(geometry.area))


def _required_parts(area: float) -> int:
    # 1% zapasu na zaokrąglenia pola po obu stronach.
    return max(1, math.ceil(area / (SERVICE_AREA_LIMIT_M2 * 0.99)))


def _bisect(geometry: BaseGeometry, count: int) -> list[Polygon]:
    count = max(count, _required_parts(geometry.area))
    if count == 1:
        return _polygons(geometry)
    first_count = count // 2
    target = geometry.area * first_count / count
    min_x, min_y, max_x, max_y = geometry.bounds
    along_x = (max_x - min_x) >= (max_y - min_y)

    def half(cut: float, lower: bool) -> BaseGeometry:
        if along_x:
            window = box(min_x, min_y, cut, max_y) if lower else box(cut, min_y, max_x, max_y)
        else:
            window = box(min_x, min_y, max_x, cut) if lower else box(min_x, cut, max_x, max_y)
        return geometry.intersection(window)

    low, high = (min_x, max_x) if along_x else (min_y, max_y)
    for _ in range(40):
        middle = (low + high) / 2.0
        if half(middle, True).area < target:
            low = middle
        else:
            high = middle
    cut = (low + high) / 2.0
    return _bisect(half(cut, True), first_count) + _bisect(half(cut, False), count - first_count)


def _polygons(geometry: BaseGeometry) -> list[Polygon]:
    """Same części powierzchniowe; linie i punkty powstałe na linii cięcia nie mają pola."""
    if isinstance(geometry, Polygon):
        return [geometry] if geometry.area > 0 else []
    return [item for part in getattr(geometry, "geoms", ()) for item in _polygons(part)]


async def fetch_terrain_extremes_in_parts(
    parcel_geometry: BaseGeometry,
    client: httpx.AsyncClient | None = None,
) -> TerrainMeasurement:
    """Hmin/Hmax obrysu większego niż limit usługi: minimum minimów i maksimum maksimów części.

    Wynik jest przyjmowany tylko, gdy odpowiedziały **wszystkie** części. Gdy żadna nie ma danych,
    to ``TerrainNoCoverage``; gdy dane ma tylko część z nich — błąd ``PARTIAL_COVERAGE``, bo skrajne
    wartości pozostałych nie mogą udawać wyniku całej działki. Liczba zapytań (``MAX_PARTS``) i łączny
    czas (``PARTS_DEADLINE_S``) są ograniczone.
    """
    polygon_wkt = parcel_geometry.wkt
    source_url = _provenance_url(parcel_geometry, polygon_wkt)
    if _required_parts(parcel_geometry.area) > MAX_PARTS:
        raise _area_limit_error(source_url)
    # Obrys o tysiącach wierzchołków dzieli się sekundami, więc nie w pętli zdarzeń.
    parts = await asyncio.to_thread(partition_for_service, parcel_geometry)
    if not parts or len(parts) > MAX_PARTS:
        raise _area_limit_error(source_url)
    source_url = str(httpx.URL(source_url).copy_add_param("part_count", str(len(parts))))

    if client is not None:
        results = await _fetch_parts(client, parts, source_url)
    else:
        async with httpx.AsyncClient() as owned_client:
            results = await _fetch_parts(owned_client, parts, source_url)
    return _combine_parts(parts, results, source_url)


async def _fetch_parts(
    client: httpx.AsyncClient,
    parts: list[Polygon],
    source_url: str,
) -> list[TerrainMeasurement]:
    semaphore = asyncio.Semaphore(PARTS_CONCURRENCY)

    async def one(part: Polygon) -> TerrainMeasurement:
        async with semaphore:
            try:
                return await _measure(client, part, part.wkt, source_url)
            except NmtServiceUnavailableError as exc:
                if not _is_transient(exc):
                    raise
                return await _measure(client, part, part.wkt, source_url)

    tasks = [asyncio.ensure_future(one(part)) for part in parts]
    try:
        return await asyncio.wait_for(asyncio.gather(*tasks), PARTS_DEADLINE_S)
    except TimeoutError as exc:
        raise NmtServiceUnavailableError(
            "Usługa NMT nie obsłużyła wszystkich części działki w wymaganym czasie.",
            reason_code=REASON_TIMEOUT,
            source_metadata=_failure_source(source_url, datetime.now(timezone.utc), None),
        ) from exc
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _is_transient(exc: NmtServiceUnavailableError) -> bool:
    """Timeout, błąd transportu i 5xx ponawiamy raz; 4xx (także 429) i błędy w treści — nie."""
    if exc.reason_code == REASON_TIMEOUT:
        return True
    status = exc.source_metadata.response_status if exc.source_metadata else None
    return exc.reason_code == REASON_HTTP_ERROR and (status is None or status >= 500)


def _combine_parts(
    parts: list[Polygon],
    results: list[TerrainMeasurement],
    source_url: str,
) -> TerrainMeasurement:
    measured = [item for item in results if isinstance(item, TerrainExtremes)]
    uncovered = [
        item
        for part, item in zip(parts, results, strict=True)
        if isinstance(item, TerrainNoCoverage)
        and not (item.sampled_points == 0 and part.area < _UNSAMPLEABLE_PART_M2)
    ]
    hashes = "\n".join(item.source_metadata.artifact_sha256 or "" for item in results)
    first = results[0].source_metadata
    same_date = len({item.source_metadata.data_as_of for item in results}) == 1
    source = first.model_copy(
        update={
            "source_url": source_url,
            "fetched_at": datetime.now(timezone.utc),
            "artifact_sha256": hashlib.sha256(hashes.encode("utf-8")).hexdigest(),
            "confidence": min(item.source_metadata.confidence for item in results),
            "manual_review_required": any(
                item.source_metadata.manual_review_required for item in results
            ),
            **({} if same_date else {"data_as_of": None, "data_as_of_basis": None}),
        }
    )
    grids = [item.grid_size_m for item in measured or uncovered if item.grid_size_m]
    points = [item.sampled_points for item in results if item.sampled_points is not None]
    grid_size = max(grids) if grids else None
    sampled_points = sum(points) if points else None

    if measured and uncovered:
        raise NmtServiceUnavailableError(
            f"Usługa NMT nie ma danych dla {len(uncovered)} z {len(parts)} części działki.",
            reason_code=REASON_PARTIAL_COVERAGE,
            source_metadata=source.model_copy(
                update={"confidence": 0.0, "manual_review_required": True}
            ),
        )
    if not measured:
        return TerrainNoCoverage(
            grid_size_m=grid_size,
            sampled_points=sampled_points,
            source_metadata=source,
            warnings=list(uncovered[0].warnings) if uncovered else [],
        )
    min_height = min(item.min_height_m for item in measured)
    max_height = max(item.max_height_m for item in measured)
    return TerrainExtremes(
        min_height_m=min_height,
        max_height_m=max_height,
        height_difference_m=round(max_height - min_height, 3),
        grid_size_m=grid_size,
        sampled_points=sampled_points,
        source_metadata=source,
        warnings=list(dict.fromkeys(w for item in measured for w in item.warnings)),
        part_count=len(parts),
    )


def _provenance_url(parcel_geometry: BaseGeometry, polygon_wkt: str) -> str:
    """Adres bazowy usługi ze skróconą informacją o zapytaniu zamiast pełnego wielokąta.

    ``polygon_sha256`` to skrót WKT wysłanego do usługi, a ``vertex_count`` liczba jego
    współrzędnych (z powtórzonym punktem zamykającym pierścień) — długość adresu nie zależy
    od złożoności geometrii.
    """
    return str(
        httpx.URL(
            settings.nmt_base_url,
            params={
                "request": "GetMinMaxByPolygon",
                "polygon_sha256": hashlib.sha256(polygon_wkt.encode("utf-8")).hexdigest(),
                "vertex_count": str(shapely.get_num_coordinates(parcel_geometry)),
            },
        )
    )


async def _fetch_nmt_response_text(
    client: httpx.AsyncClient,
    params: dict[str, str],
    request_url: str,
) -> tuple[str, dict]:
    attempted_at = datetime.now(timezone.utc)
    query = urlencode(params)
    use_post = len(settings.nmt_base_url) + 1 + len(query) > _MAX_GET_URL_LENGTH
    # urlencode, nie httpx.URL: httpx odrzuca zbyt długi adres wyjątkiem InvalidURL.
    logger.debug(
        "NMT GetMinMaxByPolygon pełny adres zapytania (%s): %s?%s",
        "POST" if use_post else "GET",
        settings.nmt_base_url,
        query,
    )
    try:
        if use_post:
            response = await client.post(
                settings.nmt_base_url, data=params, timeout=NMT_TIMEOUT_S
            )
        else:
            response = await client.get(
                settings.nmt_base_url, params=params, timeout=NMT_TIMEOUT_S
            )
        response.raise_for_status()
    except httpx.TimeoutException as exc:
        raise NmtServiceUnavailableError(
            "Usługa NMT nie odpowiedziała w wymaganym czasie.",
            reason_code=REASON_TIMEOUT,
            source_metadata=_failure_source(request_url, attempted_at, None),
        ) from exc
    except httpx.HTTPStatusError as exc:
        # Komunikat wyjątku httpx zawiera pełny adres z wielokątem działki — nie przenosimy go dalej.
        raise NmtServiceUnavailableError(
            f"Usługa NMT zwróciła błąd HTTP {exc.response.status_code}.",
            reason_code=REASON_HTTP_ERROR,
            source_metadata=_failure_source(
                request_url, attempted_at, exc.response.status_code
            ),
        ) from exc
    except httpx.HTTPError as exc:
        raise NmtServiceUnavailableError(
            f"Usługa NMT zwróciła błąd transportu ({type(exc).__name__}).",
            reason_code=REASON_HTTP_ERROR,
            source_metadata=_failure_source(request_url, attempted_at, None),
        ) from exc

    return response.text, response_dataset_date(response)


def _failure_source(
    source_url: str,
    fetched_at: datetime,
    response_status: int | None,
    artifact_sha256: str | None = None,
) -> SourceMetadata:
    """Provenance nieudanej próby: zerowa pewność i wymagana weryfikacja."""
    return SourceMetadata(
        source_id=NMT_SOURCE_ID,
        source_name=NMT_SOURCE_NAME,
        source_url=source_url,
        fetched_at=fetched_at,
        response_status=response_status,
        artifact_sha256=artifact_sha256,
        confidence=0.0,
        manual_review_required=True,
    )


def _parse_nmt_response(text: str) -> dict[str, str]:
    """Rozkłada odpowiedź ``Klucz<TAB>wartość`` na słownik kluczy pisanych małymi literami.

    Wiersze bez tabulatora (np. nagłówek ``Hmin geom:``) oraz wiersze listy
    punktów (``<TAB>0:<TAB>POINT(...)``) są pomijane, bo adapter potrzebuje
    wyłącznie wartości skrajnych i metryk próbkowania.
    """
    values: dict[str, str] = {}
    for line in text.splitlines():
        key, separator, value = line.partition("\t")
        if not separator:
            continue
        normalized_key = key.strip().rstrip(":").strip().lower()
        if not normalized_key:
            continue
        values.setdefault(normalized_key, value.strip())
    return values


def _build_terrain_extremes(
    text: str,
    parcel_geometry: BaseGeometry,
    source_url: str,
    fetched_at: datetime,
) -> TerrainMeasurement:
    values = _parse_nmt_response(text)
    artifact_sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()

    if not values:
        raise NmtServiceUnavailableError(
            "Odpowiedź usługi NMT nie zawiera żadnych wartości.",
            reason_code=REASON_INVALID_RESPONSE,
            source_metadata=_failure_source(source_url, fetched_at, 200, artifact_sha256),
        )

    error_message = values.get(_ERROR_KEY)
    if error_message:
        # Błąd wejścia przychodzi ze statusem HTTP 200 — nie wolno go
        # potraktować jak poprawnej odpowiedzi ani „naprawić” do zera.
        raise NmtServiceUnavailableError(
            f"Usługa NMT zgłosiła błąd: {error_message}",
            reason_code=(
                REASON_AREA_LIMIT if _AREA_ERROR_MARKER in error_message else REASON_REPORTED_ERROR
            ),
            source_metadata=_failure_source(source_url, fetched_at, 200, artifact_sha256),
        )

    min_height = _parse_float(values.get(_MIN_KEY))
    max_height = _parse_float(values.get(_MAX_KEY))
    if min_height is None or max_height is None:
        raise NmtServiceUnavailableError(
            "Odpowiedź usługi NMT nie zawiera wysokości Hmin/Hmax.",
            reason_code=REASON_INVALID_RESPONSE,
            source_metadata=_failure_source(source_url, fetched_at, 200, artifact_sha256),
        )

    grid_size = _parse_float(values.get(_GRID_KEY))
    sampled_points = _parse_int(values.get(_POINTS_KEY))

    if min_height > max_height:
        # Sentinel braku pokrycia danymi: usługa zwraca Hmin=2500, Hmax=0 oraz
        # punkty POINT(0 0 ...). Odwrócona relacja min>max jest niemożliwa dla
        # realnych danych, więc rozpoznajemy ją zamiast zaszywać liczbę 2500.
        logger.info(
            "NMT nie ma danych wysokościowych dla obszaru (Hmin=%s, Hmax=%s).",
            min_height,
            max_height,
        )
        return TerrainNoCoverage(
            grid_size_m=grid_size,
            sampled_points=sampled_points,
            source_metadata=SourceMetadata(
                source_id=NMT_SOURCE_ID,
                source_name=NMT_SOURCE_NAME,
                source_url=source_url,
                fetched_at=fetched_at,
                response_status=200,
                artifact_sha256=artifact_sha256,
                confidence=_AVAILABLE_CONFIDENCE,
                manual_review_required=False,
            ),
            warnings=[
                "NMT nie ma danych wysokościowych dla obszaru działki — "
                "deniwelacja jest nieznana; brak pokrycia nie oznacza płaskiego "
                "terenu."
            ],
        )

    warnings: list[str] = []
    reported_area = _parse_float(values.get(_AREA_KEY))
    if _is_area_mismatched(reported_area, parcel_geometry.area):
        warnings.append(
            "Powierzchnia poligonu zwrócona przez NMT "
            f"({reported_area:.2f} m2) różni się od powierzchni geometrii "
            f"działki ({parcel_geometry.area:.2f} m2) — wynik deniwelacji może "
            "dotyczyć innego obszaru i wymaga ręcznej weryfikacji."
        )

    return TerrainExtremes(
        min_height_m=min_height,
        max_height_m=max_height,
        height_difference_m=round(max_height - min_height, 3),
        grid_size_m=grid_size,
        sampled_points=sampled_points,
        source_metadata=SourceMetadata(
            source_id=NMT_SOURCE_ID,
            source_name=NMT_SOURCE_NAME,
            source_url=source_url,
            fetched_at=fetched_at,
            response_status=200,
            artifact_sha256=artifact_sha256,
            confidence=(
                _AVAILABLE_CONFIDENCE if not warnings else _AREA_MISMATCH_CONFIDENCE
            ),
            manual_review_required=bool(warnings),
        ),
        warnings=warnings,
    )


def _is_area_mismatched(reported_area: float | None, geometry_area: float) -> bool:
    if reported_area is None or geometry_area <= 0:
        return False
    relative_difference = abs(reported_area - geometry_area) / geometry_area
    return relative_difference > _AREA_MISMATCH_TOLERANCE_RATIO


def _parse_float(raw_value: str | None) -> float | None:
    if raw_value is None:
        return None
    try:
        return float(raw_value.replace(",", "."))
    except ValueError:
        return None


def _parse_int(raw_value: str | None) -> int | None:
    value = _parse_float(raw_value)
    return int(value) if value is not None else None
