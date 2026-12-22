"""Mapowanie wyników przypadków użycia na sekcję ``nuisances`` kontraktu API (#319, AU-213, ADR-072).

Sześć podsekcji: hałas i jakość powietrza są odnotowywane z klas sekcji ``additional_constraints`` (bez ponownego zapytania do usług), azbest
ma własne zapytanie do Bazy Azbestowej, a obiekty uciążliwe, osiadanie i stagnacja wody to stałe ``no_coverage`` (``contract_required``).
Status zbiorczy: ``available`` gdy którakolwiek sprawdzalna podsekcja ma fakt, w przeciwnym razie ``unavailable`` gdy któraś nie odpowiedziała,
``no_match`` gdy wszystkie sprawdzone są puste, ``no_coverage`` gdy żadna nie pokrywa działki. Awaria podsekcji nigdy nie jest „brakiem zagrożenia”.
"""

from __future__ import annotations

from typing import Any, Final

from app.modules.analysis.application.nuisances import AsbestosOutcome
from app.modules.analysis.domain.nuisances import (
    ASBESTOS_SOURCE_ID,
    NUISANCE_OBJECTS_SOURCE_ID,
    REASON_FEATURE_DISABLED,
    REASON_NOT_RECORDED,
    REASON_OBJECTS_CONTRACT_REQUIRED,
    REASON_REFERENCE_NOT_AVAILABLE,
    REASON_SUBSIDENCE_CONTRACT_REQUIRED,
    REASON_UNEXPECTED_ERROR,
    REASON_WATER_STAGNATION_CONTRACT_REQUIRED,
    SUBSIDENCE_SOURCE_ID,
    WATER_STAGNATION_SOURCE_ID,
    AsbestosCandidate,
)
from app.schemas.additional import AdditionalCategory, AdditionalConstraintsResult
from app.schemas.nuisances import (
    AirQualityBlock,
    AsbestosBlock,
    AsbestosItem,
    AsbestosSummary,
    ContractRequiredBlock,
    NoiseBlock,
    NuisancesResult,
)
from app.schemas.source import SourceMetadata, WarningMessage
from app.services.geojson import analysis_layer_geometry_to_geojson

ASBESTOS_SOURCE_NAME: Final[str] = "Baza Azbestowa — GeoAzbest (Ministerstwo Rozwoju i Technologii, WFS)"
LEGACY_NUISANCES_WARNING: Final[str] = (
    "Zapis sprzed sekcji zagrożeń i uciążliwości (#319) — brak informacji o azbeście i uciążliwościach; nie oznacza to braku zagrożeń."
)
_CONTRACT_REQUIRED: Final[dict[str, tuple[str, str, str, str]]] = {
    # klucz podsekcji -> (source_id, nazwa, reason_code, komunikat)
    "nuisance_objects": (
        NUISANCE_OBJECTS_SOURCE_ID, "Obiekty uciążliwe (BDOT10k) — kontrakt do ustalenia", REASON_OBJECTS_CONTRACT_REQUIRED,
        "Obiektów uciążliwych (zbiorniki, transformatory, oczyszczalnie) nie sprawdzono: „obiekt uciążliwy” nie jest klasą BDOT10k, a wybór klas i "
        "promienia wymaga decyzji właściciela. To nie oznacza braku obiektów uciążliwych w sąsiedztwie.",
    ),
    "subsidence": (
        SUBSIDENCE_SOURCE_ID, "Osiadanie terenu (EGMS, Copernicus) — kontrakt do ustalenia", REASON_SUBSIDENCE_CONTRACT_REQUIRED,
        "Osiadania terenu nie sprawdzono: dane EGMS wymagają konta EU Login i importu, którego nie wykonano. To nie oznacza stabilnego gruntu.",
    ),
    "water_stagnation": (
        WATER_STAGNATION_SOURCE_ID, "Stagnacja wody (heurystyka z NMT) — kontrakt do ustalenia", REASON_WATER_STAGNATION_CONTRACT_REQUIRED,
        "Zagrożenia stagnacją wody nie sprawdzono: depresje bezodpływowe z NMT byłyby heurystyką bez zbioru kontrolnego i progów potwierdzonych "
        "przez właściciela. To nie oznacza dobrego odpływu wody.",
    ),
}
_ORDER: Final[tuple[str, ...]] = ("available", "unavailable", "no_match", "no_coverage", "unknown")


def _contract_required_block(key: str) -> ContractRequiredBlock:
    source_id, name, reason, message = _CONTRACT_REQUIRED[key]
    return ContractRequiredBlock(
        status="no_coverage", reason_code=reason, warnings=[message],
        source=SourceMetadata(source_id=source_id, source_name=name, confidence=0.0, manual_review_required=True,
                              data_as_of_reason="Brak potwierdzonego kontraktu źródła — nic nie odczytano."),
    )


def _category(additional: AdditionalConstraintsResult | None, key: str) -> AdditionalCategory | None:
    if additional is None:
        return None
    return next((item for item in additional.categories if item.key == key), None)


