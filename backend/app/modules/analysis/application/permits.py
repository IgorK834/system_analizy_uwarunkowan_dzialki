"""Przypadek użycia: kontekst pozwoleń na budowę z plików GUNB (BK-804).

Port ``PermitSourcePort`` ukrywa bazę z zaimportowanymi plikami. Wynik ma rozłączne statusy: ``available`` (są dokumenty
działki), ``no_match`` (pliki zaimportowane i bez dokumentów działki — to NIE jest „brak pozwoleń”), ``no_coverage`` (plik
województwa nie został zaimportowany) i ``unavailable`` (awaria magazynu). Zgodność jest pewna tylko po numerze działki.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

from app.modules.analysis.domain.permits import (
    REASON_NO_DOCUMENTS,
    REASON_NOT_APPLICABLE,
    REASON_PARTITION_NOT_IMPORTED,
    REASON_STORE_UNAVAILABLE,
    REASON_UNEXPECTED_ERROR,
    PermitMatch,
    PermitRecord,
    match_permits,
)


@dataclass(frozen=True)
class PartitionCoverage:
    """Opis zaimportowanego pliku użytego w odpowiedzi (provenance pokrycia)."""

    partition_key: str
    document_kind: str
    source_file: str
    source_last_modified: datetime | None
    imported_at: datetime
    rows_stored: int
    data_as_of: date | None


@dataclass(frozen=True)
class PermitFetch:
    records: tuple[PermitRecord, ...]
    coverage: tuple[PartitionCoverage, ...]
    missing_partitions: tuple[str, ...]


class PermitStoreError(Exception):
    """Magazyn pozwoleń jest niedostępny (nie ma żadnych danych — to nie jest „brak pozwoleń”)."""


class PermitSourcePort(Protocol):
    def fetch(self, parcel_identifier: str) -> PermitFetch:
        """Rekordy działki z zaimportowanych plików oraz opis pokrycia; brakujące partycje nazwane w ``missing_partitions``."""
        ...


@dataclass(frozen=True)
class PermitOutcome:
    status: str
    reason_code: str | None
    matches: tuple[PermitMatch, ...] = ()
    coverage: tuple[PartitionCoverage, ...] = ()
    missing_partitions: tuple[str, ...] = field(default_factory=tuple)


def analyze_permits(port: PermitSourcePort | None, *, parcel_identifier: str | None, polygon: bool = False) -> PermitOutcome:
    if polygon or not parcel_identifier:
        return PermitOutcome("no_coverage", REASON_NOT_APPLICABLE)
    if port is None:
        return PermitOutcome("unavailable", "PERMITS_CONTRACT_NOT_CONFIRMED")
    try:
        fetched = port.fetch(parcel_identifier)
    except PermitStoreError:
        return PermitOutcome("unavailable", REASON_STORE_UNAVAILABLE)
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd to „nie ustalono”, nie brak pozwoleń
        return PermitOutcome("unknown", REASON_UNEXPECTED_ERROR)
    decision_missing = any(key.startswith("woj-") for key in fetched.missing_partitions)
    if decision_missing:
        return PermitOutcome("no_coverage", REASON_PARTITION_NOT_IMPORTED, coverage=fetched.coverage, missing_partitions=fetched.missing_partitions)
    matches = match_permits(list(fetched.records), parcel_identifier=parcel_identifier)
    if not matches:
        return PermitOutcome("no_match", REASON_NO_DOCUMENTS, coverage=fetched.coverage, missing_partitions=fetched.missing_partitions)
    return PermitOutcome("available", None, tuple(matches), fetched.coverage, fetched.missing_partitions)
