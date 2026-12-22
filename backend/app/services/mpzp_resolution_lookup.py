"""Szukanie uchwały po numerze dla aktów MPZP bez adresu tekstu (Task 28.10, ADR-070).

Po scaleniu kanałów (RU + KIMPZP) niektóre obowiązujące akty mają numer uchwały, ale żaden kanał nie podał linku do
tekstu (Legnica, Pisz, Czarny Bór w smoke 2026-11-25). Dla takiego aktu szukamy dokumentu w wykazie RU (``ru_by_number``);
dziennik urzędowy (``gazette_by_number``) jest zarejestrowany jako niedostępny do czasu zgody wydawcy (Task 28.6).

Wynik jest zapisany w rekordzie aktu (``MpzpActRecord.document_lookup``), więc ten sam tor (``select_document_candidate``,
status, ``document_selection``, raport, paczka audytowa) widzi jeden i ten sam dowód. Znaleziony adres wchodzi do toru
dokumentu jak adres z KIMPZP i przechodzi te same bramki pobierania (typ, rozmiar, skrót, SSRF).

Żaden wyjątek nie wychodzi z tego modułu: błąd szukania to wynik ``unknown`` z kodem, a akt zostaje bez zmian.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from datetime import datetime, timezone
from typing import Final

from app.modules.planning.application.resolution_lookup import ResolutionLookupService
from app.modules.planning.composition import ru_resolution_lookup_service
from app.modules.planning.domain.mpzp_act_chain import usable_text_url
from app.modules.planning.domain.mpzp_acts import MpzpActRecord
from app.modules.planning.domain.resolution_lookup import (
    LOOKUP_INTERNAL_ERROR,
    LOOKUP_MATCHED,
    CHANNEL_RU_BY_NUMBER,
    LookupQuery,
    ResolutionLookupResult,
    gazette_attempt,
)
from app.schemas.source import SourceMetadata, WarningMessage
from app.services.mpzp_acts import MpzpActsResolution

logger = logging.getLogger(__name__)

# Najwięcej aktów jednej analizy, dla których szukamy uchwały (każde szukanie może pobierać pliki GML z RU).
MAX_LOOKUPS_PER_ANALYSIS: Final[int] = 2
LOOKUP_SOURCE_ID: Final[str] = "mpzp_ru"
_DOCUMENT_KIND_BY_ROLE: Final[dict[str, str]] = {"adopting": "adopting", "amending": "other", "unspecified": "other"}


def needs_lookup(record: MpzpActRecord) -> bool:
    """Obowiązujący (albo o nieustalonym statusie) akt z numerem uchwały, ale bez adresu tekstu planu."""
    return (
        record.in_force_candidate
        and record.precedence != "superseded"
        and bool(record.resolution_number)
        and usable_text_url(record) is None
        and record.document_kind != "commencement"
    )


def _query(record: MpzpActRecord, teryt: str | None, parcel_identifier: str | None) -> LookupQuery:
    name = (record.kimpzp.name if record.kimpzp is not None else None) or record.title
    return LookupQuery(
        resolution_number=record.resolution_number or "",
        teryt=teryt,
        act_name=name,
        resolution_date=record.resolution_date,
        parcel_identifier=parcel_identifier,
    )


def _with_gazette(result: ResolutionLookupResult, record: MpzpActRecord) -> ResolutionLookupResult:
    """Dopisuje próby kanałów; dziennik jest odnotowany tylko wtedy, gdy RU nie dało dokumentu."""
    attempts: list[tuple[str, str, str]] = [(result.channel, result.status, result.reason_code)]
    if result.found and result.document_url:
        return replace(result, attempts=tuple(attempts))
    journal = (result.matches[0].journal if result.matches else None) or record.journal
    gazette = gazette_attempt(result.query_number, result.teryt, journal)
    attempts.append((gazette.channel, gazette.status, gazette.reason_code))
    return replace(
        result,
        attempts=tuple(attempts),
        reason_codes=tuple(dict.fromkeys([*result.reason_codes, gazette.reason_code])),
    )


def apply_lookup(record: MpzpActRecord, result: ResolutionLookupResult) -> MpzpActRecord:
    """Rekord z wynikiem szukania; adres trafia do aktu tylko dla jednoznacznego dopasowania z użytecznym łączem."""
    codes = tuple(dict.fromkeys([*record.reason_codes, *result.reason_codes]))
    selected = result.selected
    if result.found and result.document_url and selected is not None:
        return replace(
            record,
            document_url=result.document_url,
            ru_document_url=result.document_url,
            document_kind=_DOCUMENT_KIND_BY_ROLE.get(selected.document_role, "other"),  # type: ignore[arg-type]
            document_channel="mpzp_ru",
            reason_codes=codes,
            document_lookup=result,
        )
    return replace(record, reason_codes=codes, document_lookup=result)


def lookup_source(result: ResolutionLookupResult) -> SourceMetadata:
    """Provenance szukania: kanał, adres wykazu, czas, skrót pliku GML dopasowanego aktu (gdy jest) i pewność."""
    selected = result.selected
    confident = result.found and (result.confidence or 0.0) >= 0.85 and result.document_url is not None
    return SourceMetadata(
        source_id=LOOKUP_SOURCE_ID,
        source_name=f"Rejestr Urbanistyczny — szukanie uchwały po numerze ({CHANNEL_RU_BY_NUMBER})",
        source_url=selected.gml_url if selected else result.listing_url,
        fetched_at=(selected.fetched_at if selected else None) or result.listing_fetched_at or datetime.now(timezone.utc),
        response_status=200 if result.status in {"found", "ambiguous", "no_match", "no_coverage"} and result.listing_url else None,
        artifact_sha256=selected.gml_sha256 if selected and selected.gml_sha256 and len(selected.gml_sha256) == 64 else None,
        confidence=result.confidence if result.found and result.confidence is not None else 0.2,
        manual_review_required=not confident,
    )


def lookup_warning(result: ResolutionLookupResult) -> WarningMessage:
    return WarningMessage(
        code=result.reason_code,
        message=result.message,
        severity="info" if result.found and result.document_url else "warning",
        source_name="mpzp",
    )


async def enrich_resolution_with_lookup(
    resolution: MpzpActsResolution,
    *,
    teryt: str | None,
    parcel_identifier: str | None = None,
    service: ResolutionLookupService | None = None,
) -> tuple[MpzpActsResolution, list[SourceMetadata], list[WarningMessage]]:
    """Dla aktów bez adresu tekstu szuka uchwały po numerze; zwraca rozstrzygnięcie, źródła i ostrzeżenia.

    ``service=None`` oznacza usługę z konfiguracji (``None`` z konfiguracji = szukanie wyłączone → bez zmian).
    """
    try:
        active = service if service is not None else ru_resolution_lookup_service()
        if active is None:
            return resolution, [], []
        targets = [item for item in resolution.records if needs_lookup(item)][:MAX_LOOKUPS_PER_ANALYSIS]
        if not targets:
            return resolution, [], []
        replacements: dict[int, MpzpActRecord] = {}
        sources: list[SourceMetadata] = []
        warnings: list[WarningMessage] = []
        for record in targets:
            result = await asyncio.to_thread(active.lookup, _query(record, teryt, parcel_identifier))
            result = _with_gazette(result, record)
            replacements[id(record)] = apply_lookup(record, result)
            sources.append(lookup_source(result))
            warnings.append(lookup_warning(result))
        records = tuple(replacements.get(id(item), item) for item in resolution.records)
        return replace(resolution, records=records), sources, warnings
    except Exception as exc:  # noqa: BLE001 - szukanie jest pomocnicze: błąd nie może zatrzymać analizy
        logger.exception("mpzp_resolution_lookup_error", extra={"error": type(exc).__name__})
        return (
            resolution,
            [],
            [
                WarningMessage(
                    code=LOOKUP_INTERNAL_ERROR,
                    message="Szukanie uchwały po numerze zakończyło się błędem wewnętrznym; wynik nie jest ustalony.",
                    severity="warning",
                    source_name="mpzp",
                )
            ],
        )


__all__ = [
    "LOOKUP_MATCHED",
    "apply_lookup",
    "enrich_resolution_with_lookup",
    "lookup_source",
    "lookup_warning",
    "needs_lookup",
]
