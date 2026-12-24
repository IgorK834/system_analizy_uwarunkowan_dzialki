"""Serwis ISOK — wykrywanie ryzyka powodziowego przez rzeczywiste przecięcie geometrii.

Ryzyko powodziowe jest twardym ograniczeniem inwestycyjnym, nie kosmetyczną
informacją poboczną — dlatego ten moduł traktujemy jako bezpieczeństwo-krytyczny,
w odróżnieniu np. od kiut.py.

Wcześniejszy adapter KIUT połykał timeout/błąd HTTP i zwracał [] — dla
ryzyka powodziowego byłoby to NIEBEZPIECZNE: pusta lista RiskFeature przy awarii
usługi ISOK wygląda identycznie jak "sprawdzono, brak zagrożenia", co jest
fałszywym poczuciem bezpieczeństwa dla użytkownika podejmującego decyzję
inwestycyjną. (KIUT używa dziś tego samego kontraktu co ISOK:
fetch_kiut_network_section podnosi wyjątki zamiast zwracać [].) Dlatego
fetch_flood_risks musi odróżnić "sprawdzono, brak stref w BBOX" (zwróć []) od
"nie udało się sprawdzić" (podnieś IsokServiceUnavailableError). Orchestrator kontekstu łapie ten wyjątek
i ustawia status sekcji na 'unavailable' zamiast HTTP 500.

Kontrakt usługi potwierdzono realnymi zapytaniami 2026-07-30 (fixtures
``tests/fixtures/source_contracts/isok_*``). Ustalenia, które kształtują ten
adapter:

1. **Endpoint.** Obowiązuje usługa INSPIRE PGW Wody Polskie
   ``.../INSPIRE_NZ_HY_MZPMRP_WFS``. Wcześniejszy adres ``wms.isok.gov.pl`` nie
   rozwiązuje się już w DNS, więc każde zapytanie kończyło się błędem połączenia.
2. **``srsName`` jest obowiązkowe i tylko w formie URN.** Domyślnym układem
   warstw jest EPSG:4258 (stopnie); bez wymuszenia EPSG:2180 geometria nigdy nie
   przecięłaby się z metryczną geometrią działki. Skrócona forma ``EPSG:2180``
   powoduje po stronie serwera HTTP 500, więc używamy ``urn:ogc:def:crs:EPSG::2180``.
3. **Klasa prawdopodobieństwa jest w ``nz-core:qualitativeLikelihood``** jako
   tekst "scenariusz Q 1% (raz na 100 lat)". Pola liczbowego
   ``probabilityOfOccurrence`` NIE używamy, bo w danych źródłowych jest
   niespójne (dla scenariusza 0,2% występują zarówno 0.002, jak i 0.02).
   Zapasem jest ``returnPeriod`` (10/100/500 lat), spójny z tekstem.

Obliczenia pozostają oparte na ``nz-core:HazardArea`` (MZP), lecz zapytanie
obejmuje bufor 1 km i pozwala zmierzyć odległość od poligonu działki do bazowych
klas Q10/Q100/Q500. ``RiskZone`` i ``ExposedElement`` są widoczne w kontrakcie
INSPIRE, ale ich równoważność z produktem WORP OnGeo nie została potwierdzona;
sekcja API zwraca zatem ``contract_required`` zamiast pozornej oceny.

**Duże odpowiedzi (pomiar 2026-12-24).** Filtr ``bbox`` usługi zwraca także
strefy, których sam prostokąt ograniczający nachodzi na okno, choć geometria
leży wiele kilometrów dalej (np. 18 km). Jedna taka cecha ma do 34 MB, a cała
odpowiedź 40-90 MB, więc przekraczała limit ``ISOK_MAX_RESPONSE_BYTES``.
Usługa nie obsługuje ``propertyName`` ani ``DWithin``, ale obsługuje ``filter``
z ``fes:Intersects`` i stronicowanie ``count``/``startIndex``. Dlatego:

1. pierwsze zapytanie jest bez zmian (``bbox``) i gdy mieści się w limicie, jest
   jedynym zapytaniem;
2. gdy przekracza limit albo jest ucięte (``numberReturned`` < ``numberMatched``;
   usługa ma ``CountDefault`` = 100), pytamy o przecięcie geometrii z tym samym
   oknem powiększonym o ``_FILTER_MARGIN_M``. Każdy obiekt w promieniu wyszukiwania
   od działki leży w tym oknie, więc wynik jest taki sam;
3. to zapytanie jest zawsze stronicowane, a strony mieszczą się w limicie.
   Wynik wymaga dowodu kompletności: stałe ``numberMatched`` i tyle różnych
   ``gml:id``, ile wynosi. Każdy brak kończy sekcję błędem, nigdy pustą listą.

Skrót ``artifact_sha256`` obejmuje wtedy treści wszystkich przyjętych stron
sklejone w kolejności ``startIndex``; ``source_url`` to zapytanie bez ``count``
i ``startIndex``.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from dataclasses import dataclass, replace, field
from datetime import datetime, timezone
from typing import Final

import httpx
from shapely.geometry.base import BaseGeometry

from app.core.settings import settings
from app.modules.analysis.domain.environment import CONTACT_TOLERANCE_M, EnvironmentalProximity, contact_geometry
from app.schemas.analyze import SourceMetadata
from app.services.dataset_dates import aggregate_dataset_dates, response_dataset_date
from app.services.gml import GmlFeature, GmlResponseError, parse_feature_collection
from app.services.kiut import bbox_from_geometry

logger = logging.getLogger(__name__)

# Realne odpowiedzi są duże: jedna cecha HazardArea to poligon o ok. 150 tys.
# wierzchołków, a odpowiedź dla małego BBOX-u działki osiągała 8-10 MB przy
# czasie odpowiedzi 6-9 s. Limit 10 s był więc na granicy timeoutu.
ISOK_TIMEOUT_S: Final[float] = 30.0
ISOK_MAX_RESPONSE_BYTES: Final[int] = 32 * 1024 * 1024
# Trzy próby: pomiar 2026-10-27 dla bufora 1 km pokazał, że ok. połowa pierwszych
# prób kończy się znanym błędem serwera opisanym niżej (a nieudana próba wraca po
# 2-3 s), więc przy dwóch próbach ok. 1/4 analiz traciła sekcję powodziową.
ISOK_MAX_ATTEMPTS: Final[int] = 3
# Termin całej sekcji: przy dużych strefach zapytań jest kilkanaście, a każde ma
# własne ponowienia. Trzy próby po 30 s dawały dotąd ok. 90 s w najgorszym razie.
ISOK_SECTION_DEADLINE_S: Final[float] = 180.0
# Ile obiektów wolno pobrać stronami; więcej to jawny błąd, nie wynik częściowy.
ISOK_MAX_PAGED_FEATURES: Final[int] = 100
# Rozmiar strony: za duża strona jest dzielona na pół (aż do 1 obiektu), a po
# małej rozmiar rośnie. Im mniej zapytań, tym mniejsze ryzyko błędu 500 — przy
# 29 zapytaniach po 1 obiekcie 7 kończyło się 500 (pomiar 2026-12-24).
_ISOK_FIRST_PAGE_SIZE: Final[int] = 4
_ISOK_MAX_PAGE_SIZE: Final[int] = 16
# Zapas okna filtra przestrzennego: serwer przelicza je do układu warstwy
# (EPSG:4258), więc krawędzie mogą się minimalnie różnić od krawędzi ``bbox``.
_FILTER_MARGIN_M: Final[float] = 10.0
# Atrybuty ``numberMatched``/``numberReturned`` stoją w znaczniku głównym.
_RESPONSE_HEAD_CHARS: Final[int] = 16_384
_COUNT_ATTRIBUTE_RE: Final[re.Pattern[str]] = re.compile(r'\bnumber(Matched|Returned)="([^"]*)"')
# GeoServer ISOK sporadycznie zwraca wewnętrzny ``java.lang.NullPointerException``
# jako HTTP 400 z ``ows:ExceptionReport`` (pomiar 2026-10-27: 5 z 11 identycznych
# żądań, a następne żądanie zwykle przechodziło). To błąd po stronie serwera, nie
# żądania, więc jest ponawiany jak 5xx; poprawne żądanie z innym 400 nie.
_ISOK_TRANSIENT_FAULT_MARKER: Final[str] = "NullPointerException"
FLOOD_SEARCH_RADIUS_M: Final[float] = 1_000.0
_ISOK_ALLOWED_HOSTS: Final[frozenset[str]] = frozenset({"wody.isok.gov.pl"})

# Warstwa obszarów zagrożenia powodziowego (Mapy Zagrożenia Powodziowego).
ISOK_TYPE_NAME: Final[str] = "nz-core:HazardArea"

# Wyłącznie forma URN jest akceptowana przez serwer (skrót daje HTTP 500).
ISOK_SRS_NAME: Final[str] = "urn:ogc:def:crs:EPSG::2180"

# Domyślna, ostrożnościowa klasyfikacja severity gdy atrybut prawdopodobieństwa
# jest nierozpoznany albo brak go w danych źródłowych. Dla ryzyka bezpieczeństwa
# krytycznego lepiej ostrzec nadmiarowo niż zaniżyć ryzyko przy niepewnych danych.
# To założenie produktowe, nie twardy wymóg — zmiana decyzji jest jednolinijkowa.
UNKNOWN_PROBABILITY_SEVERITY: Final[str] = "medium"

# Nazwy atrybutów klasy prawdopodobieństwa, w kolejności zaufania. Pierwsza
# pozycja to realne pole INSPIRE usługi ISOK; pozostałe zachowano dla
# uproszczonych i starszych odpowiedzi WFS.
_KNOWN_PROBABILITY_ATTRIBUTES: Final[tuple[str, ...]] = (
    "qualitativelikelihood",
    "prawdopodobienstwo",
    "prawdopodobieństwo",
    "klasa_prawdopodobienstwa",
    "p",
    "probability",
)

# Sprawdzane w tej kolejności (od najbardziej specyficznych tokenów), żeby
# uniknąć fałszywych dopasowań substringów — np. token '1%' nie może dopasować
# się wewnątrz '10%', dlatego '10%' jest sprawdzane wcześniej niż '1%'.
_FLOOD_PROBABILITY_SEVERITY_RULES: Final[tuple[tuple[str, str], ...]] = (
    ("0,2%", "low"),
    ("0.2%", "low"),
    ("10%", "medium"),
    ("1%", "high"),
)

# Zapasowe odwzorowanie okresu powtarzalności na severity — spójne z regułami
# tekstowymi powyżej (10 lat = p10%, 100 lat = p1%, 500 lat = p0,2%).
_RETURN_PERIOD_SEVERITY: Final[dict[int, str]] = {10: "medium", 100: "high", 500: "low"}
_RETURN_PERIOD_ATTRIBUTE: Final[str] = "returnperiod"

_FLOOD_CLASS_SPECS: Final[tuple[tuple[str, str, int, str], ...]] = (
    ("q10", "Q10 (10%, raz na 10 lat)", 10, "scenariusz q 10%"),
    ("q100", "Q100 (1%, raz na 100 lat)", 100, "scenariusz q 1%"),
    ("q500", "Q500 (0,2%, raz na 500 lat)", 500, "scenariusz q 0,2%"),
)

# Próg poniżej którego przecięcie traktujemy jako czysto brzegowe (styk),
# nie powierzchniowe — działki dotykające granicy strefy mają matematycznie
# niezerowe, ale nieistotne pole przecięcia wynikające z precyzji Shapely.
_INTERSECTION_AREA_EPSILON_SQM: Final[float] = 1e-6


ISOK_SOURCE_NAME: Final[str] = "ISOK"
ISOK_SOURCE_ID: Final[str] = "isok"
REASON_TIMEOUT: Final[str] = "SERVICE_TIMEOUT"
REASON_HTTP_ERROR: Final[str] = "SERVICE_HTTP_ERROR"
REASON_INVALID_RESPONSE: Final[str] = "INVALID_RESPONSE"


class IsokServiceUnavailableError(Exception):
    """
    Usługa ISOK nie odpowiedziała, zwróciła błąd HTTP, lub zwróciła odpowiedź
    niemożliwą do sparsowania.

    W odróżnieniu od KIUT, brak danych o ryzyku powodziowym NIE może być cicho
    zamieniony na pustą listę — patrz uzasadnienie w docstringu modułu. Wyjątek
    niesie kod przyczyny i provenance nieudanej próby (BK-303), aby sekcja z
    ``features=[]`` nadal wskazywała, kiedy i o co pytano usługę.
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
class RiskFeature:
    """
    Pojedyncza strefa zagrożenia powodziowego przecinająca się z działką.

    Zawiera tylko strefy faktycznie stykające się lub nakładające z geometrią
    działki — strefy obecne w BBOX zapytania WFS, ale geometrycznie rozłączne
    z działką, nie są tu reprezentowane (patrz _build_risk_feature).
    """

    risk_type: str
    severity: str
    geometry: BaseGeometry
    intersection_area_sqm: float
    area_ratio: float
    probability_class: str | None
    source_metadata: SourceMetadata
    # Celowo lista, nie pojedynczy str — dla ryzyka powodziowego mogą wystąpić
    # jednocześnie np. boundary_touch i nierozpoznana klasa prawdopodobieństwa.
    warnings: list[str] = field(default_factory=list)
    # Unikalny identyfikator obiektu ``gml:id`` strefy (BK-303).
    feature_id: str | None = None
    # Okres powtarzalności wyłącznie z atrybutu ``returnPeriod`` źródła — nigdy
    # wyliczany z tekstu klasy prawdopodobieństwa.
    return_period_years: int | None = None
    # Styk granicy bez wspólnej powierzchni (pole przecięcia < epsilon).
    touches_boundary: bool = False
    distance_m: float = 0.0
    proximity_status: str = "intersection"
    search_radius_m: float = FLOOD_SEARCH_RADIUS_M
    flood_class: str | None = None
    layer_name: str = ISOK_TYPE_NAME