def _mirrored_status(category: AdditionalCategory | None) -> tuple[str, str | None]:
    """Status klasy ``additional_constraints`` na status podsekcji; ``research`` i brak klasy to jawny brak pokrycia."""
    if category is None:
        return "unavailable", REASON_FEATURE_DISABLED
    if category.status == "research":
        return "no_coverage", category.reason_code or REASON_REFERENCE_NOT_AVAILABLE
    return category.status, category.reason_code


def _band(value_low: int | None, value_high: int | None) -> str | None:
    if value_low is None:
        return None
    return f"{value_low}–{value_high} dB" if value_high is not None else f"≥ {value_low} dB"


def _strongest(values: list[Any], indicator: str) -> str | None:
    rows = [item for item in values if item.indicator == indicator and item.db_low is not None]
    if not rows:
        return None
    best = max(rows, key=lambda item: item.db_low)
    return _band(best.db_low, best.db_high)


def _noise_block(additional: AdditionalConstraintsResult | None) -> NoiseBlock:
    category = _category(additional, "noise")
    status, reason = _mirrored_status(category)
    if category is None:
        return NoiseBlock(status=status, reason_code=reason, warnings=["Klasa hałasu sekcji „Dodatkowe uwarunkowania” nie jest dostępna — hałasu nie sprawdzono."])  # type: ignore[arg-type]
    values = list(category.noise)
    warnings = list(category.warnings)
    if status == "no_match":
        warnings.append("Brak trafienia w mapach akustycznych 2017 nie oznacza ciszy: mapy obejmują tylko główne drogi, koleje, lotniska i aglomeracje.")
    return NoiseBlock(
        status=status, reason_code=reason,  # type: ignore[arg-type]
        strongest_lden_class=_strongest(values, "Lden"), strongest_lnight_class=_strongest(values, "Lnight"),
        entries_count=len(values) if status == "available" else None,
        map_year=max((item.map_year for item in values), default=None), source=category.source, warnings=warnings,
    )


def _air_block(additional: AdditionalConstraintsResult | None) -> AirQualityBlock:
    category = _category(additional, "air_quality")
    status, reason = _mirrored_status(category)
    if category is None:
        return AirQualityBlock(status=status, reason_code=reason, warnings=["Klasa jakości powietrza sekcji „Dodatkowe uwarunkowania” nie jest dostępna — jakości powietrza nie sprawdzono."])  # type: ignore[arg-type]
    air = category.air_quality
    nearest = min(air.stations, key=lambda item: item.distance_km) if air is not None and air.stations else None
    return AirQualityBlock(
        status=status, reason_code=reason,  # type: ignore[arg-type]
        nearest_station=nearest.name if nearest else None, nearest_station_distance_km=nearest.distance_km if nearest else None,
        index_category=nearest.index_category if nearest else None, stations_in_radius=air.stations_in_radius if air else None,
        source=category.source, warnings=list(category.warnings),
    )


def _asbestos_item(candidate: AsbestosCandidate) -> AsbestosItem:
    feature = candidate.feature
    geometry = analysis_layer_geometry_to_geojson(
        candidate.clipped, "nuisances_asbestos",
        {"item_id": feature.feature_id, "kind": feature.kind, "relation": candidate.relation, "distance_m": candidate.distance_m},
    )
    return AsbestosItem(
        item_id=feature.feature_id, kind=feature.kind, layer=feature.layer, parcel_id=feature.parcel_id, urgency_degree=feature.urgency_degree,
        urgency_label=feature.urgency_label, planned_removal_year=feature.planned_removal_year, removal_year=feature.removal_year,
        relation=candidate.relation, distance_m=candidate.distance_m, overlap_sqm=candidate.overlap_sqm, geometry_geojson=geometry,
    )


def _asbestos_source(outcome: AsbestosOutcome | None, *, ok: bool) -> SourceMetadata:
    return SourceMetadata(
        source_id=ASBESTOS_SOURCE_ID, source_name=ASBESTOS_SOURCE_NAME,
        source_url=outcome.source_url if outcome else None,
        fetched_at=outcome.fetched_at if outcome else None,
        artifact_sha256=outcome.artifact_sha256 if outcome else None,
        confidence=0.6 if ok else 0.0,
        manual_review_required=(not ok) or bool(outcome and (outcome.layers_failed or outcome.status in {"available", "no_match"})),
        data_as_of_reason=(
            "Usługa WFS GeoAzbest nie podaje daty zestawu danych; wpisy wprowadzają gminy i marszałkowie, więc stan zależy od ostatniej "
            "inwentaryzacji danej gminy."
        ),
    )


