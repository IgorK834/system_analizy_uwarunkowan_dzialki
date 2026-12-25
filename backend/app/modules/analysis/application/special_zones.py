"""Przypadki użycia: strefy ochronne i ograniczenia specjalne (#322, AU-216, ADR-069).

Cztery podwarstwy są liczone niezależnie (każda z innego źródła), a ich statusy są rozłączne
(``available | no_match | no_coverage | unavailable | unknown``):

* ``analyze_cpk`` — obszary CPK z usługi WFS GUGiK (cztery warstwy pobierane osobno; awaria jednej warstwy nie jest „brakiem obszaru”);
* ``analyze_cemeteries`` — cmentarze z lokalnego wydania BDOT10k (``OT_KUSC_A``), jak linie energetyczne: brak wydania albo klasy to
  ``no_coverage``, nigdy „brak cmentarza”;
* ``analyze_spa`` — rejestr uzdrowisk po kodzie TERYT gminy (granice stref A, B, C nie są dostępne);
* tereny zamknięte nie mają źródła (``closed_areas``) — stała podwarstwa ``no_coverage`` budowana w serwisie.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Protocol

from shapely import from_wkt

from app.modules.analysis.application.bdot_ports import BdotIndexError, BdotReleaseLocator
from app.modules.analysis.domain.bdot import BdotReleaseRef, class_not_imported_warnings, mixed_dates_warnings
from app.modules.analysis.domain.special_zones import (
    CPK_LAYER_KINDS,
    REASON_CEMETERIES_CLASS_NOT_IMPORTED,
    REASON_CEMETERIES_NO_RELEASE,
    REASON_CEMETERIES_OUTSIDE_COVERAGE,
    REASON_CEMETERIES_PARTIAL_COVERAGE,
    REASON_CPK_CONTRACT_MISMATCH,
    REASON_CPK_PARTIAL,
    REASON_CPK_UNAVAILABLE,
    REASON_NO_FEATURES_IN_RADIUS,
    REASON_SOURCE_NOT_RUNNABLE,
    REASON_SPA_COMMUNE_UNKNOWN,
    REASON_SPA_REGISTER_UNAVAILABLE,
    REASON_SPA_ZONES_NOT_LOCATED,
    REASON_UNEXPECTED_ERROR,
    CemeteryCandidate,
    CemeteryFeature,
    CemeterySummary,
    CpkCandidate,
    CpkFeature,
    CpkSummary,
    SpaEntry,
    measure_cemeteries,
    measure_cpk,
    summarize_cemeteries,
    summarize_cpk,
)
from app.shared.provenance import Provenance

_CEMETERY_OPERATION = "PostGIS:ST_DWithin+ST_Distance(bdot_network_features:OT_KUSC_A)"


class SpecialZonesServiceError(Exception):
    """Błąd całego zapytania (np. pusta geometria) z kodem przyczyny."""

    def __init__(self, reason_code: str, message: str = "") -> None:
        super().__init__(message or reason_code)
        self.reason_code = reason_code


# --- CPK ---------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CpkFetch:
    """Surowy wynik adaptera: każda warstwa ma obiekty albo kod błędu (nigdy oba)."""

    features: dict[str, tuple[CpkFeature, ...]]
    errors: dict[str, str]
    fetched_at: datetime
    source_url: str
    artifact_sha256: str | None
    request_count: int


class CpkPort(Protocol):
    source_url: str

    def fetch(self, parcel_wkt: str, radius_m: float) -> CpkFetch: ...


@dataclass(frozen=True)
class CpkOutcome:
    status: str
    reason_code: str | None
    radius_m: float | None = None
    items: tuple[CpkCandidate, ...] = ()
    summary: CpkSummary | None = None
    truncated: bool = False
    layers_failed: tuple[tuple[str, str], ...] = ()
    fetched_at: datetime | None = None
    source_url: str | None = None
    artifact_sha256: str | None = None
    request_count: int = 0
    warnings: tuple[str, ...] = field(default_factory=tuple)


def analyze_cpk(port: CpkPort | None, parcel_wkt: str | None, *, radius_m: float, candidate_limit: int) -> CpkOutcome:
    """Obszary CPK w promieniu; błąd źródła nigdy nie jest „brakiem obszaru”."""
    if port is None:
        return CpkOutcome("unavailable", REASON_SOURCE_NOT_RUNNABLE, radius_m=radius_m)
    if not parcel_wkt:
        return CpkOutcome("unknown", REASON_UNEXPECTED_ERROR, radius_m=radius_m, source_url=port.source_url)
    try:
        parcel = from_wkt(parcel_wkt)
        if parcel.is_empty or parcel.area <= 0:
            raise SpecialZonesServiceError(REASON_CPK_CONTRACT_MISMATCH, "Pusta geometria działki.")
        fetched = port.fetch(parcel_wkt, radius_m)
    except SpecialZonesServiceError as exc:
        return CpkOutcome("unavailable", exc.reason_code, radius_m=radius_m, source_url=port.source_url)
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd to „nie ustalono”, nie brak obszaru
        return CpkOutcome("unknown", REASON_UNEXPECTED_ERROR, radius_m=radius_m, source_url=port.source_url)

    all_features = [feature for layer in CPK_LAYER_KINDS if layer in fetched.features for feature in fetched.features[layer]]
    items = measure_cpk(parcel, all_features, radius_m)
    failed = tuple(sorted(fetched.errors.items()))
    common = {
        "radius_m": radius_m, "layers_failed": failed, "fetched_at": fetched.fetched_at, "source_url": fetched.source_url,
        "artifact_sha256": fetched.artifact_sha256, "request_count": fetched.request_count,
    }
    warnings: list[str] = []
    if failed:
        warnings.append(
            "Nie wszystkie warstwy obszarów CPK udało się sprawdzić (" + ", ".join(layer for layer, _ in failed) + ") — brak danych nie "
            "oznacza braku obszaru."
        )
    if not items:
        if failed:
            return CpkOutcome("unavailable", failed[0][1] or REASON_CPK_UNAVAILABLE, warnings=tuple(warnings), **common)  # type: ignore[arg-type]
        return CpkOutcome(
            "no_match", REASON_NO_FEATURES_IN_RADIUS, summary=summarize_cpk([]), **common  # type: ignore[arg-type]
        )
    truncated = len(items) > candidate_limit
    kept = items[:candidate_limit]
    if truncated:
        warnings.append(f"Pokazano {candidate_limit} z {len(items)} najbliższych obszarów CPK.")
    return CpkOutcome(
        "available", REASON_CPK_PARTIAL if failed else None, items=tuple(kept), summary=summarize_cpk(items), truncated=truncated,
        warnings=tuple(warnings), **common,  # type: ignore[arg-type]
    )


# --- cmentarze (BDOT10k) ------------------------------------------------------------------------------------------------


class CemeteryIndex(BdotReleaseLocator, Protocol):
    """Port indeksu przestrzennego cmentarzy ``OT_KUSC_A`` (EPSG:2180)."""

    def cemetery_class_imported(self, release: BdotReleaseRef) -> bool:
        """Czy wydanie zawiera kompletnie zaimportowaną klasę cmentarzy (``class_stats.cemeteries.complete``)."""
        ...

    def cemeteries(self, releases: Sequence[BdotReleaseRef], parcel_wkt: str, radius_m: float, limit: int) -> list[CemeteryFeature]:
        """Cmentarze w odległości najwyżej ``radius_m`` od działki, od najbliższego; do ``limit``."""
        ...


@dataclass(frozen=True)
class CemeteriesOutcome:
    status: str
    reason_code: str | None
    provenance: Provenance | None = None
    radius_m: float | None = None
    items: tuple[CemeteryCandidate, ...] = ()
    summary: CemeterySummary | None = None
    truncated: bool = False
    search_area_within_coverage: bool | None = None
    release: BdotReleaseRef | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)
    releases: tuple[BdotReleaseRef, ...] = ()


def analyze_cemeteries(
    parcel_wkt: str | None, index: CemeteryIndex | None, *, radius_m: float, candidate_limit: int
) -> CemeteriesOutcome:
    """Cmentarze w promieniu od działki; brak pokrycia ani błąd źródła nigdy nie stają się „brakiem cmentarza”."""
    started = datetime.now(timezone.utc)
    if index is None:
        return CemeteriesOutcome("unavailable", REASON_SOURCE_NOT_RUNNABLE, radius_m=radius_m)
    if not parcel_wkt:
        return CemeteriesOutcome("unknown", REASON_UNEXPECTED_ERROR, radius_m=radius_m)
    release: BdotReleaseRef | None = None
    used: tuple[BdotReleaseRef, ...] = ()
    try:
        parcel = from_wkt(parcel_wkt)
        available = index.releases_for(parcel_wkt, radius_m + 10.0)
        release = available[0] if available else None
        if release is None:
            if not index.has_active_releases():
                return _no_coverage(started, radius_m, REASON_CEMETERIES_NO_RELEASE, release,
                                    "Brak aktywnego wydania danych BDOT10k — cmentarzy nie sprawdzono. Nie oznacza to braku cmentarza.")
            return _no_coverage(started, radius_m, REASON_CEMETERIES_OUTSIDE_COVERAGE, release,
                                "Działka leży poza zasięgiem zaimportowanych powiatów BDOT10k — cmentarzy nie sprawdzono. "
                                "Nie oznacza to braku cmentarza.")
        if not index.cemetery_class_imported(release):
            return _no_coverage(started, radius_m, REASON_CEMETERIES_CLASS_NOT_IMPORTED, release,
                                "Wydanie BDOT10k tego powiatu nie zawiera klasy cmentarzy (OT_KUSC_A) — cmentarzy nie sprawdzono. "
                                "Nie oznacza to braku cmentarza (wymagany ponowny import paczki powiatu).")
        # Zapytanie obejmuje tolerancję położenia, bo cmentarz tuż za promieniem może leżeć w paśmie niepewności progu.
        used = (release, *(item for item in available[1:] if index.cemetery_class_imported(item)))
        fetched = index.cemeteries(used, parcel_wkt, radius_m + 10.0, candidate_limit + 1)
        covered = index.coverage(used, parcel_wkt, radius_m).search_area_covered
        items = measure_cemeteries(parcel, fetched, radius_m)
        truncated = len(fetched) > candidate_limit
        kept = items[:candidate_limit]
        warnings: list[str] = [
            *mixed_dates_warnings(used),
            *class_not_imported_warnings([item for item in available if item not in used], "cmentarze"),
        ]
        if not covered:
            warnings.append(
                f"Promień {radius_m:g} m wykracza poza zasięg zaimportowanego powiatu — cmentarze poza zasięgiem nie zostały sprawdzone."
            )
        if truncated:
            warnings.append(f"W promieniu jest więcej niż {candidate_limit} cmentarzy — pokazano {candidate_limit} najbliższych.")
        reason = None if covered else REASON_CEMETERIES_PARTIAL_COVERAGE
        provenance = _provenance(started, release, complete=True)
        if not kept:
            warnings.append(
                f"Nie znaleziono cmentarzy BDOT10k w promieniu {radius_m:g} m. Brak obiektu w BDOT10k nie dowodzi braku cmentarza "
                "(np. cmentarz o nieskatalogowanym kompleksie)."
            )
            return CemeteriesOutcome(
                "no_match", reason or REASON_NO_FEATURES_IN_RADIUS, provenance, radius_m, summary=summarize_cemeteries([]),
                search_area_within_coverage=covered, release=release, warnings=tuple(warnings), releases=used,
            )
        return CemeteriesOutcome(
            "available", reason, provenance, radius_m, tuple(kept), summarize_cemeteries(items), truncated, covered, release, tuple(warnings), used
        )
    except BdotIndexError as exc:
        return CemeteriesOutcome(
            "unavailable", exc.reason_code or REASON_CEMETERIES_NO_RELEASE, _provenance(started, release, complete=False, error=exc.reason_code),
            radius_m, release=release, releases=used,
            warnings=(f"Zapytanie o cmentarze nie powiodło się ({exc.reason_code}) — odległości nie policzono.",),
        )


def _provenance(started: datetime, release: BdotReleaseRef | None, *, complete: bool, error: str | None = None) -> Provenance:
    return Provenance(
        source_id="bdot10k", fetched_at=started, data_release_id=release.data_release_id if release else None,
        operation=_CEMETERY_OPERATION, complete=complete, error_code=error,
    )


def _no_coverage(
    started: datetime, radius_m: float, reason: str, release: BdotReleaseRef | None, warning: str
) -> CemeteriesOutcome:
    return CemeteriesOutcome(
        "no_coverage", reason, _provenance(started, release, complete=False), radius_m, release=release, warnings=(warning,)
    )


# --- uzdrowiska (rejestr Ministra Zdrowia) ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SpaLookup:
    entries: tuple[SpaEntry, ...]
    register_version: str
    data_as_of: date
    source_url: str


class SpaRegisterPort(Protocol):
    def lookup(self, commune_teryt6: str) -> SpaLookup: ...


@dataclass(frozen=True)
class SpaOutcome:
    status: str
    reason_code: str | None
    commune_teryt6: str | None = None
    entries: tuple[SpaEntry, ...] = ()
    register_version: str | None = None
    data_as_of: date | None = None
    source_url: str | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)


def analyze_spa(register: SpaRegisterPort | None, commune_teryt6: str | None) -> SpaOutcome:
    """Czy gmina działki figuruje w rejestrze uzdrowisk; położenie względem stref A, B, C pozostaje nieustalone."""
    if register is None:
        return SpaOutcome(
            "unavailable", REASON_SPA_REGISTER_UNAVAILABLE, commune_teryt6,
            warnings=("Rejestr uzdrowisk nie jest dostępny — statusu uzdrowiskowego gminy nie sprawdzono.",),
        )
    if not commune_teryt6:
        return SpaOutcome(
            "unknown", REASON_SPA_COMMUNE_UNKNOWN,
            warnings=("Nie ustalono gminy obszaru (teren złożony albo narysowany) — statusu uzdrowiskowego nie sprawdzono.",),
        )
    try:
        found = register.lookup(commune_teryt6)
    except Exception:  # noqa: BLE001 - uszkodzona migawka rejestru to błąd źródła, nie „brak uzdrowiska”
        return SpaOutcome(
            "unavailable", REASON_SPA_REGISTER_UNAVAILABLE, commune_teryt6,
            warnings=("Nie udało się odczytać rejestru uzdrowisk — statusu uzdrowiskowego gminy nie sprawdzono.",),
        )
    common = {"commune_teryt6": commune_teryt6, "register_version": found.register_version, "data_as_of": found.data_as_of, "source_url": found.source_url}
    if not found.entries:
        return SpaOutcome("no_match", None, entries=(), **common)  # type: ignore[arg-type]
    return SpaOutcome(
        "available", REASON_SPA_ZONES_NOT_LOCATED, entries=found.entries,
        warnings=("Rejestr wskazuje gminę, a nie granice stref A, B i C — nie ustalono, czy działka leży w strefie uzdrowiskowej.",),
        **common,  # type: ignore[arg-type]
    )


__all__ = [
    "CemeteriesOutcome", "CemeteryIndex", "CpkFetch", "CpkOutcome", "CpkPort", "SpaLookup", "SpaOutcome", "SpaRegisterPort",
    "SpecialZonesServiceError", "analyze_cemeteries", "analyze_cpk", "analyze_spa",
]