@dataclass(frozen=True)
class FloodRiskSection:
    """Wynik sprawdzenia ISOK: strefy oraz provenance zapytania.

    Provenance jest obecne także przy pustej liście — „sprawdzono, brak stref”
    ma wtedy znany czas, adres i skrót odpowiedzi.
    """

    features: list[RiskFeature]
    source_metadata: SourceMetadata
    proximities: list[EnvironmentalProximity] = field(default_factory=list)


async def fetch_flood_risks(
    parcel_geometry: BaseGeometry,
    client: httpx.AsyncClient | None = None,
) -> list[RiskFeature]:
    """
    Wykrywa ryzyko powodziowe dla działki przez rzeczywiste przecięcie geometrii
    ze strefami zagrożenia powodziowego ISOK.

    Wejściem jest geometria działki w EPSG:2180 (nie BBOX — BBOX jest liczony
    wewnętrznie przez bbox_from_geometry). Funkcja wykrywa RZECZYWISTE
    przecięcie geometrii ze strefami zagrożenia, nie tylko obecność danych w
    BBOX zapytania WFS — strefa obecna w odpowiedzi usługi, ale geometrycznie
    rozłączna z działką, jest odrzucana.

    Pusta lista oznacza "sprawdzono, brak stref w sąsiedztwie działki". Błąd
    usługi, ``ows:ExceptionReport`` (usługi WFS zwracają go ze statusem HTTP
    200) lub nieparsowalna odpowiedź podnoszą IsokServiceUnavailableError —
    te przypadki NIGDY nie są mylone, zgodnie z uzasadnieniem
    w docstringu modułu: pusta lista przy awarii usługi byłaby fałszywym
    poczuciem bezpieczeństwa.

    WMS (settings.isok_wms_fallback_url) jest wyłącznie linkiem referencyjnym
    do ręcznej weryfikacji wizualnej w konfiguracji — nieużywanym jako aktywne
    źródło danych w tej funkcji. Analiza rastra WMS nie jest zaimplementowana.
    """
    return (await fetch_flood_risk_section(parcel_geometry, client)).features


