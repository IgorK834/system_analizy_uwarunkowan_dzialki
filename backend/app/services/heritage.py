"""Mapowanie wyniku przypadku użycia zabytków (rejestry NID) na sekcję ``heritage`` kontraktu API (#314, ADR-063).

Sekcja jest informacyjna: nie wchodzi do macierzy jakości ani do kompletności (jak linie energetyczne, #391), a jej awaria nigdy
nie przerywa analizy. Statusy są rozłączne; awaria rejestru, sprawdzenie samym próbkowaniem punktów i pusty promień nie są
„brakiem ochrony”.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Final

from shapely import from_wkt

from app.core.settings import settings
from app.modules.analysis.domain.heritage import (
    HERITAGE_WFS_SOURCE_ID,
    HERITAGE_WMS_SOURCE_ID,
    REASON_FEATURE_DISABLED,
    REASON_NOT_RECORDED,
    REASON_UNEXPECTED_ERROR,
    HeritageFeature,
    HeritageOutcome,
    RegisterCheck,
    SourceProvenance,
)
from app.schemas.heritage import (
    HeritageObject,
    HeritageRegisterCheckResult,
    HeritageResult,
    HeritageSummaryResult,
)
from app.schemas.source import SourceMetadata, WarningMessage
from app.services.geojson import analysis_layer_geometry_to_geojson

LEGACY_HERITAGE_WARNING: Final[str] = (
    "Zapis sprzed sekcji zabytków (#314) — brak informacji o zabytkach i ochronie archeologicznej; nie oznacza to braku ochrony."
)
_DATE_REASON: Final[str] = (
    "Usługi NID nie podają daty zestawu danych w odpowiedzi; rejestry są aktualizowane kwartalnie (dane.gov.pl, NID)."
)
_WFS_VERSION: Final[str] = "WFS 2.0.0: Pomniki Historii, Światowe Dziedzictwo UNESCO (NID)"
_WMS_VERSION: Final[str] = "WMS 1.3.0 GetFeatureInfo: rejestr zabytków nieruchomych i archeologicznych (NID)"
_WFS_REGISTERS: Final[frozenset[str]] = frozenset({"monuments_of_history", "world_heritage"})


def _geojson(feature: HeritageFeature) -> dict[str, Any] | None:
    if not feature.geometry_wkt:
        return None
    record = feature.record
    properties = {
        "feature_id": record.feature_id,
        "register": record.register_id,
        "name": record.name,
        "relation": feature.relation,
        "distance_m": feature.distance_m,
    }
    return analysis_layer_geometry_to_geojson(from_wkt(feature.geometry_wkt), "heritage", properties)


def _object(feature: HeritageFeature) -> HeritageObject:
    record = feature.record
    return HeritageObject(
        register_id=record.register_id,
        feature_id=record.feature_id,
        name=record.name,
        protection_class=record.protection_class,
        record_kind=record.record_kind,
        legal_foundation_date=record.legal_foundation_date,  # type: ignore[arg-type]  # ISO 8601 -> date (walidacja pydantic)
        legal_foundation_document=record.legal_foundation_document,
        percentage_under_designation=record.percentage_under_designation,
        relation=feature.relation,
        distance_m=round(feature.distance_m, 2) if feature.distance_m is not None else None,
        overlap_share=round(feature.overlap_share, 4) if feature.overlap_share is not None else None,
        method="wms_point_probe" if feature.relation == "point_probe" else "wfs_geometry",
        geometry_geojson=_geojson(feature),
    )


def _check(check: RegisterCheck) -> HeritageRegisterCheckResult:
    return HeritageRegisterCheckResult(
        register_id=check.register_id,
        method=check.method,
        status=check.status,
        reason_code=check.reason_code,
        objects_in_source=check.objects_in_source,
        points_probed=check.points_probed,
    )


def _combined(provenances: list[SourceProvenance]) -> tuple[str | None, str | None, datetime | None, int | None, bool]:
    """Adres, skrót, czas, status HTTP i flaga porażki z listy śladów zapytań (jeden ślad na rejestr albo punkt)."""
    if not provenances:
        return None, None, None, None, True
    digests = sorted(item.sha256 for item in provenances if item.sha256)
    digest = hashlib.sha256("\n".join(digests).encode()).hexdigest() if digests and len(digests) == len(provenances) else None
    failed = any(item.failed for item in provenances)
    status = next((item.response_status for item in provenances if item.failed and item.response_status), provenances[0].response_status)
    return provenances[0].url, digest, max(item.fetched_at for item in provenances), status, failed


def _source(
    checks: tuple[RegisterCheck, ...], *, source_id: str, name: str, version: str, registers: frozenset[str] | None, confidence: float
) -> SourceMetadata | None:
    selected = [c for c in checks if (c.register_id in registers if registers is not None else c.register_id not in _WFS_REGISTERS)]
    provenances = [c.provenance for c in selected if c.provenance is not None]
    if not selected:
        return None
    url, digest, fetched_at, status, failed = _combined(provenances)
    unavailable = any(c.status == "unavailable" for c in selected)
    return SourceMetadata(
        source_id=source_id,
        source_name=name,
        source_version=version,
        source_url=url,
        fetched_at=fetched_at or datetime.now(timezone.utc),
        response_status=status,
        artifact_sha256=digest,
        data_as_of_reason=_DATE_REASON,
        confidence=0.0 if unavailable or failed else confidence,
        manual_review_required=unavailable or failed,
    )


def build_heritage(outcome: HeritageOutcome) -> HeritageResult:
    """Sekcja ``heritage`` z wyniku przypadku użycia."""
    summary = outcome.summary
    by_register = summary.by_register if summary is not None else {}
    source = _source(
        outcome.checks, source_id=HERITAGE_WFS_SOURCE_ID, name="NID — Pomniki Historii i Światowe Dziedzictwo (WFS)",
        version=_WFS_VERSION, registers=_WFS_REGISTERS, confidence=0.9,
    )
    probe_source = _source(
        outcome.checks, source_id=HERITAGE_WMS_SOURCE_ID, name="NID — rejestr zabytków nieruchomych i archeologicznych (WMS)",
        version=_WMS_VERSION, registers=None, confidence=0.6,
    )
    return HeritageResult(
        status=outcome.status,
        reason_code=outcome.reason_code,
        radius_m=outcome.plan.radius_m,
        summary=(
            HeritageSummaryResult(
                count=summary.count,
                in_contact_count=summary.intersecting_count,
                monuments_of_history_count=by_register.get("monuments_of_history", 0),
                world_heritage_count=by_register.get("world_heritage", 0),
                immovable_register_count=by_register.get("immovable_register", 0),
                archaeological_register_count=by_register.get("archaeological_register", 0),
                nearest_distance_m=round(summary.nearest_distance_m, 2) if summary.nearest_distance_m is not None else None,
            )
            if summary is not None
            else None
        ),
        objects=[_object(item) for item in outcome.features],
        objects_truncated=outcome.truncated,
        registers=[_check(check) for check in outcome.checks],
        source=source,
        probe_source=probe_source,
        warnings=list(outcome.warnings),
    )


def _placeholder_source() -> SourceMetadata:
    return SourceMetadata(
        source_id=HERITAGE_WFS_SOURCE_ID,
        source_name="NID — Pomniki Historii i Światowe Dziedzictwo (WFS)",
        source_version=_WFS_VERSION,
        data_as_of_reason=_DATE_REASON,
        confidence=0.0,
        manual_review_required=True,
    )


def missing_heritage(reason_code: str, warning: str) -> HeritageResult:
    """Sekcja niesprawdzona (wyłączona, błąd mapowania): jawne ``unavailable``, nigdy „brak zabytków”."""
    return HeritageResult(
        status="unavailable",
        reason_code=reason_code,
        radius_m=float(settings.heritage_radius_m),
        source=_placeholder_source(),
        warnings=[warning],
    )


def disabled_heritage() -> HeritageResult:
    return missing_heritage(REASON_FEATURE_DISABLED, "Kontekst zabytków jest wyłączony w konfiguracji — zabytków nie sprawdzono.")


def failed_heritage(error_name: str) -> HeritageResult:
    return missing_heritage(
        REASON_UNEXPECTED_ERROR, f"Nieoczekiwany błąd kontekstu zabytków ({error_name}) — rejestrów NID nie sprawdzono."
    )


def heritage_from_snapshot(raw: dict[str, Any] | None) -> HeritageResult:
    """Odczyt historyczny: brak zapisu to ``unknown``, nigdy „brak zabytków”."""
    if raw is None:
        return HeritageResult(status="unknown", reason_code=REASON_NOT_RECORDED, warnings=[LEGACY_HERITAGE_WARNING])
    return HeritageResult.model_validate(raw)


def heritage_warnings(section: HeritageResult | None) -> list[WarningMessage]:
    if section is None or section.status == "unknown":
        return []
    degraded = section.status == "unavailable" or any(c.status == "unavailable" for c in section.registers)
    return [
        WarningMessage(
            code=f"HERITAGE_{section.reason_code or 'WARNING'}",
            message=message,
            severity="warning" if degraded else "info",  # type: ignore[arg-type]
            source_name=HERITAGE_WFS_SOURCE_ID,
        )
        for message in section.warnings
    ]


def heritage_sources(section: HeritageResult | None) -> list[SourceMetadata]:
    if section is None:
        return []
    return [item for item in (section.source, section.probe_source) if item is not None]
