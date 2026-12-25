"""Mapowanie wyników przypadków użycia stref ochronnych na sekcję ``special_zones`` kontraktu API (#322, AU-216, ADR-069).

Sekcja ma cztery podwarstwy o osobnych źródłach i statusach. Status zbiorczy: ``available`` gdy którakolwiek podwarstwa ma fakt,
w przeciwnym razie ``unavailable`` gdy któraś nie odpowiedziała, ``no_match`` gdy wszystkie sprawdzone są puste, ``no_coverage`` gdy
żadna nie pokrywa działki. Tereny zamknięte (brak publicznego źródła) nie wchodzą do statusu zbiorczego. Awaria podwarstwy nigdy
nie jest „brakiem ograniczenia”, a sekcja wchodzi do macierzy jakości jako trzy sekcje (CPK, cmentarze, uzdrowiska).
"""

from __future__ import annotations

from typing import Any, Final


from app.modules.analysis.application.special_zones import CemeteriesOutcome, CpkOutcome, SpaOutcome
from app.modules.analysis.domain.special_zones import (
    CLOSED_AREAS_SOURCE_ID,
    CPK_SOURCE_ID,
    REASON_CLOSED_AREAS_NO_PUBLIC_SOURCE,
    REASON_FEATURE_DISABLED,
    REASON_NOT_RECORDED,
    REASON_UNEXPECTED_ERROR,
    SPA_SOURCE_ID,
    CemeteryCandidate,
    CpkCandidate,
)
from app.schemas.source import SourceMetadata, WarningMessage
from app.schemas.special_zones import (
    CemeteriesBlock,
    CemeteryItem,
    CemeterySummary,
    ClosedAreasBlock,
    CpkBlock,
    CpkItem,
    CpkSummary,
    SpaBlock,
    SpaItem,
    SpecialZonesResult,
)
from app.services.bdot_context import bdot_source_metadata, releases_info
from app.services.geojson import analysis_layer_geometry_to_geojson

CPK_SOURCE_NAME: Final[str] = "Port Polska (CPK) — WFS GUGiK"
SPA_SOURCE_NAME: Final[str] = "Rejestr uzdrowisk i obszarów ochrony uzdrowiskowej (Minister Zdrowia)"
CLOSED_AREAS_SOURCE_NAME: Final[str] = "Tereny zamknięte (brak publicznego źródła)"
LEGACY_SPECIAL_ZONES_WARNING: Final[str] = (
    "Zapis sprzed sekcji stref ochronnych (#322) — brak informacji o strefach; nie oznacza to braku ograniczeń."
)
CLOSED_AREAS_WARNING: Final[str] = (
    "Terenów zamkniętych nie sprawdzono: oficjalna warstwa Geoportalu została wycofana w 2022 r., a publicznego zamiennika nie ma. "
    "To nie oznacza, że w sąsiedztwie nie ma terenu zamkniętego."
)
_ORDER: Final[tuple[str, ...]] = ("available", "unavailable", "no_match", "no_coverage", "unknown")


def _cpk_item(candidate: CpkCandidate) -> CpkItem:
    feature = candidate.feature
    geometry = analysis_layer_geometry_to_geojson(
        candidate.clipped, "special_zones_cpk",
        {"item_id": feature.feature_id, "kind": feature.kind, "relation": candidate.relation, "distance_m": candidate.distance_m},
    )
    return CpkItem(
        item_id=feature.feature_id, kind=feature.kind, layer=feature.layer, title=feature.title, legal_basis=feature.legal_basis,
        annex=feature.annex, relation=candidate.relation, distance_m=candidate.distance_m, geometry_geojson=geometry,
    )


def _cemetery_item(candidate: CemeteryCandidate) -> CemeteryItem:
    feature = candidate.feature
    geometry = analysis_layer_geometry_to_geojson(
        candidate.clipped, "special_zones_cemeteries",
        {"item_id": feature.feature_id, "kind": feature.kind, "relation": candidate.relation, "distance_m": candidate.distance_m},
    )
    return CemeteryItem(
        item_id=feature.feature_id, kind=feature.kind, relation=candidate.relation, distance_m=candidate.distance_m,
        near_state=candidate.near_state, presence_state=candidate.presence_state, geometry_geojson=geometry,
    )