async def fetch_flood_risk_section(
    parcel_geometry: BaseGeometry,
    client: httpx.AsyncClient | None = None,
) -> FloodRiskSection:
    """Jak ``fetch_flood_risks``, ale zwraca też provenance całej sekcji (BK-303).

    Strefy o tym samym ``gml:id`` (np. powtórzone w odpowiedzi) są liczone raz.
    """
    try:
        async with asyncio.timeout(ISOK_SECTION_DEADLINE_S):
            if client is not None:
                candidates, source = await _collect_candidates(parcel_geometry, client)
            else:
                async with httpx.AsyncClient() as owned_client:
                    candidates, source = await _collect_candidates(parcel_geometry, owned_client)
    except TimeoutError as exc:
        raise IsokServiceUnavailableError(
            "Sekcja ISOK nie zakończyła się w wyznaczonym terminie.",
            reason_code=REASON_TIMEOUT,
            source_metadata=_section_source(
                settings.isok_wfs_base_url, datetime.now(timezone.utc), None, failed=True, response_status=None
            ),
        ) from exc

    # Zachowujemy wszystkie przecięcia oraz po jednej najbliższej strefie
    # każdej klasy Q10/Q100/Q500. Scenariusze awarii wału pozostają widoczne,
    # gdy przecinają działkę, ale nie udają klasy podstawowej Q100.
    selected: list[RiskFeature] = [item for item in candidates if item.proximity_status == "intersection"]
    proximities: list[EnvironmentalProximity] = []
    for category, label, period, _token in _FLOOD_CLASS_SPECS:
        matching = [item for item in candidates if item.flood_class == category]
        nearest = min(matching, key=lambda item: item.distance_m) if matching else None
        if nearest is not None and all(_risk_identity(existing) != _risk_identity(nearest) for existing in selected):
            selected.append(nearest)
        proximities.append(
            EnvironmentalProximity(
                category=category,
                label=label,
                layer_name=ISOK_TYPE_NAME,
                status=(nearest.proximity_status if nearest is not None else "none_within_radius"),  # type: ignore[arg-type]
                search_radius_m=FLOOD_SEARCH_RADIUS_M,
                distance_m=nearest.distance_m if nearest is not None else None,
                feature_id=nearest.feature_id if nearest is not None else None,
                probability_class=nearest.probability_class if nearest is not None else None,
                return_period_years=period,
            )
        )
    return FloodRiskSection(features=selected, source_metadata=source, proximities=proximities)


