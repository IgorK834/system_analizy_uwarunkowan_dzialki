"""Mapowanie wyniku EGiB na kontrakt API i bezpieczny odczyt historyczny (AU-212)."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.modules.analysis.application.egib import EgibOutcome, EgibParcelOutcome
from app.modules.analysis.domain.egib import (
    EGIB_SOURCE_ID,
    REASON_AREA_UNIT_UNKNOWN,
    REASON_CLASSIFICATION_UNPARSED,
    REASON_NOT_A_PARCEL,
    REASON_NOT_RECORDED,
    REASON_UNEXPECTED_ERROR,
    parse_land_use,
    parse_official_area_sqm,
)
from app.schemas.analyze import WarningMessage
from app.schemas.egib import EgibLandUse, EgibParcelRecord, EgibResult
from app.schemas.source import SourceMetadata

SOURCE_NAME = "EGiB (powiatowa usługa WFS)"
_AVAILABLE_CONFIDENCE = 0.8


def _source(outcome: EgibOutcome) -> SourceMetadata:
    url = next((item.source_url for item in outcome.parcels if item.source_url), None)
    available = outcome.status == "available"
    return SourceMetadata(
        source_id=EGIB_SOURCE_ID,
        source_name=SOURCE_NAME,
        source_url=url,
        # Czas odczytu istnieje tylko, gdy usługa została zapytana; bez zapytania świeżość jest „nieustalona”.
        fetched_at=outcome.fetched_at,
        response_status=None,
        confidence=_AVAILABLE_CONFIDENCE if available else 0.0,
        manual_review_required=not available,
    )


def missing_egib(status: str = "unknown", reason: str = REASON_NOT_RECORDED) -> EgibResult:
    """Sekcja bez danych: zapis sprzed AU-212 (``unknown``) albo błąd (``unavailable``) — nigdy „brak użytku”."""
    source = None
    if status != "unknown":
        source = SourceMetadata(
            source_id=EGIB_SOURCE_ID,
            source_name=SOURCE_NAME,
            confidence=0.0,
            manual_review_required=True,
        )
    return EgibResult(
        status=status,  # type: ignore[arg-type]
        reason_code=reason,
        source=source,
        warnings=["Danych ewidencyjnych nie ustalono. Brak danych nie oznacza braku użytku, klasy ani ograniczeń."],
    )


def not_applicable_egib() -> EgibResult:
    """Wielokąt użytkownika nie jest działką: brak identyfikatora, więc nie ma czego szukać w ewidencji."""
    return build_egib_result(EgibOutcome("no_coverage", REASON_NOT_A_PARCEL, ()))


def egib_from_snapshot(raw: dict[str, Any] | None) -> EgibResult:
    if raw is None:
        return missing_egib()
    try:
        return EgibResult.model_validate(raw)
    except ValidationError:
        return missing_egib("unavailable", "SNAPSHOT_SCHEMA_INVALID")


def _record(item: EgibParcelOutcome, warnings: list[str]) -> EgibParcelRecord:
    base = {
        "parcel_identifier": item.parcel_identifier,
        "status": item.status,
        "reason_code": item.reason_code,
        "geometric_area_sqm": item.geometric_area_sqm,
    }
    record = item.record
    if record is not None and record.ignored_attributes:
        warnings.append(
            "Usługa zwróciła atrybuty spoza listy dozwolonej (" + ", ".join(record.ignored_attributes) + "); "
            "ich wartości odrzucono."
        )
    if item.status != "available" or record is None:
        return EgibParcelRecord(**base)  # type: ignore[arg-type]
    area = parse_official_area_sqm(record.area_raw, item.area_unit)
    if record.area_raw and area is None:
        warnings.append(
            f"Działka {item.parcel_identifier}: pole powierzchni ({record.area_raw}) nie jest liczbą z ustaloną "
            f"jednostką — nie przeliczono ({REASON_AREA_UNIT_UNKNOWN})."
        )
    tokens = parse_land_use(record.land_use_raw)
    if any(not token.recognized for token in tokens):
        warnings.append(
            f"Działka {item.parcel_identifier}: część klasoużytków nie pasuje do słownika EGiB i została pokazana "
            f"w oryginale ({REASON_CLASSIFICATION_UNPARSED})."
        )
    return EgibParcelRecord(
        **base,  # type: ignore[arg-type]
        official_area_sqm=area,
        official_area_raw=record.area_raw,
        area_unit=item.area_unit if area is not None else None,  # type: ignore[arg-type]
        area_difference_sqm=(item.geometric_area_sqm - area) if area is not None else None,
        land_use_raw=record.land_use_raw,
        land_use=[
            EgibLandUse(raw=token.raw, use_code=token.use_code, soil_class=token.soil_class, recognized=token.recognized)
            for token in tokens
        ],
        updated_at_raw=record.updated_raw,
    )


def build_egib_result(outcome: EgibOutcome) -> EgibResult:
    warnings: list[str] = []
    parcels = [_record(item, warnings) for item in outcome.parcels]
    if outcome.status != "available":
        warnings.append("Danych ewidencyjnych nie ustalono dla całego terenu. Brak danych nie oznacza braku użytku ani ograniczeń.")
    return EgibResult(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code,
        parcels=parcels,
        source=_source(outcome),
        warnings=list(dict.fromkeys(warnings)),
    )


def egib_sources(result: EgibResult) -> list[SourceMetadata]:
    return [result.source] if result.source is not None else []


def egib_warnings(result: EgibResult) -> list[WarningMessage]:
    """Ostrzeżenie tylko przy awarii usługi; stan „kontrakt wymagany” jest stałym stanem sekcji, nie ostrzeżeniem."""
    if result.status != "unavailable" and result.reason_code != REASON_UNEXPECTED_ERROR:
        return []
    return [
        WarningMessage(
            code=f"EGIB_{result.reason_code or 'UNAVAILABLE'}",
            message="Nie udało się odczytać danych ewidencyjnych (EGiB). Brak danych nie oznacza braku użytku ani ograniczeń.",
            severity="warning",
            source_name=EGIB_SOURCE_ID,
        )
    ]