def _cpk_source(outcome: CpkOutcome | None, *, ok: bool) -> SourceMetadata:
    return SourceMetadata(
        source_id=CPK_SOURCE_ID, source_name=CPK_SOURCE_NAME,
        source_url=outcome.source_url if outcome else None,
        fetched_at=outcome.fetched_at if outcome else None,
        artifact_sha256=outcome.artifact_sha256 if outcome else None,
        confidence=0.5 if ok else 0.0,
        # Weryfikacja ręczna tylko gdy źródło nie odpowiedziało w pełni; sam wynik (także „brak obszaru”) jest informacją, a skala map jest opisana w notatce.
        manual_review_required=(not ok) or bool(outcome and outcome.layers_failed),
        data_as_of_reason=(
            "Usługa WFS Port Polska nie podaje daty zestawu danych; granice obszarów pochodzą z załączników rozporządzenia i zarządzeń "
            "wojewody, a ich skala nie jest podana w usłudze."
        ),
    )


def _spa_source(outcome: SpaOutcome | None, *, ok: bool) -> SourceMetadata:
    return SourceMetadata(
        source_id=SPA_SOURCE_ID, source_name=SPA_SOURCE_NAME,
        source_url=outcome.source_url if outcome else None,
        source_version=outcome.register_version if outcome else None,
        data_as_of=outcome.data_as_of if outcome else None,
        data_as_of_basis="Wersja rejestru z pliku Ministerstwa Zdrowia (data w nagłówku pliku)." if outcome and outcome.data_as_of else None,
        confidence=0.7 if ok else 0.0,
        manual_review_required=(not ok) or bool(outcome and outcome.entries),  # gmina w rejestrze: strefy A, B, C wymagają sprawdzenia w akcie
        data_as_of_reason="Rejestr nie podaje daty zestawu w dostępnej odpowiedzi.",
    )


def _closed_areas_source() -> SourceMetadata:
    return SourceMetadata(
        source_id=CLOSED_AREAS_SOURCE_ID, source_name=CLOSED_AREAS_SOURCE_NAME, confidence=0.0, manual_review_required=True,
        data_as_of_reason="Brak publicznego źródła — nic nie odczytano.",
    )


def closed_areas_block() -> ClosedAreasBlock:
    return ClosedAreasBlock(
        status="no_coverage", reason_code=REASON_CLOSED_AREAS_NO_PUBLIC_SOURCE, source=_closed_areas_source(), warnings=[CLOSED_AREAS_WARNING]
    )


def _cpk_block(outcome: CpkOutcome) -> CpkBlock:
    ok = outcome.status in {"available", "no_match", "no_coverage"}
    summary = outcome.summary
    return CpkBlock(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code, radius_m=outcome.radius_m,
        layers_failed=[layer for layer, _ in outcome.layers_failed],
        summary=CpkSummary(**vars(summary)) if summary is not None else None,
        items=[_cpk_item(item) for item in outcome.items], items_truncated=outcome.truncated,
        source=_cpk_source(outcome, ok=ok), warnings=list(outcome.warnings),
    )


def _cemeteries_block(outcome: CemeteriesOutcome) -> CemeteriesBlock:
    covered = outcome.search_area_within_coverage
    partial = outcome.status in {"available", "no_match"} and covered is False
    summary = outcome.summary
    return CemeteriesBlock(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code, radius_m=outcome.radius_m, search_area_within_coverage=covered,
        releases=releases_info(outcome.releases, outcome.release),
        summary=CemeterySummary(**vars(summary)) if summary is not None else None,
        items=[_cemetery_item(item) for item in outcome.items], items_truncated=outcome.truncated,
        source=bdot_source_metadata(
            outcome.release, available=outcome.status in {"available", "no_match"}, partial=partial,
            manual_review=outcome.status not in {"available", "no_match"} or partial,
        ),
        warnings=list(outcome.warnings),
    )


def _spa_block(outcome: SpaOutcome) -> SpaBlock:
    ok = outcome.status in {"available", "no_match"}
    return SpaBlock(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code, commune_teryt6=outcome.commune_teryt6, register_version=outcome.register_version,
        items=[SpaItem(**{k: v for k, v in vars(entry).items()}) for entry in outcome.entries],
        source=_spa_source(outcome, ok=ok), warnings=list(outcome.warnings),
    )