@dataclass(frozen=True)
class _Response:
    body: bytes
    text: str
    url: str
    dates: dict


class _ResponseTooLargeError(IsokServiceUnavailableError):
    """Odpowiedź przekracza limit pamięci; wywołujący może zawęzić zapytanie."""


async def _collect_candidates(
    parcel_geometry: BaseGeometry, client: httpx.AsyncClient
) -> tuple[list[RiskFeature], SourceMetadata]:
    """Strefy w promieniu od działki wraz z provenance zapytania, które je dało."""
    minx, miny, maxx, maxy = bbox_from_geometry(parcel_geometry)
    window = (
        minx - FLOOD_SEARCH_RADIUS_M,
        miny - FLOOD_SEARCH_RADIUS_M,
        maxx + FLOOD_SEARCH_RADIUS_M,
        maxy + FLOOD_SEARCH_RADIUS_M,
    )
    base = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": ISOK_TYPE_NAME,
        # Geometria musi wrócić w układzie metrycznym; bez tego byłaby w
        # stopniach (EPSG:4258 jest DefaultCRS warstwy) i nigdy nie przecięłaby
        # się z geometrią działki.
        "srsName": ISOK_SRS_NAME,
    }
    # BBOX jest natomiast przyjmowany w kolejności (minE,minN,maxE,maxN),
    # odwrotnie do kolejności osi w zwracanej geometrii — patrz gml.py.
    bbox_params = {**base, "bbox": "{},{},{},{},EPSG:2180".format(*window)}

    try:
        response = await _fetch_isok_response(client, bbox_params)
    except _ResponseTooLargeError:
        response = None
    if response is None or _is_truncated(response.text):
        logger.info("Odpowiedź ISOK dla bbox nie mieści się w limicie; strony przecięcia geometrii.")
        response = None  # zwalniamy odrzuconą odpowiedź przed kolejnym pobraniem
        return await _collect_paged(parcel_geometry, client, {**base, "filter": _intersects_filter(window)})

    fetched_at = datetime.now(timezone.utc)
    artifact_sha256 = hashlib.sha256(response.body).hexdigest()
    response = replace(response, body=b"")  # parser potrzebuje tylko tekstu
    zones = _parse_zone_response(
        response.text,
        _section_source(response.url, fetched_at, artifact_sha256, failed=True),
    )
    seen_ids: set[str] = set()
    candidates: list[RiskFeature] = []
    for zone in zones:
        if zone.feature_id is not None:
            if zone.feature_id in seen_ids:
                continue
            seen_ids.add(zone.feature_id)
        risk = _zone_candidate(parcel_geometry, zone, response.url, fetched_at, response.dates)
        if risk is not None:
            candidates.append(risk)
    source = _section_source(response.url, fetched_at, artifact_sha256)
    return candidates, source.model_copy(update=response.dates)


