"""Równoległa orkiestracja kontekstu działki z KIUT, ISOK, GDOŚ i NMT.

``analyze_context`` używa jednego współdzielonego ``httpx.AsyncClient`` dla
wszystkich sekcji, aby jedna analiza nie tworzyła kilku niezależnych pul
połączeń. Każda sekcja jest finalizowana osobno, dzięki czemu niedostępność lub
błąd jednego źródła nie usuwa poprawnych wyników pozostałych źródeł.

Sekcje nie są równorzędne pod względem wpływu na wynik analizy:

* KIUT, ISOK i GDOŚ opisują ograniczenia istotne prawnie albo bezpieczeństwowo
  (``critical_sections``). Od AU-104 status nagłówkowy analizy nie jest liczony z tej listy, tylko z kompletności
  sekcji (``services/completeness.py``, ADR-022): ISOK, GDOŚ i NMT muszą być ``available``, a uzbrojenie terenu
  (tylko podgląd KIUT) jest poza zakresem. Metoda ``critical_sections`` zostaje jako opis krytyczności źródeł.
* NMT opisuje rzeźbę terenu — informację kosztową i projektową, nie zakaz.
  Brak danych wysokościowych musi być widoczny jako ostrzeżenie sekcji; od AU-104 niesprawdzony teren jest
  też widoczny na pasku kompletności (nie jest już pomijany w statusie).

KIUT stosuje ten sam kontrakt co ISOK i GDOŚ: ``fetch_kiut_network_section``
zwraca sekcję z provenance zapytania (także przy braku sieci) albo podnosi
``KiutServiceUnavailableError`` (timeout, błąd HTTP/transportu, odpowiedź
niepoprawna lub niekompletna) i ``KiutSourceNotRunnableError`` (guard katalogu
zablokował źródło przed wysłaniem żądania). Oba wyjątki są finalizowane jako
``unavailable`` z ``reason_code`` i provenance próby — nigdy jako ``available``
z pustą listą, bo pusta lista oznacza wyłącznie sprawdzony brak sieci.

Awaria KIUT (timeout, błąd HTTP, odpowiedź niepoprawna) jest jawnym ``unavailable``
sekcji — sieć mogła istnieć. Do czasu potwierdzenia kontraktu wektorowego uzbrojenie terenu jest poza zakresem
kompletności (ADR-022), więc nie wpływa na status nagłówkowy. Zablokowanie źródła przez guard katalogu
(``VECTOR_SOURCE_NOT_CONFIRMED``) jest natomiast znaną, stałą luką: geometria
KIUT nie bierze wtedy udziału w obliczeniach, a podgląd i pokrycie zapewnia
osobny wskaźnik WMS. Ta luka jest widoczna jako ostrzeżenie i ``unavailable``
sekcji, ale nie blokuje statusu ``complete`` — inaczej żadna analiza nie mogłaby
go osiągnąć, dopóki kontrakt KIUT/GESUT nie zostanie potwierdzony.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field, replace
from typing import Any, Literal

import httpx
from shapely.geometry.base import BaseGeometry

from app.core.timing import stage
from app.modules.analysis.application.environment import EnvironmentalSectionPort
from app.modules.analysis.infrastructure.environment_wfs import GdosWfsAdapter, IsokWfsAdapter
from app.schemas.analyze import SourceMetadata
from app.services.gdos import (
    GdosServiceUnavailableError,
    fetch_nature_protection_section,
)
from app.services.isok import IsokServiceUnavailableError, fetch_flood_risk_section
from app.services.kiut import (
    REASON_VECTOR_SOURCE_NOT_CONFIRMED,
    KiutServiceUnavailableError,
    KiutSourceNotRunnableError,
    bbox_from_geometry,
    fetch_kiut_network_section,
)
from app.services.nmt import (
    REASON_AREA_LIMIT,
    REASON_HTTP_ERROR,
    REASON_PARTIAL_COVERAGE,
    REASON_REPORTED_ERROR,
    NmtServiceUnavailableError,
    fetch_terrain_extremes,
    fetch_terrain_extremes_in_parts,
)
from app.shared.geometry import GeometryPayload

logger = logging.getLogger(__name__)

SectionName = Literal["kiut", "isok", "gdos", "nmt"]

# Kontrolowane wyjątki niedostępności — mapowane na status ``unavailable``
# zamiast na nieoczekiwany błąd sekcji.
_EXPECTED_UNAVAILABLE_ERRORS: tuple[type[Exception], ...] = (
    KiutServiceUnavailableError,
    KiutSourceNotRunnableError,
    IsokServiceUnavailableError,
    GdosServiceUnavailableError,
    NmtServiceUnavailableError,
)


@dataclass(frozen=True)
class ContextSectionResult:
    """Zunifikowany wynik jednej sekcji kontekstu działki.

    ``data`` zawiera surowe obiekty domenowe sekcji: ``NetworkFeature``,
    ``RiskFeature``, ``NatureProtectionFeature`` albo jeden pomiar NMT
    (``TerrainExtremes`` lub ``TerrainNoCoverage``). Lista jest typowana jako
    ``list[Any]`` z powodu heterogeniczności tych modeli. ``reason_code`` niesie
    kod przyczyny niedostępności, jeżeli źródło go podało.
    """

    section: SectionName
    status: Literal["available", "unavailable", "error"]
    data: list[Any] = field(default_factory=list)
    proximities: list[Any] = field(default_factory=list)
    source_metadata: SourceMetadata | None = None
    warnings: list[str] = field(default_factory=list)
    reason_code: str | None = None
    # Brak, który nie odbiera wyniku sekcji (np. sama kontrola krzyżowa) — nie jest błędem.
    informational: bool = False

    @property
    def is_known_source_gap(self) -> bool:
        """Źródło zablokowane przez katalog — stała, jawna luka, nie awaria."""
        return (
            self.section == "kiut"
            and self.status == "unavailable"
            and self.reason_code == REASON_VECTOR_SOURCE_NOT_CONFIRMED
        )


@dataclass(frozen=True)
class ContextResult:
    """Zagregowany wynik z jedną sekcją KIUT, ISOK, GDOŚ i NMT."""

    kiut: ContextSectionResult
    isok: ContextSectionResult
    gdos: ContextSectionResult
    nmt: ContextSectionResult

    def sections(self) -> tuple[ContextSectionResult, ...]:
        """Wszystkie sekcje kontekstu w stałej kolejności prezentacji.

        Metoda istnieje, aby dodanie kolejnej sekcji nie wymagało odnalezienia
        każdego miejsca, które wylicza sekcje ręcznie — inaczej nowe źródło po
        cichu nie trafiłoby do ostrzeżeń ani do rejestru źródeł.
        """
        return (self.kiut, self.isok, self.gdos, self.nmt)

    def critical_sections(self) -> tuple[ContextSectionResult, ...]:
        """Sekcje, których niedostępność obniża status całej analizy.

        NMT jest celowo pominięty: rzeźba terenu jest informacją projektową,
        a nie ograniczeniem prawnym, więc jej brak nie może oznaczać, że analiza
        ograniczeń jest niepełna. KIUT zablokowany przez guard katalogu
        (``is_known_source_gap``) także jest pominięty — patrz docstring modułu.
        """
        if self.kiut.is_known_source_gap:
            return (self.isok, self.gdos)
        return (self.kiut, self.isok, self.gdos)


async def analyze_context(parcel_geometry: BaseGeometry) -> ContextResult:
    """Pobiera równolegle kontekst KIUT, ISOK, GDOŚ i NMT dla działki.

    Operacje współdzielą jeden ``httpx.AsyncClient`` i są uruchamiane przez
    ``asyncio.gather(return_exceptions=True)``. Kontrolowana niedostępność
    ISOK/GDOŚ/NMT oraz każdy nieoczekiwany wyjątek są mapowane na wynik
    konkretnej sekcji i nigdy nie przerywają pozostałych operacji.
    """
    parcel_bounds = bbox_from_geometry(parcel_geometry)
    parcel_payload = GeometryPayload(wkt=parcel_geometry.wkt)
    async with httpx.AsyncClient() as client:
        isok_port = IsokWfsAdapter(client, fetcher=fetch_flood_risk_section)
        gdos_port = GdosWfsAdapter(client, fetcher=fetch_nature_protection_section)
        kiut_outcome, isok_outcome, gdos_outcome, nmt_outcome = await asyncio.gather(
            _run_kiut_section(parcel_bounds, client),
            _run_isok_section(parcel_payload, isok_port),
            _run_gdos_section(parcel_payload, gdos_port),
            _run_nmt_section(parcel_geometry, client),
            return_exceptions=True,
        )

    return ContextResult(
        kiut=_finalize_section("kiut", kiut_outcome),
        isok=_finalize_section("isok", isok_outcome),
        gdos=_finalize_section("gdos", gdos_outcome),
        nmt=_finalize_section("nmt", nmt_outcome),
    )


async def complete_nmt_section(
    context: ContextResult,
    parcel_geometry: BaseGeometry,
    *,
    raster_has_heights: bool,
) -> ContextResult:
    """Domyka sekcję NMT dla obrysu większego niż limit usługi (10 ha na zapytanie).

    Gdy raster WCS dał wysokości, brakuje tylko kontroli krzyżowej: nie wysyłamy dodatkowych
    zapytań, bo rzadsza siatka usługi nie jest wzorcem dla rastra 1 m. Gdy raster ich nie dał,
    pytamy o części obrysu — usługa jest wtedy jedynym źródłem wysokości.
    """
    if context.nmt.reason_code != REASON_AREA_LIMIT:
        return context
    if raster_has_heights:
        return replace(
            context,
            nmt=replace(
                context.nmt,
                informational=True,
                warnings=[
                    "Kontroli krzyżowej GetMinMaxByPolygon nie wykonano: działka przekracza limit "
                    "10 ha na zapytanie tej usługi. Wysokości pochodzą z rastra WCS."
                ],
            ),
        )
    try:
        with stage("nmt_extremes_parts"):
            outcome: Any = [await fetch_terrain_extremes_in_parts(parcel_geometry)]
    except Exception as exc:  # noqa: BLE001 - granica sekcji informacyjnej
        outcome = exc
    return replace(context, nmt=_finalize_section("nmt", outcome))


async def _run_kiut_section(
    parcel_bounds: tuple[float, float, float, float],
    client: httpx.AsyncClient,
) -> Any:
    """Zwraca sekcję KIUT z provenance zapytania także przy braku sieci."""
    start = time.monotonic()
    try:
        with stage("kiut_network"):
            return await fetch_kiut_network_section(parcel_bounds, client=client)
    finally:
        logger.info("Sekcja KIUT zakończona po %.3fs.", time.monotonic() - start)


async def _run_isok_section(
    parcel: GeometryPayload,
    port: EnvironmentalSectionPort[Any],
) -> Any:
    """Zwraca sekcję ISOK z provenance zapytania także przy braku stref."""
    start = time.monotonic()
    try:
        with stage("isok_flood"):
            return await port.fetch(parcel)
    finally:
        logger.info("Sekcja ISOK zakończona po %.3fs.", time.monotonic() - start)


async def _run_gdos_section(
    parcel: GeometryPayload,
    port: EnvironmentalSectionPort[Any],
) -> Any:
    """Zwraca sekcję GDOŚ z provenance zapytania także przy braku przecięć."""
    start = time.monotonic()
    try:
        with stage("gdos_nature"):
            return await port.fetch(parcel)
    finally:
        logger.info("Sekcja GDOŚ zakończona po %.3fs.", time.monotonic() - start)


async def _run_nmt_section(
    parcel_geometry: BaseGeometry,
    client: httpx.AsyncClient,
) -> list[Any]:
    """Uruchamia sekcję NMT i opakowuje jej jedyny wynik w listę.

    ``fetch_terrain_extremes`` zwraca pomiar (``TerrainExtremes``) albo jawny
    brak pokrycia (``TerrainNoCoverage``) z provenance zapytania. Oba przypadki
    finalizują sekcję jako dostępną — brak pokrycia NMT nie jest awarią usługi,
    ale też nie jest pustą listą, którą dałoby się pomylić z płaskim terenem.
    """
    start = time.monotonic()
    try:
        with stage("nmt_extremes"):
            return [await fetch_terrain_extremes(parcel_geometry, client=client)]
    finally:
        logger.info("Sekcja NMT zakończona po %.3fs.", time.monotonic() - start)


def _finalize_section(
    section: SectionName,
    outcome: Any,
) -> ContextSectionResult:
    """Mapuje wynik ``gather`` na dostępny, niedostępny albo błędny wynik.

    Kontrolowane wyjątki KIUT/ISOK/GDOŚ/NMT oznaczają oczekiwaną niedostępność
    usługi albo zablokowanie źródła. Inne wyjątki oznaczają nieoczekiwany błąd. Poprawna lista, także
    pusta, oznacza dostępność sekcji. Jeżeli kontrolowany wyjątek niesie
    provenance nieudanej próby (``source_metadata``) i kod przyczyny, są one
    zachowane — niepełny wynik nadal dokumentuje zapytanie.
    """
    if isinstance(outcome, _EXPECTED_UNAVAILABLE_ERRORS):
        logger.warning(
            "Sekcja %s niedostępna; error_type=%s reason_code=%s",
            section,
            type(outcome).__name__,
            getattr(outcome, "reason_code", None),
        )
        return ContextSectionResult(
            section=section,
            status="unavailable",
            source_metadata=getattr(outcome, "source_metadata", None),
            reason_code=getattr(outcome, "reason_code", None),
            warnings=[_unavailable_warning(section, outcome)],
        )

    if isinstance(outcome, BaseException):
        logger.error(
            "Sekcja %s zakończona nieoczekiwanym błędem; error_type=%s",
            section,
            type(outcome).__name__,
        )
        return ContextSectionResult(
            section=section,
            status="error",
            warnings=[f"Wystąpił nieoczekiwany błąd podczas pobierania danych sekcji {section}."],
        )

    # Sekcje KIUT/ISOK/GDOŚ zwracają obiekt z ``features`` i provenance całego
    # zapytania — dzięki temu „sprawdzono, brak obiektów” ma znane źródło.
    features = getattr(outcome, "features", None)
    if features is not None:
        data = list(features)
        source_metadata = outcome.source_metadata
    else:
        data = outcome
        source_metadata = outcome[0].source_metadata if outcome else None
    return ContextSectionResult(
        section=section,
        status="available",
        data=data,
        proximities=list(getattr(outcome, "proximities", []) or []),
        source_metadata=source_metadata,
        warnings=_collect_feature_warnings(data),
    )


def _unavailable_warning(section: SectionName, outcome: BaseException) -> str:
    if isinstance(outcome, KiutSourceNotRunnableError):
        return (
            "Wektorowe dane sieci uzbrojenia KIUT/GESUT nie są dostępne "
            "(brak potwierdzonego kontraktu źródła) — brak danych nie oznacza "
            "braku sieci."
        )
    display_name = {"gdos": "GDOŚ"}.get(section, section.upper())
    if isinstance(outcome, NmtServiceUnavailableError):
        permanent = _permanent_nmt_warning(outcome)
        if permanent is not None:
            return permanent
    return f"Usługa {display_name} jest tymczasowo niedostępna — dane tej sekcji mogą być niepełne."


def _permanent_nmt_warning(error: NmtServiceUnavailableError) -> str | None:
    """Tekst dla przyczyn, których ponowienie nie usunie; ``None`` dla chwilowej niedostępności."""
    status = error.source_metadata.response_status if error.source_metadata else None
    if error.reason_code == REASON_AREA_LIMIT:
        return (
            "Rzeźby terenu nie ustalono: działka przekracza limit powierzchni usługi NMT (10 ha na "
            "zapytanie, także po podziale na dopuszczalną liczbę części). Ponowienie tego nie zmieni; "
            "brak danych nie oznacza płaskiego terenu."
        )
    if error.reason_code == REASON_PARTIAL_COVERAGE:
        return (
            "Rzeźby terenu nie ustalono: usługa NMT ma dane tylko dla części działki. "
            "Brak danych nie oznacza płaskiego terenu."
        )
    if error.reason_code == REASON_REPORTED_ERROR or (
        error.reason_code == REASON_HTTP_ERROR and status is not None and 400 <= status < 500
        and status != 429
    ):
        return (
            "Usługa NMT odrzuciła zapytanie o tę działkę — dane tej sekcji są niedostępne. "
            "Brak danych nie oznacza płaskiego terenu."
        )
    return None


def _collect_feature_warnings(features: list[Any]) -> list[str]:
    """Zbiera pojedyncze ``warning`` i listowe ``warnings`` cech domenowych."""
    collected: list[str] = []
    for feature in features:
        single = getattr(feature, "warning", None)
        if single:
            collected.append(single)
        collected.extend(getattr(feature, "warnings", []) or [])
    return collected
