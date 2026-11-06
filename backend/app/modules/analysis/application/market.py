"""Przypadek użycia: kontekst rynku nieruchomości z RCN (BK-802).

Port ``MarketSourcePort`` ukrywa usługę WFS rejestru. Wynik ma rozłączne statusy
(``available|no_match|no_coverage|unavailable|unknown``): brak pokrycia powiatu, brak transakcji w zakresie, awaria usługi i
niepewny kontrakt jednostek nie są ze sobą mieszane, a żaden z nich nie zamienia się w „cenę 0” ani „pusty rynek”.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

from app.modules.analysis.domain.market import (
    REASON_CONTRACT_REQUIRED,
    REASON_NO_COVERAGE,
    REASON_NO_TRANSACTIONS,
    REASON_NOT_APPLICABLE,
    REASON_UNEXPECTED_ERROR,
    REASON_UNIT_MISMATCH,
    MarketAnalysis,
    MarketQuery,
    RcnRecord,
    analyze_records,
)


class MarketServiceError(Exception):
    """Błąd usługi RCN z kodem przyczyny (limit czasu, HTTP, zmiana kontraktu, przekroczenie limitu wyniku)."""

    def __init__(self, reason_code: str, message: str = "") -> None:
        super().__init__(message or reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class MarketFetch:
    """Wiersze rejestru z jednego zapytania oraz ślad pobrania (provenance), także gdy wierszy nie ma."""

    records: tuple[RcnRecord, ...]
    fetched_at: datetime
    source_url: str
    artifact_sha256: str | None
    request_count: int


class MarketSourcePort(Protocol):
    source_url: str

    def area_unit_for(self, kind: str) -> str | None:
        """Jednostka powierzchni mianownika dla rodzaju nieruchomości potwierdzona w katalogu; ``None`` — niepotwierdzona."""
        ...

    def covers(self, powiat_code: str) -> bool | None:
        """``True``/``False`` — usługa ma/nie ma żadnych transakcji powiatu (kod TERYT, 4 cyfry); ``None`` — nie ustalono."""
        ...

    def fetch(self, query: MarketQuery, parcel_wkt: str) -> MarketFetch: ...


@dataclass(frozen=True)
class MarketOutcome:
    status: str
    reason_code: str | None
    analyses: tuple[MarketAnalysis, ...] = ()
    fetched_at: datetime | None = None
    source_url: str | None = None
    artifact_sha256: str | None = None
    request_count: int = 0
    same_parcel_transactions: int = 0
    source_area_units: dict[str, str] = field(default_factory=dict)  # jednostka powierzchni w odpowiedzi usługi per rodzaj
    warnings: tuple[str, ...] = field(default_factory=tuple)


def analyze_market(
    port: MarketSourcePort | None,
    *,
    parcel_wkt: str | None,
    parcel_identifier: str | None,
    powiat_code: str | None,
    kinds: Sequence[str],
    radius_m: float,
    window_months: int,
    reference_date: date,
) -> MarketOutcome:
    """Statystyki rynku dla wskazanych rodzajów; ``port=None`` oznacza brak potwierdzonego kontraktu źródła."""
    if port is None:
        return MarketOutcome("unavailable", REASON_CONTRACT_REQUIRED)
    if parcel_wkt is None or not powiat_code:
        return MarketOutcome("no_coverage", REASON_NOT_APPLICABLE)
    covered = port.covers(powiat_code)
    if covered is False:
        return MarketOutcome("no_coverage", REASON_NO_COVERAGE, source_url=port.source_url)
    analyses: list[MarketAnalysis] = []
    fetched: list[MarketFetch] = []
    same_parcel = 0
    units: dict[str, str] = {}
    try:
        for kind in kinds:
            unit = port.area_unit_for(kind)
            if unit is None:
                # Jednostki mianownika nie zgadujemy: bez potwierdzenia w katalogu nie liczymy cen jednostkowych.
                return MarketOutcome("unavailable", REASON_CONTRACT_REQUIRED, source_url=port.source_url)
            units[kind] = unit
            query = MarketQuery(kind, radius_m, window_months, reference_date)
            result = port.fetch(query, parcel_wkt)
            fetched.append(result)
            own = [r for r in result.records if parcel_identifier and r.parcel_identifier == parcel_identifier]
            same_parcel += len({r.transaction_id for r in own})
            rest = [r for r in result.records if r not in own]
            analyses.append(analyze_records(rest, query, area_unit=unit))
            units[kind] = analyses[-1].source_unit
    except MarketServiceError as exc:
        return MarketOutcome("unavailable", exc.reason_code, source_url=port.source_url)
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd to „nie ustalono”, nie pusty rynek
        return MarketOutcome("unknown", REASON_UNEXPECTED_ERROR, source_url=port.source_url)
    last = fetched[-1]
    common = {
        "analyses": tuple(analyses),
        "fetched_at": last.fetched_at,
        "source_url": last.source_url,
        "artifact_sha256": last.artifact_sha256,
        "request_count": sum(item.request_count for item in fetched),
        "same_parcel_transactions": same_parcel,
        "source_area_units": units,
    }
    if any(item.unit_contract_broken for item in analyses):
        return MarketOutcome("unknown", REASON_UNIT_MISMATCH, **common)  # type: ignore[arg-type]
    if covered is None and not any(g.transaction_count for a in analyses for g in a.groups):
        # Pokrycia nie udało się sprawdzić, a transakcji brak: nie wolno orzec „brak transakcji” (mógł to być brak pokrycia).
        return MarketOutcome("unknown", REASON_NO_COVERAGE, **common)  # type: ignore[arg-type]
    if not any(g.transaction_count for a in analyses for g in a.groups):
        return MarketOutcome("no_match", REASON_NO_TRANSACTIONS, **common)  # type: ignore[arg-type]
    return MarketOutcome("available", None, **common)  # type: ignore[arg-type]