async def _collect_paged(
    parcel_geometry: BaseGeometry, client: httpx.AsyncClient, params: dict[str, str]
) -> tuple[list[RiskFeature], SourceMetadata]:
    """Pobiera obiekty stronami i przetwarza każdą przed pobraniem następnej.

    Zwraca wynik tylko wtedy, gdy zebrano dokładnie ``numberMatched`` różnych
    obiektów; w przeciwnym razie podnosi ``IsokServiceUnavailableError``.
    """
    query_url = str(httpx.URL(settings.isok_wfs_base_url, params=params))
    digest = hashlib.sha256()
    candidates: list[RiskFeature] = []
    seen_ids: set[str] = set()
    dates: list[dict] = []
    total: int | None = None
    size, pages = _ISOK_FIRST_PAGE_SIZE, 0
    while total is None or len(seen_ids) < total:
        page_params = {**params, "count": str(size), "startIndex": str(len(seen_ids))}
        try:
            response = await _fetch_isok_response(client, page_params)
        except _ResponseTooLargeError:
            if size == 1:
                raise  # pojedynczy obiekt większy niż limit: jawny brak wyniku
            size //= 2
            continue
        fetched_at = datetime.now(timezone.utc)
        digest.update(response.body)
        page_bytes = len(response.body)
        response = replace(response, body=b"")
        failure = _section_source(response.url, fetched_at, digest.hexdigest(), failed=True)
        zones = _parse_zone_response(response.text, failure)
        matched, returned = _response_counts(response.text)
        if total is None:
            total = matched
        if total is None or matched != total or total > ISOK_MAX_PAGED_FEATURES:
            raise IsokServiceUnavailableError(
                f"Nie da się potwierdzić kompletności stron ISOK (numberMatched={matched}, wcześniej {total}).",
                source_metadata=failure,
            )
        expected = min(size, total - len(seen_ids))
        ids = {zone.feature_id for zone in zones if zone.feature_id is not None}
        if returned != expected or len(zones) != expected or len(ids) != expected or ids & seen_ids:
            raise IsokServiceUnavailableError(
                f"Strona ISOK od pozycji {len(seen_ids)} nie zawiera {expected} nowych obiektów z geometrią i gml:id.",
                source_metadata=failure,
            )
        seen_ids |= ids
        dates.append(response.dates)
        pages += 1
        for zone in zones:
            risk = _zone_candidate(parcel_geometry, zone, query_url, fetched_at, response.dates)
            if risk is not None:
                candidates.append(risk)
        del response, zones  # duża strona nie może czekać w pamięci na następną
        if page_bytes < ISOK_MAX_RESPONSE_BYTES // 4:
            size = min(size * 2, _ISOK_MAX_PAGE_SIZE)

    source = _section_source(
        query_url,
        datetime.now(timezone.utc),
        digest.hexdigest(),
        version_note=f"; fes:Intersects, stron: {pages}",
    )
    same = all(item == dates[0] for item in dates)
    return candidates, source.model_copy(update=dates[0] if same else aggregate_dataset_dates(dates))


def _zone_candidate(
    parcel_geometry: BaseGeometry,
    zone: GmlFeature,
    source_url: str,
    fetched_at: datetime,
    dates: dict,
) -> RiskFeature | None:
    risk = _build_risk_feature(
        parcel_geometry,
        zone.geometry,
        zone.properties,
        source_url,
        fetched_at,
        feature_id=zone.feature_id,
        include_near=True,
        search_radius_m=FLOOD_SEARCH_RADIUS_M,
    )
    if risk is None:
        return None
    return replace(risk, source_metadata=risk.source_metadata.model_copy(update=dates))


