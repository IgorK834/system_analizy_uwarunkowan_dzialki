"""Przypadek użycia: nieosobowe dane ewidencyjne (EGiB) działek terenu (AU-212).

Port ``EgibServicePort`` ukrywa powiatową usługę WFS. Wynik jest rozłączny dla każdej działki
(``available|no_match|no_coverage|unavailable|unknown``), a status sekcji to najgorszy ze statusów działek — brak
danych, niedostępność usługi ani pusty atrybut nigdy nie są przedstawiane jako „brak ograniczenia” czy zerowa wartość.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Protocol

from app.modules.analysis.domain.egib import (
    REASON_ATTRIBUTES_EMPTY,
    REASON_CONTRACT_REQUIRED,
    REASON_PARCEL_NOT_IN_SERVICE,
    REASON_UNEXPECTED_ERROR,
    EgibRecord,
)

EgibStatus = str

# Od najgorszego: statusy sekcji nie ukrywają braków w poszczególnych działkach.
_SEVERITY: Final[tuple[str, ...]] = ("unavailable", "unknown", "no_coverage", "no_match", "available")


class EgibServiceError(Exception):
    """Błąd usługi powiatowej z kodem przyczyny (limit czasu, błąd HTTP, zmiana kontraktu)."""

    def __init__(self, reason_code: str, message: str = "") -> None:
        super().__init__(message or reason_code)
        self.reason_code = reason_code


class EgibServicePort(Protocol):
    """Źródło rekordów EGiB per powiat; implementacja zna adresy z katalogu źródeł."""

    def covers(self, powiat_code: str) -> bool: ...

    def area_unit(self, powiat_code: str) -> str | None: ...

    def source_url(self, powiat_code: str) -> str | None: ...

    def fetch(self, powiat_code: str, parcel_identifier: str) -> EgibRecord | None:
        """Rekord działki albo ``None`` (usługa odpowiedziała i nie zna działki); błąd to ``EgibServiceError``."""
        ...


@dataclass(frozen=True)
class ParcelRef:
    identifier: str
    geometric_area_sqm: float


@dataclass(frozen=True)
class EgibParcelOutcome:
    parcel_identifier: str
    geometric_area_sqm: float
    status: EgibStatus
    reason_code: str | None = None
    record: EgibRecord | None = None
    area_unit: str | None = None
    source_url: str | None = None


@dataclass(frozen=True)
class EgibOutcome:
    status: EgibStatus
    reason_code: str | None
    parcels: tuple[EgibParcelOutcome, ...]
    fetched_at: datetime | None = None


def powiat_code(parcel_identifier: str) -> str:
    """Kod powiatu (4 cyfry TERYT) z identyfikatora ULDK ``WWPPGG_R.OOOO.numer``."""
    return parcel_identifier[:4]


def analyze_egib(
    port: EgibServicePort | None,
    parcels: Sequence[ParcelRef],
    *,
    now: datetime,
) -> EgibOutcome:
    """Odczytuje rekordy EGiB działek; ``port=None`` oznacza brak potwierdzonego kontraktu (``no_coverage``)."""
    outcomes = tuple(_one(port, parcel) for parcel in parcels)
    if not outcomes:
        return EgibOutcome("no_coverage", REASON_CONTRACT_REQUIRED, ())
    worst = min(outcomes, key=lambda item: _SEVERITY.index(item.status))
    queried = any(item.record is not None or item.status in {"unavailable", "no_match"} for item in outcomes)
    return EgibOutcome(worst.status, worst.reason_code, outcomes, now if queried else None)


def _one(port: EgibServicePort | None, parcel: ParcelRef) -> EgibParcelOutcome:
    powiat = powiat_code(parcel.identifier)
    if port is None or not port.covers(powiat):
        return EgibParcelOutcome(parcel.identifier, parcel.geometric_area_sqm, "no_coverage", REASON_CONTRACT_REQUIRED)
    unit, url = port.area_unit(powiat), port.source_url(powiat)
    try:
        record = port.fetch(powiat, parcel.identifier)
    except EgibServiceError as exc:
        return EgibParcelOutcome(
            parcel.identifier, parcel.geometric_area_sqm, "unavailable", exc.reason_code, None, unit, url
        )
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd adaptera to „nie ustalono”, nie brak danych
        return EgibParcelOutcome(
            parcel.identifier, parcel.geometric_area_sqm, "unknown", REASON_UNEXPECTED_ERROR, None, unit, url
        )
    if record is None:
        return EgibParcelOutcome(
            parcel.identifier, parcel.geometric_area_sqm, "no_match", REASON_PARCEL_NOT_IN_SERVICE, None, unit, url
        )
    if not record.has_information:
        # Usługa zna działkę, ale nie publikuje atrybutów (zmierzone w Warszawie i Legnicy): to nie „brak użytku”.
        return EgibParcelOutcome(
            parcel.identifier, parcel.geometric_area_sqm, "unknown", REASON_ATTRIBUTES_EMPTY, record, unit, url
        )
    return EgibParcelOutcome(parcel.identifier, parcel.geometric_area_sqm, "available", None, record, unit, url)
