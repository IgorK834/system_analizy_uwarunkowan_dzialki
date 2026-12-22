"""Przypadki użycia: zagrożenia i uciążliwości (#319, AU-213, ADR-072).

Jedyną podsekcją z własnym zapytaniem sieciowym jest ``asbestos`` (Baza Azbestowa, WFS GeoAzbest): hałas i jakość powietrza są
odnotowywane z klas ``additional_constraints``, a pozostałe podsekcje to jawne ``contract_required``. Błąd źródła nigdy nie jest
„brakiem azbestu”, a brak wpisów w gminie nie jest brakiem azbestu (gmina mogła nie zinwentaryzować wyrobów).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from shapely import from_wkt

from app.modules.analysis.domain.nuisances import (
    ASBESTOS_LAYER_KINDS,
    REASON_ASBESTOS_COMMUNE_NO_RECORDS,
    REASON_ASBESTOS_COMMUNE_UNKNOWN,
    REASON_ASBESTOS_CONTRACT_MISMATCH,
    REASON_ASBESTOS_COVERAGE_UNCHECKED,
    REASON_ASBESTOS_PARTIAL,
    REASON_ASBESTOS_UNAVAILABLE,
    REASON_NO_RECORDS_IN_RADIUS,
    REASON_SOURCE_NOT_RUNNABLE,
    REASON_UNEXPECTED_ERROR,
    AsbestosCandidate,
    AsbestosFeature,
    AsbestosSummary,
    measure_asbestos,
    summarize_asbestos,
)


class NuisancesServiceError(Exception):
    """Błąd całego zapytania (np. pusta geometria) z kodem przyczyny."""

    def __init__(self, reason_code: str, message: str = "") -> None:
        super().__init__(message or reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class AsbestosFetch:
    """Surowy wynik adaptera: każda warstwa ma obiekty albo kod błędu (nigdy oba); ``commune_records`` to liczba działek gminy w bazie."""

    features: dict[str, tuple[AsbestosFeature, ...]]
    errors: dict[str, str]
    commune_records: int | None
    commune_error: str | None
    fetched_at: datetime
    source_url: str
    artifact_sha256: str | None
    request_count: int


class AsbestosPort(Protocol):
    source_url: str

    def fetch(self, parcel_wkt: str, radius_m: float, commune_teryt6: str | None) -> AsbestosFetch: ...


@dataclass(frozen=True)
class AsbestosOutcome:
    status: str
    reason_code: str | None
    radius_m: float | None = None
    commune_teryt6: str | None = None
    commune_records: int | None = None
    items: tuple[AsbestosCandidate, ...] = ()
    summary: AsbestosSummary | None = None
    truncated: bool = False
    layers_failed: tuple[tuple[str, str], ...] = ()
    fetched_at: datetime | None = None
    source_url: str | None = None
    artifact_sha256: str | None = None
    request_count: int = 0
    warnings: tuple[str, ...] = field(default_factory=tuple)


def analyze_asbestos(
    port: AsbestosPort | None,
    parcel_wkt: str | None,
    commune_teryt6: str | None,
    parcel_identifier: str | None,
    *,
    radius_m: float,
    candidate_limit: int,
) -> AsbestosOutcome:
    """Wpisy Bazy Azbestowej w promieniu od działki; błąd źródła i brak wpisów gminy nigdy nie są „brakiem azbestu”."""
    if port is None:
        return AsbestosOutcome("unavailable", REASON_SOURCE_NOT_RUNNABLE, radius_m=radius_m, commune_teryt6=commune_teryt6)
    base = {"radius_m": radius_m, "commune_teryt6": commune_teryt6, "source_url": port.source_url}
    if not parcel_wkt:
        return AsbestosOutcome("unknown", REASON_UNEXPECTED_ERROR, **base)  # type: ignore[arg-type]
    try:
        parcel = from_wkt(parcel_wkt)
        if parcel.is_empty or parcel.area <= 0:
            raise NuisancesServiceError(REASON_ASBESTOS_CONTRACT_MISMATCH, "Pusta geometria działki.")
        fetched = port.fetch(parcel_wkt, radius_m, commune_teryt6)
    except NuisancesServiceError as exc:
        return AsbestosOutcome("unavailable", exc.reason_code, **base)  # type: ignore[arg-type]
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd to „nie ustalono”, nie brak azbestu
        return AsbestosOutcome("unknown", REASON_UNEXPECTED_ERROR, **base)  # type: ignore[arg-type]

    all_features = [f for layer in ASBESTOS_LAYER_KINDS if layer in fetched.features for f in fetched.features[layer]]
    items = measure_asbestos(parcel, all_features, radius_m, parcel_identifier)
    failed = tuple(sorted(fetched.errors.items()))
    common = {
        "radius_m": radius_m, "commune_teryt6": commune_teryt6, "commune_records": fetched.commune_records, "layers_failed": failed,
        "fetched_at": fetched.fetched_at, "source_url": fetched.source_url, "artifact_sha256": fetched.artifact_sha256,
        "request_count": fetched.request_count,
    }
    warnings: list[str] = []
    if failed:
        warnings.append(
            "Nie wszystkie warstwy Bazy Azbestowej udało się sprawdzić (" + ", ".join(layer for layer, _ in failed) + ") — brak danych "
            "nie oznacza braku azbestu."
        )
    if not items:
        if failed:
            return AsbestosOutcome("unavailable", failed[0][1] or REASON_ASBESTOS_UNAVAILABLE, warnings=tuple(warnings), **common)  # type: ignore[arg-type]
        if commune_teryt6 is None:
            warnings.append(
                "Nie ustalono gminy obszaru (teren złożony albo narysowany) — nie wiadomo, czy gmina prowadzi inwentaryzację azbestu; "
                "brak wpisów w promieniu nie oznacza braku azbestu."
            )
            return AsbestosOutcome("unknown", REASON_ASBESTOS_COMMUNE_UNKNOWN, warnings=tuple(warnings), **common)  # type: ignore[arg-type]
        if fetched.commune_records is None:
            warnings.append(
                "Nie udało się sprawdzić, czy gmina wprowadziła dane do Bazy Azbestowej — brak wpisów w promieniu nie oznacza braku azbestu."
            )
            return AsbestosOutcome("unknown", REASON_ASBESTOS_COVERAGE_UNCHECKED, warnings=tuple(warnings), **common)  # type: ignore[arg-type]
        if fetched.commune_records == 0:
            warnings.append(
                "Gmina nie ma w Bazie Azbestowej żadnej działki z wyrobami zawierającymi azbest: gmina mogła nie wprowadzić danych z "
                "inwentaryzacji. To nie oznacza braku azbestu."
            )
            return AsbestosOutcome("no_coverage", REASON_ASBESTOS_COMMUNE_NO_RECORDS, warnings=tuple(warnings), **common)  # type: ignore[arg-type]
        warnings.append(
            f"W promieniu {radius_m:g} m od działki nie ma wpisów w Bazie Azbestowej. Baza jest zasilana przez gminy, więc brak wpisu "
            "nie dowodzi braku azbestu."
        )
        return AsbestosOutcome(
            "no_match", REASON_NO_RECORDS_IN_RADIUS, summary=summarize_asbestos([]), warnings=tuple(warnings), **common  # type: ignore[arg-type]
        )
    truncated = len(items) > candidate_limit
    kept = items[:candidate_limit]
    if truncated:
        warnings.append(f"Pokazano {candidate_limit} z {len(items)} najbliższych wpisów Bazy Azbestowej.")
    return AsbestosOutcome(
        "available", REASON_ASBESTOS_PARTIAL if failed else None, items=tuple(kept), summary=summarize_asbestos(items),
        truncated=truncated, warnings=tuple(warnings), **common,  # type: ignore[arg-type]
    )


__all__ = ["AsbestosFetch", "AsbestosOutcome", "AsbestosPort", "NuisancesServiceError", "analyze_asbestos"]