def _intersects_filter(window: tuple[float, float, float, float]) -> str:
    """``fes:Intersects`` z oknem wyszukiwania; osie w kolejności (N, E), bo ``srsName`` to URN."""
    minx, miny, maxx, maxy = window
    minx -= _FILTER_MARGIN_M
    miny -= _FILTER_MARGIN_M
    maxx += _FILTER_MARGIN_M
    maxy += _FILTER_MARGIN_M
    ring = " ".join(
        f"{northing:.3f} {easting:.3f}"
        for easting, northing in ((minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy), (minx, miny))
    )
    return (
        '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" '
        'xmlns:nz-core="http://inspire.ec.europa.eu/schemas/nz-core/4.0">'
        "<fes:Intersects><fes:ValueReference>nz-core:geometry</fes:ValueReference>"
        f'<gml:Polygon gml:id="search" srsName="{ISOK_SRS_NAME}"><gml:exterior><gml:LinearRing>'
        f"<gml:posList>{ring}</gml:posList>"
        "</gml:LinearRing></gml:exterior></gml:Polygon></fes:Intersects></fes:Filter>"
    )


def _response_counts(text: str) -> tuple[int | None, int | None]:
    """``numberMatched`` i ``numberReturned``; ``None``, gdy brak albo ``unknown``."""
    found = dict(_COUNT_ATTRIBUTE_RE.findall(text[:_RESPONSE_HEAD_CHARS]))
    matched, returned = found.get("Matched", ""), found.get("Returned", "")
    return (int(matched) if matched.isdigit() else None, int(returned) if returned.isdigit() else None)


def _is_truncated(text: str) -> bool:
    """Czy serwer oddał mniej obiektów, niż pasuje do zapytania."""
    matched, returned = _response_counts(text)
    return matched is not None and returned is not None and returned < matched


def _risk_identity(feature: RiskFeature) -> tuple[str | None, str | None]:
    return feature.feature_id, feature.flood_class


def _section_source(
    source_url: str,
    fetched_at: datetime,
    artifact_sha256: str | None,
    *,
    failed: bool = False,
    response_status: int | None = 200,
    version_note: str = "",
) -> SourceMetadata:
    """Provenance sprawdzenia całej warstwy — także gdy strefy nie wystąpiły."""
    return SourceMetadata(
        source_id=ISOK_SOURCE_ID,
        source_name=ISOK_SOURCE_NAME,
        source_version=f"WFS 2.0.0 {ISOK_TYPE_NAME}{version_note}",
        source_url=source_url,
        fetched_at=fetched_at,
        response_status=response_status,
        artifact_sha256=artifact_sha256,
        confidence=0.0 if failed else 0.85,
        manual_review_required=failed,
    )


def _is_transient_http_fault(response: httpx.Response) -> bool:
    """Błąd HTTP wart ponowienia: przeciążenie/5xx bramy albo znany NPE serwera ISOK pod kodem 400."""
    # 500 też bywa przejściowe: te same adresy odpowiadały potem poprawnie (pomiar 2026-12-23).
    if response.status_code in {429, 500, 502, 503, 504}:
        return True
    return response.status_code == 400 and _ISOK_TRANSIENT_FAULT_MARKER in response.text


async def _read_limited(
    client: httpx.AsyncClient, params: dict[str, str], attempted_at: datetime
) -> httpx.Response:
    """GET z limitem liczonym po dekompresji, sprawdzanym w trakcie pobierania."""
    async with client.stream("GET", settings.isok_wfs_base_url, params=params, timeout=ISOK_TIMEOUT_S) as streamed:
        declared = streamed.headers.get("content-length")
        body = bytearray()
        too_large = bool(declared and declared.isdigit() and int(declared) > ISOK_MAX_RESPONSE_BYTES)
        if not too_large:
            async for chunk in streamed.aiter_bytes():
                body += chunk
                if len(body) > ISOK_MAX_RESPONSE_BYTES:
                    too_large = True
                    break
        if too_large and streamed.is_success:
            raise _ResponseTooLargeError(
                f"Odpowiedź ISOK przekracza limit {ISOK_MAX_RESPONSE_BYTES} bajtów.",
                reason_code=REASON_INVALID_RESPONSE,
                source_metadata=_section_source(
                    str(streamed.url), attempted_at, None, failed=True, response_status=streamed.status_code
                ),
            )
        # Treść jest już zdekodowana, więc nagłówki kompresji nie mogą przejść dalej.
        headers = {key: streamed.headers[key] for key in ("content-type", "last-modified") if key in streamed.headers}
        content = bytes(body)
        del body
        return httpx.Response(streamed.status_code, headers=headers, content=content, request=streamed.request)


