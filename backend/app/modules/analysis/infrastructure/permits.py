"""Adapter odczytu pozwoleń na budowę (BK-804): zaimportowane pliki zbiorcze GUNB w PostgreSQL.

Źródło ``gunb_rwdz`` ma status ``production`` w katalogu (kanał: pliki CSV, nie API — ``docs/data_sources/building_permits.md``);
``build_permit_source`` nadal odmawia uruchomienia przy innym statusie. Odczyt idzie po indeksie numeru działki; plik
województwa wynika z dwóch pierwszych cyfr jednostki ewidencyjnej. Adapter niczego nie pobiera z sieci — import jest osobnym
zadaniem (``python -m app.modules.imports permits``, harmonogram ``gunb_rwdz``).
"""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.data_sources import DataSourceCatalog, DataSourceEntry, ensure_source_runnable
from app.modules.analysis.application.permits import PartitionCoverage, PermitFetch, PermitSourcePort, PermitStoreError
from app.modules.analysis.domain.permits import (
    NOTIFICATION_PARTITIONS,
    PERMITS_SOURCE_ID,
    PermitRecord,
    decision_partition_for_parcel,
)

MAX_RECORDS = 200


class SqlPermitSource:
    """Implementacja ``PermitSourcePort`` nad tabelami ``building_permits`` i ``permit_partitions`` (migracja 045)."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def fetch(self, parcel_identifier: str) -> PermitFetch:
        decision_key = decision_partition_for_parcel(parcel_identifier)
        if decision_key is None:
            raise PermitStoreError("Niepoprawny identyfikator działki.")
        wanted = (decision_key, *NOTIFICATION_PARTITIONS)
        try:
            with self._session_factory() as session:
                partitions = session.execute(
                    text(
                        "SELECT partition_key, document_kind, source_file, source_last_modified, imported_at, rows_stored, data_as_of "
                        "FROM permit_partitions WHERE partition_key = ANY(:keys) ORDER BY partition_key"
                    ),
                    {"keys": list(wanted)},
                ).all()
                rows = session.execute(
                    text(
                        "SELECT permit_id, authority, document_kind, status, filed_date, decision_date, decision_number, "
                        "parcel_identifier, category, project_type, scope, volume_m3 FROM building_permits "
                        "WHERE parcel_identifier = :pid ORDER BY coalesce(decision_date, filed_date) DESC NULLS LAST, permit_id "
                        "LIMIT :limit"
                    ),
                    {"pid": parcel_identifier, "limit": MAX_RECORDS},
                ).all()
        except SQLAlchemyError as exc:
            raise PermitStoreError(type(exc).__name__) from exc
        present = {row[0] for row in partitions}
        coverage = tuple(PartitionCoverage(row[0], row[1], row[2], row[3], row[4], int(row[5]), row[6]) for row in partitions)
        records = tuple(
            PermitRecord(
                permit_id=row[0], authority=row[1] or "", document_kind=row[2], status=row[3],
                document_date=row[5] or row[4], parcel_identifier=row[7], location=None, official_url=None,
                filed_date=row[4], decision_number=row[6], category=row[8], project_type=row[9], scope=row[10],
                volume_m3=float(row[11]) if row[11] is not None else None,
            )
            for row in rows
        )
        return PermitFetch(records, coverage, tuple(key for key in wanted if key not in present))


def build_permit_source(
    catalog: DataSourceCatalog | None, session_factory: Callable[[], Session]
) -> tuple[DataSourceEntry, PermitSourcePort]:
    """Zwraca źródło pozwoleń albo podnosi ``SourceNotRunnableError`` (status inny niż ``production`` w katalogu)."""
    entry = ensure_source_runnable(PERMITS_SOURCE_ID, catalog)
    return entry, SqlPermitSource(session_factory)