def _asbestos_block(outcome: AsbestosOutcome) -> AsbestosBlock:
    ok = outcome.status in {"available", "no_match", "no_coverage"}
    summary = outcome.summary
    return AsbestosBlock(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code, radius_m=outcome.radius_m, commune_teryt6=outcome.commune_teryt6,
        commune_records=outcome.commune_records, layers_failed=[layer for layer, _ in outcome.layers_failed],
        summary=AsbestosSummary(**vars(summary)) if summary is not None else None,
        items=[_asbestos_item(item) for item in outcome.items], items_truncated=outcome.truncated,
        source=_asbestos_source(outcome, ok=ok), warnings=list(outcome.warnings),
    )


def _aggregate(blocks: list[NoiseBlock | AirQualityBlock | AsbestosBlock]) -> tuple[str, str | None]:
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


def build_nuisances(asbestos: AsbestosOutcome, additional: AdditionalConstraintsResult | None) -> NuisancesResult:
    blocks: list[NoiseBlock | AirQualityBlock | AsbestosBlock] = [_noise_block(additional), _air_block(additional), _asbestos_block(asbestos)]
    status, reason = _aggregate(blocks)
    return NuisancesResult(
        status=status,  # type: ignore[arg-type]
        reason_code=reason, noise=blocks[0], air_quality=blocks[1], asbestos=blocks[2],  # type: ignore[arg-type]
        nuisance_objects=_contract_required_block("nuisance_objects"), subsidence=_contract_required_block("subsidence"),
        water_stagnation=_contract_required_block("water_stagnation"),
    )


def missing_nuisances(status: str, reason: str, *, warning: str | None = None) -> NuisancesResult:
    """Jawny brak całej sekcji: wyłączona, błąd mapowania albo zapis sprzed sekcji — nigdy „brak zagrożeń”."""
    fixed = status != "unknown"
    return NuisancesResult(
        status=status,  # type: ignore[arg-type]
        reason_code=reason,
        nuisance_objects=_contract_required_block("nuisance_objects") if fixed else None,
        subsidence=_contract_required_block("subsidence") if fixed else None,
        water_stagnation=_contract_required_block("water_stagnation") if fixed else None,
        warnings=[warning] if warning else [],
    )


def disabled_nuisances() -> NuisancesResult:
    return missing_nuisances(
        "unavailable", REASON_FEATURE_DISABLED, warning="Kontekst zagrożeń i uciążliwości jest wyłączony w konfiguracji — azbestu nie sprawdzono."
    )


def failed_nuisances(error_name: str) -> NuisancesResult:
    return missing_nuisances(
        "unavailable", REASON_UNEXPECTED_ERROR,
        warning=f"Nieoczekiwany błąd kontekstu zagrożeń i uciążliwości ({error_name}) — azbestu nie sprawdzono.",
    )


def nuisances_from_snapshot(raw: dict[str, Any] | None) -> NuisancesResult:
    if raw is None:
        return missing_nuisances("unknown", REASON_NOT_RECORDED, warning=LEGACY_NUISANCES_WARNING)
    return NuisancesResult.model_validate(raw)


def _blocks(section: NuisancesResult) -> list[tuple[str, Any]]:
    named = (
        ("NOISE", section.noise), ("AIR_QUALITY", section.air_quality), ("ASBESTOS", section.asbestos),
        ("NUISANCE_OBJECTS", section.nuisance_objects), ("SUBSIDENCE", section.subsidence), ("WATER_STAGNATION", section.water_stagnation),
    )
    return [(name, block) for name, block in named if block is not None]


def nuisances_warnings(section: NuisancesResult | None) -> list[WarningMessage]:
    """Ostrzeżenia sekcji; hałas i jakość powietrza mają własne ostrzeżenia w ``additional_constraints`` (nie są dublowane)."""
    if section is None:
        return []
    result = [
        WarningMessage(code=f"NUISANCES_{section.reason_code or 'WARNING'}", message=message, severity="warning", source_name="nuisances")
        for message in section.warnings
    ]
    for name, block in _blocks(section):
        if name in {"NOISE", "AIR_QUALITY"}:
            continue
        severity = "info" if name in {"NUISANCE_OBJECTS", "SUBSIDENCE", "WATER_STAGNATION"} or (
            block.status in {"available", "no_match", "no_coverage"} and not block.reason_code
        ) else "warning"
        for message in block.warnings:
            result.append(
                WarningMessage(
                    code=f"NUISANCES_{name}_{block.reason_code or 'WARNING'}", message=message, severity=severity,  # type: ignore[arg-type]
                    source_name=block.source.source_id if block.source and block.source.source_id else "nuisances",
                )
            )
    return result


def nuisances_sources(section: NuisancesResult | None) -> list[SourceMetadata]:
    """Źródło azbestu; hałas i powietrze są w źródłach ``additional_constraints``, a ``contract_required`` niczego nie odczytało."""
    if section is None or section.asbestos is None or section.asbestos.source is None:
        return []
    return [section.asbestos.source]


__all__ = [
    "build_nuisances", "disabled_nuisances", "failed_nuisances", "missing_nuisances", "nuisances_from_snapshot", "nuisances_sources",
    "nuisances_warnings",
]