async def _fetch_isok_response(
    client: httpx.AsyncClient,
    params: dict[str, str],
) -> _Response:
    request_url = str(httpx.URL(settings.isok_wfs_base_url, params=params))
    attempted_at = datetime.now(timezone.utc)
    parsed = httpx.URL(settings.isok_wfs_base_url)
    if parsed.scheme != "https" or parsed.host not in _ISOK_ALLOWED_HOSTS:
        raise IsokServiceUnavailableError(
            "Adres usługi ISOK nie należy do allowlisty HTTPS.",
            reason_code=REASON_INVALID_RESPONSE,
            source_metadata=_section_source(request_url, attempted_at, None, failed=True, response_status=None),
        )

    last_error: httpx.HTTPError | None = None
    for attempt in range(ISOK_MAX_ATTEMPTS):
        try:
            response = await _read_limited(client, params, attempted_at)
            response.raise_for_status()
            return _Response(response.content, response.text, str(response.url), response_dataset_date(response))
        except IsokServiceUnavailableError:
            raise
        except httpx.TimeoutException as exc:
            last_error = exc
            if attempt + 1 < ISOK_MAX_ATTEMPTS:
                await asyncio.sleep(0.2 * (attempt + 1))
                continue
            raise IsokServiceUnavailableError(
                "Usługa ISOK nie odpowiedziała w wymaganym czasie.",
                reason_code=REASON_TIMEOUT,
                source_metadata=_section_source(request_url, attempted_at, None, failed=True, response_status=None),
            ) from exc
        except httpx.HTTPStatusError as exc:
            last_error = exc
            if _is_transient_http_fault(exc.response) and attempt + 1 < ISOK_MAX_ATTEMPTS:
                await asyncio.sleep(0.2 * (attempt + 1))
                continue
            raise IsokServiceUnavailableError(
                f"Usługa ISOK zwróciła błąd: {exc}",
                reason_code=REASON_HTTP_ERROR,
                source_metadata=_section_source(
                    request_url, attempted_at, None, failed=True, response_status=exc.response.status_code
                ),
            ) from exc
        except httpx.HTTPError as exc:
            last_error = exc
            if attempt + 1 < ISOK_MAX_ATTEMPTS:
                await asyncio.sleep(0.2 * (attempt + 1))
                continue
            raise IsokServiceUnavailableError(
                f"Usługa ISOK zwróciła błąd: {exc}",
                reason_code=REASON_HTTP_ERROR,
                source_metadata=_section_source(request_url, attempted_at, None, failed=True, response_status=None),
            ) from exc
    assert last_error is not None  # pragma: no cover - pętla zawsze zwraca lub podnosi
    raise last_error


def _parse_zone_response(text: str, failure_source: SourceMetadata | None = None) -> list[GmlFeature]:
    """Parsuje odpowiedź WFS na listę cech powierzchniowych w EPSG:2180.

    W odróżnieniu od kiut.py: błąd parsowania, nieoczekiwany układ współrzędnych
    oraz ``ows:ExceptionReport`` podnoszą wyjątek, nie zwracają [] — patrz
    critical_design_deviation w docstringu modułu.
    """
    if not text.strip():
        raise IsokServiceUnavailableError(
            "Pusta odpowiedź ISOK nie potwierdza braku stref w promieniu.",
            reason_code=REASON_INVALID_RESPONSE,
            source_metadata=failure_source,
        )
    try:
        return parse_feature_collection(text)
    except GmlResponseError as exc:
        raise IsokServiceUnavailableError(
            f"Nie udało się sparsować odpowiedzi ISOK: {exc}",
            reason_code=REASON_INVALID_RESPONSE,
            source_metadata=failure_source,
        ) from exc


def _return_period_years(properties: dict) -> int | None:
    """Okres powtarzalności wyłącznie z atrybutu ``returnPeriod`` (kontrakt ISOK).

    Wartość jest przyjmowana tylko jako dodatnia liczba całkowita lat; tekst
    klasy prawdopodobieństwa nie jest źródłem tej liczby.
    """
    for prop_key, value in properties.items():
        if prop_key.lower() != _RETURN_PERIOD_ATTRIBUTE:
            continue
        try:
            period = float(value)
        except (TypeError, ValueError):
            return None
        if period > 0 and period.is_integer():
            return int(period)
        return None
    return None


def _flood_class(properties: dict) -> str | None:
    """Klasa podstawowego scenariusza Q; scenariusze awarii wału są odrębne."""
    likelihood = next(
        (
            str(value).casefold().replace(".", ",")
            for key, value in properties.items()
            if key.casefold() == "qualitativelikelihood"
        ),
        "",
    )
    if "zniszczenia walu" in likelihood or "zniszczenia wału" in likelihood:
        return None
    for category, _label, period, token in _FLOOD_CLASS_SPECS:
        if token in likelihood and _return_period_years(properties) == period:
            return category
    return None


def _severity_from_probability_text(value: str) -> str | None:
    lowered = value.lower().replace(" ", "")
    for token, severity in _FLOOD_PROBABILITY_SEVERITY_RULES:
        if token in lowered:
            return severity
    return None


def _severity_from_return_period(properties: dict) -> tuple[str | None, str | None]:
    """Zapasowa klasyfikacja po okresie powtarzalności (10/100/500 lat)."""
    for prop_key, value in properties.items():
        if prop_key.lower() != _RETURN_PERIOD_ATTRIBUTE:
            continue
        try:
            period = int(round(float(value)))
        except (TypeError, ValueError):
            continue
        severity = _RETURN_PERIOD_SEVERITY.get(period)
        if severity is not None:
            return f"raz na {period} lat", severity
    return None, None


