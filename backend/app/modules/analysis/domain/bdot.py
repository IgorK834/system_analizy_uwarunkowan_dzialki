"""Wspólne pojęcia kontekstu z lokalnego wydania BDOT10k: drogi (BK-305) i zabudowa sąsiednia (BK-304).

Wydanie to paczka jednego powiatu; zasięgiem wydania jest granica tego powiatu. Wyszukiwanie przy granicy łączy wszystkie
aktywne wydania, których zasięg leży w promieniu wyszukiwania (#359). Brak wydania dla obszaru działki to
``no_coverage`` — nigdy „brak drogi” ani „brak budynków”. Moduł jest czysty (bez SQL i HTTP).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Final

BDOT10K_SOURCE_ID: Final[str] = "bdot10k"
# Obiekty uwzględniane w kontekście to wyłącznie istniejące (nie „w budowie”, „nieczynny”, „zniszczony”).
IN_OPERATION: Final[str] = "eksploatowany"

# Kody przyczyn statusów innych niż ``available`` (wspólne dla dróg i zabudowy).
REASON_NO_ACTIVE_RELEASE: Final[str] = "NO_ACTIVE_RELEASE"
REASON_OUTSIDE_COVERAGE: Final[str] = "OUTSIDE_COVERAGE"
REASON_SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE: Final[str] = "SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE"
REASON_QUERY_TIMEOUT: Final[str] = "QUERY_TIMEOUT"
REASON_DATABASE_ERROR: Final[str] = "DATABASE_ERROR"
REASON_SOURCE_NOT_RUNNABLE: Final[str] = "SOURCE_NOT_RUNNABLE"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"
REASON_TOO_MANY_CANDIDATES: Final[str] = "TOO_MANY_CANDIDATES"
# Tolerancja styku sąsiednich powiatów, m. Granice powiatu w dwóch paczkach nie są identyczne: dla pary 1418/1465
# (2026-12-25) wspólny odcinek ma ok. 100 szczelin o szerokości do 0,83 m i nakładki do ok. 3 m. Punkt odległy o nie
# więcej niż tyle od DWÓCH wydań naraz uznajemy za pokryty; na zewnętrznej granicy (jedno wydanie) tolerancji nie ma,
# więc brakujący sąsiad nadal daje pokrycie częściowe.
SEAM_TOLERANCE_M: Final[float] = 1.0

# Wydanie deklaruje obiekty (liczniki w ``bdot_releases``), ale tabela nie ma dla niego wierszy: import niepełny albo wycięty.
REASON_EMPTY_PARTITION: Final[str] = "EMPTY_PARTITION"


@dataclass(frozen=True)
class BdotReleaseRef:
    """Aktywne wydanie powiatu przypięte do jednego zapytania (a więc do snapshotu analizy)."""

    data_release_id: int
    version_label: str
    teryt_powiat: str
    published_at: datetime | None = None
    package_sha256: str | None = None
    data_as_of: date | None = None
    source_id: str = BDOT10K_SOURCE_ID
    # Odległość zasięgu wydania od działki w chwili wyboru (m); nie wchodzi do kontraktu ani porównań.
    distance_m: float = field(default=0.0, compare=False)


def releases_within(releases: Sequence[BdotReleaseRef], radius_m: float) -> tuple[BdotReleaseRef, ...]:
    """Wydania potrzebne dla promienia ``radius_m``: główne (pierwsze) oraz sąsiednie w jego zasięgu (z tolerancją styku)."""
    return tuple(releases[:1]) + tuple(
        item for item in releases[1:] if item.distance_m <= radius_m + SEAM_TOLERANCE_M
    )


def merge_releases(*groups: Sequence[BdotReleaseRef]) -> tuple[BdotReleaseRef, ...]:
    """Suma wydań użytych przez kilka zapytań jednej sekcji, bez powtórzeń, w kolejności pierwszego użycia."""
    merged: dict[int, BdotReleaseRef] = {}
    for group in groups:
        for item in group:
            merged.setdefault(item.data_release_id, item)
    return tuple(merged.values())


def mixed_dates_warnings(releases: Sequence[BdotReleaseRef]) -> list[str]:
    """Jawny komunikat, gdy wynik łączy powiaty o różnym stanie danych."""
    if len({item.data_as_of for item in releases}) < 2:
        return []
    listed = "; ".join(
        f"powiat {item.teryt_powiat}: stan danych na {item.data_as_of.isoformat() if item.data_as_of else 'nieustalony'}"
        for item in releases
    )
    return [f"Wynik łączy wydania BDOT10k o różnym stanie danych ({listed})."]


def class_not_imported_warnings(skipped: Sequence[BdotReleaseRef], class_label: str) -> list[str]:
    """Sąsiednie wydanie bez wymaganej klasy nie pokrywa obszaru dla tego zapytania."""
    return [
        f"Wydanie BDOT10k sąsiedniego powiatu {item.teryt_powiat} nie zawiera klasy: {class_label} — jego obszaru nie sprawdzono."
        for item in skipped
    ]


@dataclass(frozen=True)
class CoverageCheck:
    """Czy działka i obszar wyszukiwania leżą w zasięgu wydania (granica powiatu)."""

    parcel_covered: bool
    search_area_covered: bool
