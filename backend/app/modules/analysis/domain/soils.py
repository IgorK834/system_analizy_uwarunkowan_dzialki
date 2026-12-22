"""Czysta domena kontekstu glebowo-rolniczego (#321, AU-215, ADR-074; źródło: Mapa glebowo-rolnicza GUGiK, WMS Geoportalu).

Usługa jest **wyłącznie WMS** (WFS i REST są wyłączone, odpowiadają 401). Z WMS pobieramy atrybuty konturu glebowego pod wybranym
punktem (GetFeatureInfo — identyfikacja wektora po stronie serwera, a nie obliczenia na rastrze obrazu). Model zawiera więc tylko
**fakty punktowe**: jakie kontury (kompleks przydatności rolniczej, typ/podtyp, podłoże…) leżą pod punktami próbkowania działki
(ten sam rozkład punktów co przy rejestrach NID WMS). Brak pola przecięcia, udziału procentowego i odległości: to jest zasada
„małej skali” właściciela projektu (ADR-064) — dane archiwalne (wektoryzacja map z lat 60.–70., atrybut AKTUALNOSC) nie mają precyzji
ewidencyjnej. Kody (np. kompleks ``6``, typ ``Bk``) przekazujemy dosłownie; własnej interpretacji ani oceny żyzności nie dodajemy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Final

SOILS_SOURCE_ID: Final[str] = "geoportal_soil_agri_wms"
LAYER_CONTOURS: Final[str] = "0"
LAYER_COVERAGE: Final[str] = "1"

REASON_NOT_MAPPED: Final[str] = "SOILS_POINTS_OUTSIDE_COVERAGE"
REASON_NO_CONTOUR: Final[str] = "SOILS_NO_CONTOUR_UNDER_POINTS"
REASON_PARTIAL_PROBES: Final[str] = "SOILS_PROBE_PARTIAL"
REASON_UNAVAILABLE: Final[str] = "SOILS_UNAVAILABLE"
REASON_CONTRACT_MISMATCH: Final[str] = "SOILS_CONTRACT_MISMATCH"
REASON_SERVICE_ERROR: Final[str] = "SOILS_SERVICE_ERROR"
REASON_SERVICE_TIMEOUT: Final[str] = "SOILS_SERVICE_TIMEOUT"
REASON_SOURCE_NOT_RUNNABLE: Final[str] = "SOILS_SOURCE_NOT_RUNNABLE"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"
REASON_FEATURE_DISABLED: Final[str] = "FEATURE_DISABLED"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"

# Co ta sekcja NIE obejmuje (klucze etykiet ``soils_not_covered`` w ``shared/labels.pl.json``).
NOT_COVERED: Final[tuple[str, ...]] = (
    "fertility_assessment",
    "egib_soil_classes",
    "soil_profile",
    "complex_dictionary",
    "climate",
)

SOILS_DISCLAIMER: Final[str] = (
    "Kontury glebowe pochodzą z Mapy glebowo-rolniczej GUGiK (usługa WMS Geoportalu). To dane archiwalne, w części wektoryzowane z map "
    "z lat 60.–70. (rok stanu w polu „aktualność”), sprawdzane w wybranych punktach działki: obecność konturu jest faktem, ale "
    "granice wydzieleń, pola ani udziały nie są podawane, a kontur leżący na działce poza punktami próbkowania mógł nie zostać "
    "wskazany. Kody kompleksu i typu gleby podano bez interpretacji (opis w legendzie usługi); sekcja nie ocenia żyzności ani "
    "klasy bonitacyjnej (EGiB) i nie zastępuje badania gruntu."
)
PROBE_NOTE: Final[str] = (
    "Sprawdzono wyłącznie punkty działki (wnętrze, siatka 3×3 i wierzchołki, najwyżej tyle, ile ustawia konfiguracja). Lista konturów "
    "nie jest pełnym wykazem wydzieleń pod działką i nie ma pola ani procentowego udziału."
)


@dataclass(frozen=True)
class SoilContour:
    """Atrybuty konturu glebowego z GetFeatureInfo (wartości tekstowe bez interpretacji; ``None`` — pole ``Null`` w usłudze)."""

    contour_id: str  # ESRI_OID (stabilny w obrębie wydania usługi)
    local_id: str | None
    complex_code: str | None
    type_subtype: str | None
    substrate: tuple[str, ...]
    skeleton: tuple[str, ...]
    organic_soil: tuple[str, ...]
    source_study: str | None
    currency_date: str | None  # AKTUALNOSC (rok/data stanu opracowania) — jak w źródle
    version_date: date | None  # WERSJAOBIEKTU (data wersji obiektu wektorowego)
    flooded_area: bool | None
    remarks: str | None


@dataclass(frozen=True)
class ProbeObservation:
    """Wynik jednego punktu: kontur albo jego brak oraz (opcjonalnie) informacja o zasięgu opracowania."""

    index: int
    contour: SoilContour | None
    in_coverage: bool | None  # ``None`` — nie pytano o zasięg


@dataclass(frozen=True)
class SoilsProvenance:
    url: str
    fetched_at: datetime
    sha256: str | None
    request_count: int


@dataclass(frozen=True)
class SoilsFetch:
    observations: tuple[ProbeObservation, ...]
    failed_points: int
    first_error: str | None
    provenance: SoilsProvenance


@dataclass(frozen=True)
class SoilsOutcome:
    status: str
    reason_code: str | None
    points_total: int = 0
    points_checked: int = 0
    contours: tuple[SoilContour, ...] = ()
    hits: dict[str, int] = field(default_factory=dict)
    provenance: SoilsProvenance | None = None
    source_url: str | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)


def contour_hits(observations: tuple[ProbeObservation, ...]) -> dict[str, int]:
    """Liczba różnych punktów próbkowania, w których wskazano dany kontur."""
    points: dict[str, set[int]] = {}
    for item in observations:
        if item.contour is not None:
            points.setdefault(item.contour.contour_id, set()).add(item.index)
    return {key: len(value) for key, value in points.items()}


def distinct_contours(observations: tuple[ProbeObservation, ...]) -> tuple[SoilContour, ...]:
    """Różne kontury w kolejności pierwszego trafienia (punkt wewnętrzny pierwszy)."""
    seen: dict[str, SoilContour] = {}
    for item in observations:
        if item.contour is not None and item.contour.contour_id not in seen:
            seen[item.contour.contour_id] = item.contour
    return tuple(seen.values())