def _classify_flood_probability(properties: dict) -> tuple[str | None, str, str | None]:
    """Zwraca (surowa_wartość_lub_None, severity, warning_lub_None)."""
    raw_value: str | None = None
    for key in _KNOWN_PROBABILITY_ATTRIBUTES:
        for prop_key, value in properties.items():
            if prop_key.lower() != key or not isinstance(value, str):
                continue
            if raw_value is None:
                raw_value = value
            severity = _severity_from_probability_text(value)
            if severity is not None:
                return value, severity, None

    period_label, period_severity = _severity_from_return_period(properties)
    if period_severity is not None:
        return raw_value or period_label, period_severity, None

    if raw_value is not None:
        return (
            raw_value,
            UNKNOWN_PROBABILITY_SEVERITY,
            f"Nierozpoznana klasa prawdopodobieństwa powodzi: {raw_value!r} — "
            f"przyjęto severity={UNKNOWN_PROBABILITY_SEVERITY} ostrożnościowo.",
        )
    return (
        None,
        UNKNOWN_PROBABILITY_SEVERITY,
        "Brak atrybutu klasy prawdopodobieństwa powodzi w danych źródłowych — "
        f"przyjęto severity={UNKNOWN_PROBABILITY_SEVERITY} ostrożnościowo.",
    )


def _build_risk_feature(
    parcel: BaseGeometry,
    zone: BaseGeometry,
    properties: dict,
    source_url: str,
    fetched_at: datetime,
    feature_id: str | None = None,
    *,
    include_near: bool = False,
    search_radius_m: float = FLOOD_SEARCH_RADIUS_M,
) -> RiskFeature | None:
    """
    Zwraca None gdy strefa jest rozłączna z działką (rzeczywiste sprawdzenie
    geometryczne, nie tylko obecność w BBOX).

    Rozróżnia styk brzegowy (zerowe pole przecięcia) od rzeczywistego
    nakładania powierzchni — styk brzegowy dostaje severity='low' i warning
    'boundary_touch' NIEZALEŻNIE od klasy prawdopodobieństwa strefy, żeby nie
    sugerować fałszywie pełnego ryzyka tam, gdzie nie ma rzeczywistego
    nakładania powierzchni.
    """
    distance_m = float(parcel.distance(zone))
    overlaps = parcel.intersects(zone)
    # Szczelina poniżej tolerancji to styk (patrz ``CONTACT_TOLERANCE_M``).
    intersects = overlaps or distance_m < CONTACT_TOLERANCE_M
    if not intersects and (not include_near or distance_m > search_radius_m):
        return None

    intersection_geom = parcel.intersection(zone)
    intersection_area_sqm = intersection_geom.area
    parcel_area = parcel.area
    area_ratio = (intersection_area_sqm / parcel_area) if parcel_area > 0 else 0.0

    probability_class, probability_severity, probability_warning = _classify_flood_probability(properties)
    warnings: list[str] = []
    if probability_warning:
        warnings.append(probability_warning)

    touches_boundary = intersects and intersection_area_sqm < _INTERSECTION_AREA_EPSILON_SQM
    if touches_boundary:
        # Styk brzegowy nadpisuje severity z klasyfikacji prawdopodobieństwa —
        # inaczej użytkownik zobaczyłby np. severity='high' dla działki, która
        # w rzeczywistości tylko dotyka granicy strefy zagrożenia.
        severity = "low"
        warnings.append(
            "boundary_touch: działka styka się z granicą strefy zagrożenia "
            "powodziowego, bez rzeczywistego nakładania powierzchni — nie "
            "traktuj jako pełnego ryzyka."
        )
    elif intersects:
        severity = probability_severity
    else:
        # Bliskość nie jest przecięciem ani oceną prawną. Zachowujemy
        # klasę strefy, lecz severity opisuje wyłącznie jej scenariusz.
        severity = probability_severity

    if overlaps:
        display_geometry = intersection_geom
    elif intersects:
        display_geometry = contact_geometry(parcel, zone)
    else:
        display_geometry = zone.intersection(parcel.buffer(search_radius_m))

    return RiskFeature(
        risk_type="flood",
        severity=severity,
        geometry=display_geometry,
        intersection_area_sqm=intersection_area_sqm,
        area_ratio=area_ratio,
        probability_class=probability_class,
        feature_id=feature_id,
        return_period_years=_return_period_years(properties),
        touches_boundary=touches_boundary,
        distance_m=0.0 if intersects else distance_m,
        proximity_status="intersection" if intersects else "near",
        search_radius_m=search_radius_m,
        flood_class=_flood_class(properties),
        source_metadata=SourceMetadata(
            source_id=ISOK_SOURCE_ID,
            source_name=ISOK_SOURCE_NAME,
            source_url=source_url,
            fetched_at=fetched_at,
            confidence=0.85 if probability_class else 0.4,
            manual_review_required=(probability_class is None),
        ),
        warnings=warnings,
    )