def _aggregate(blocks: list[CpkBlock | CemeteriesBlock | SpaBlock]) -> tuple[str, str | None]:
    statuses = {block.status for block in blocks}
    for status in _ORDER:
        if status in statuses:
            chosen = status
            break
    else:  # pragma: no cover - lista bloków jest niepusta
        return "unknown", REASON_NOT_RECORDED
    if chosen == "available":
        return chosen, None
    reasons = [block.reason_code for block in blocks if block.status == chosen and block.reason_code]
    return chosen, reasons[0] if reasons else REASON_UNEXPECTED_ERROR


def build_special_zones(cpk: CpkOutcome, cemeteries: CemeteriesOutcome, spa: SpaOutcome) -> SpecialZonesResult:
    blocks: list[CpkBlock | CemeteriesBlock | SpaBlock] = [_cpk_block(cpk), _cemeteries_block(cemeteries), _spa_block(spa)]
    status, reason = _aggregate(blocks)
    return SpecialZonesResult(
        status=status,  # type: ignore[arg-type]
        reason_code=reason, cpk=blocks[0], cemeteries=blocks[1], spa=blocks[2], closed_areas=closed_areas_block(),  # type: ignore[arg-type]
    )


def missing_special_zones(status: str, reason: str, *, warning: str | None = None) -> SpecialZonesResult:
    """Jawny brak całej sekcji: wyłączona, błąd mapowania albo zapis sprzed sekcji — nigdy „brak ograniczeń”."""
    return SpecialZonesResult(
        status=status,  # type: ignore[arg-type]
        reason_code=reason,
        closed_areas=closed_areas_block() if status != "unknown" else None,
        warnings=[warning] if warning else [],
    )


def disabled_special_zones() -> SpecialZonesResult:
    return missing_special_zones(
        "unavailable", REASON_FEATURE_DISABLED,
        warning="Kontekst stref ochronnych jest wyłączony w konfiguracji — stref nie sprawdzono.",
    )


def failed_special_zones(error_name: str) -> SpecialZonesResult:
    return missing_special_zones(
        "unavailable", REASON_UNEXPECTED_ERROR,
        warning=f"Nieoczekiwany błąd kontekstu stref ochronnych ({error_name}) — stref nie sprawdzono.",
    )


def special_zones_from_snapshot(raw: dict[str, Any] | None) -> SpecialZonesResult:
    if raw is None:
        return missing_special_zones("unknown", REASON_NOT_RECORDED, warning=LEGACY_SPECIAL_ZONES_WARNING)
    return SpecialZonesResult.model_validate(raw)


def _blocks(section: SpecialZonesResult) -> list[tuple[str, CpkBlock | CemeteriesBlock | SpaBlock | ClosedAreasBlock]]:
    return [
        (name, block)
        for name, block in (("CPK", section.cpk), ("CEMETERIES", section.cemeteries), ("SPA", section.spa), ("CLOSED_AREAS", section.closed_areas))
        if block is not None
    ]


def special_zones_warnings(section: SpecialZonesResult | None) -> list[WarningMessage]:
    if section is None:
        return []
    result = [
        WarningMessage(code=f"SPECIAL_ZONES_{section.reason_code or 'WARNING'}", message=message, severity="warning", source_name="special_zones")
        for message in section.warnings
    ]
    for name, block in _blocks(section):
        severity = "info" if block.status in {"available", "no_match", "no_coverage"} and not block.reason_code else "warning"
        if name == "CLOSED_AREAS":
            severity = "info"
        for message in block.warnings:
            result.append(
                WarningMessage(
                    code=f"SPECIAL_ZONES_{name}_{block.reason_code or 'WARNING'}", message=message,
                    severity=severity,  # type: ignore[arg-type]
                    source_name=block.source.source_id if block.source and block.source.source_id else "special_zones",
                )
            )
    return result


def special_zones_sources(section: SpecialZonesResult | None) -> list[SourceMetadata]:
    if section is None:
        return []
    return [block.source for _, block in _blocks(section) if block.source is not None and block.source.source_id != CLOSED_AREAS_SOURCE_ID]


__all__ = [
    "build_special_zones", "disabled_special_zones", "failed_special_zones", "missing_special_zones",
    "special_zones_from_snapshot", "special_zones_sources", "special_zones_warnings",
]
