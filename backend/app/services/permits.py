"""Mapowanie kontekstu pozwoleń na kontrakt API i bezpieczny odczyt historyczny (BK-804).

Runtime: ``build_permits_result`` wywołuje bramkę ``build_permit_source`` (status ``production`` źródła ``gunb_rwdz``) i czyta
rekordy z zaimportowanych plików GUNB po numerze działki. Brak dokumentów, brak zaimportowanego pliku województwa i awaria
magazynu są rozłączne i żaden nie oznacza „brak pozwoleń”.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.data_sources import CatalogError, DataSourceCatalog
from app.modules.analysis.application.permits import PartitionCoverage, PermitOutcome, analyze_permits
from app.modules.analysis.domain.permits import (
    DOCUMENT_KIND_LABELS,
    OFFICIAL_SEARCH_URL,
    PARTITION_LABELS,
    PERMITS_SOURCE_ID,
    REASON_CONTRACT_NOT_CONFIRMED,
    REASON_NOT_APPLICABLE,
    REASON_NOT_RECORDED,
    STATUS_LABELS,
    PermitMatch,
)
from app.modules.analysis.infrastructure.permits import build_permit_source
from app.schemas.permits import PermitCoverageItem, PermitItem, PermitsResult
from app.schemas.source import SourceMetadata

SOURCE_NAME = "Rejestr Wniosków, Decyzji i Zgłoszeń (GUNB) — pliki zbiorcze CSV"
SOURCE_URL = "https://wyszukiwarka.gunb.gov.pl/pobranie.html"
MAX_ITEMS = 50
_AVAILABLE_CONFIDENCE = 0.8  # pewne powiązanie po numerze działki; plik nie rozróżnia uchylenia ani odmowy


def _voivodeship_label(code: str) -> str:
    return f"decyzje województwa (TERYT {code})"


def missing_permits(status: str = "unknown", reason: str = REASON_NOT_RECORDED, *, confirmed: bool = False) -> PermitsResult:
    """Sekcja bez wyniku: zapis sprzed BK-804 (``unknown``), brak kontraktu albo błąd (``unavailable``) — nigdy „brak pozwoleń”."""
    source = None
    if status != "unknown":
        source = SourceMetadata(
            source_id=PERMITS_SOURCE_ID, source_name=SOURCE_NAME, source_url=SOURCE_URL, confidence=0.0, manual_review_required=True,
            data_as_of_reason="Brak odczytu zaimportowanych plików — żadne dane nie zostały użyte.",
        )
    return PermitsResult(
        status=status,  # type: ignore[arg-type]
        reason_code=reason,
        contract_status="confirmed" if confirmed else "research",
        source=source,
        warnings=["Pozwoleń nie ustalono. Niedostępność źródła nie oznacza braku pozwoleń."],
    )


def permits_from_snapshot(raw: dict[str, Any] | None) -> PermitsResult:
    if raw is None:
        return missing_permits()
    try:
        return PermitsResult.model_validate(raw)
    except ValidationError:
        return missing_permits("unavailable", "SNAPSHOT_SCHEMA_INVALID")


def _coverage_items(coverage: tuple[PartitionCoverage, ...]) -> list[PermitCoverageItem]:
    return [
        PermitCoverageItem(
            partition_key=item.partition_key,
            label=PARTITION_LABELS.get(item.partition_key) or _voivodeship_label(item.partition_key.removeprefix("woj-")),
            source_file=item.source_file,
            source_last_modified=item.source_last_modified,
            imported_at=item.imported_at,
            rows_stored=item.rows_stored,
            latest_document_date=item.data_as_of,
        )
        for item in coverage
    ]


def _source(outcome: PermitOutcome, now: datetime) -> SourceMetadata:
    stamps = [item.source_last_modified for item in outcome.coverage if item.source_last_modified is not None]
    as_of = min(stamps).date() if stamps else None
    usable = outcome.status in {"available", "no_match"}
    return SourceMetadata(
        source_id=PERMITS_SOURCE_ID,
        source_name=SOURCE_NAME,
        source_url=SOURCE_URL,
        fetched_at=max((item.imported_at for item in outcome.coverage), default=None) if usable else None,
        data_as_of=as_of,
        data_as_of_basis="Last-Modified najstarszego z użytych plików GUNB" if as_of else None,
        data_as_of_reason="Brak użytych plików — data stanu nieznana.",
        confidence=_AVAILABLE_CONFIDENCE if usable else 0.0,
        manual_review_required=True,
    )


def build_permits_result(
    *,
    parcel_identifier: str | None,
    polygon: bool = False,
    catalog: DataSourceCatalog | None = None,
    session_factory: Callable[[], Session] | None = None,
    now: datetime | None = None,
) -> PermitsResult:
    """Kontekst pozwoleń z zaimportowanych plików GUNB; wielokąt i brak identyfikatora to ``no_coverage`` (nie „brak pozwoleń”)."""
    if polygon or not parcel_identifier:
        return missing_permits("no_coverage", REASON_NOT_APPLICABLE, confirmed=True)
    if session_factory is None:
        from app.db.session import SessionLocal

        session_factory = SessionLocal
    try:
        _, source = build_permit_source(catalog, session_factory)
    except CatalogError:
        return missing_permits("unavailable", REASON_CONTRACT_NOT_CONFIRMED)
    outcome = analyze_permits(source, parcel_identifier=parcel_identifier)
    if outcome.status in {"unavailable", "unknown"}:
        return missing_permits(outcome.status, outcome.reason_code or REASON_NOT_RECORDED, confirmed=True)
    stamp = now or datetime.now(timezone.utc)
    warnings: list[str] = []
    if outcome.status == "available":
        warnings.append("Dokumenty z plików GUNB nie są oceną prawa do zabudowy; plik nie rozróżnia pozwolenia, odmowy i uchylenia.")
    if outcome.status in {"no_match", "no_coverage"}:
        warnings.append("Brak dokumentów w plikach GUNB nie oznacza braku pozwoleń (zob. ograniczenia).")
    if any(key.startswith("zgl-") for key in outcome.missing_partitions) and outcome.status != "no_coverage":
        warnings.append("Nie zaimportowano wszystkich plików zgłoszeń — wynik jest niepełny.")
    items = items_from_matches(list(outcome.matches))
    return PermitsResult(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code,
        contract_status="confirmed",
        items=items[:MAX_ITEMS],
        documents_total=len(items),
        coverage=_coverage_items(outcome.coverage),
        missing_partitions=list(outcome.missing_partitions),
        source=_source(outcome, stamp),
        warnings=warnings,
    )


def items_from_matches(matches: list[PermitMatch]) -> list[PermitItem]:
    """Rekordy API z dopasowań: odrębne rodzaje i statusy, metoda i pewność dopasowania."""
    return [
        PermitItem(
            permit_id=match.record.permit_id,
            authority=match.record.authority,
            document_kind=match.record.document_kind,  # type: ignore[arg-type]
            document_kind_label=DOCUMENT_KIND_LABELS[match.record.document_kind],
            status=match.record.status,
            status_label=STATUS_LABELS[match.record.status],
            document_date=match.record.document_date,
            parcel_identifier=match.record.parcel_identifier,
            location=match.record.location,
            official_url=match.record.official_url,
            match_method=match.method,  # type: ignore[arg-type]
            confidence=match.confidence,  # type: ignore[arg-type]
            match_note=match.note,
            filed_date=match.record.filed_date,
            decision_number=match.record.decision_number,
            category=match.record.category,
            project_type=match.record.project_type,
            scope=match.record.scope,
            volume_m3=match.record.volume_m3,
        )
        for match in matches
    ]


__all__ = ["OFFICIAL_SEARCH_URL", "build_permits_result", "items_from_matches", "missing_permits", "permits_from_snapshot"]
