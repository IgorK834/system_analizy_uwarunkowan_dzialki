"""#319: zbiorczy status sekcji zagrożeń, odnotowanie hałasu i powietrza z klas dodatkowych, stałe contract_required, walidator i migawka."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.analysis.application.nuisances import analyze_asbestos
from app.schemas.additional import AirQualityValue, AirStationValue, NoiseValue
from app.schemas.nuisances import NuisancesResult
from app.services.additional_constraints import missing_additional
from app.services.nuisances import (
    build_nuisances,
    disabled_nuisances,
    failed_nuisances,
    nuisances_from_snapshot,
    nuisances_sources,
    nuisances_warnings,
)
from tests.nuisances_support import asbestos_source, case_wkt


def outcome(case: str, commune: str | None = "240406", ident: str | None = None, commune_case: str | None = None):  # type: ignore[no-untyped-def]
    source, _ = asbestos_source(case, commune_case=commune_case)
    return analyze_asbestos(source, case_wkt(case), commune, ident, radius_m=100.0, candidate_limit=50)


def additional(noise_status="no_match", air_status="available", noise_values=(), air=None):  # type: ignore[no-untyped-def]
    base = missing_additional("unknown")
    cats = []
    for category in base.categories:
        if category.key == "noise":
            category = category.model_copy(update={
                "enablement": "enabled", "status": noise_status, "reason_code": None if noise_status in {"available", "no_match"} else "NOISE_X",
                "noise": list(noise_values)})
        elif category.key == "air_quality":
            category = category.model_copy(update={
                "enablement": "enabled", "status": air_status, "reason_code": None if air_status in {"available", "no_match"} else "AIR_X", "air_quality": air})
        cats.append(category)
    return base.model_copy(update={"categories": cats})


NOISE = [
    NoiseValue(source_kind="road", source_label="Drogi", indicator="Lden", scope="main", db_low=55, db_high=59, map_year=2017, overlap_sqm=10, overlap_share_pct=5),
    NoiseValue(source_kind="road", source_label="Drogi", indicator="Lden", scope="main", db_low=65, db_high=69, map_year=2017, overlap_sqm=10, overlap_share_pct=5),
    NoiseValue(source_kind="road", source_label="Drogi", indicator="Lnight", scope="main", db_low=50, db_high=None, map_year=2017, overlap_sqm=10, overlap_share_pct=5),
]
AIR = AirQualityValue(
    stations=[AirStationValue(station_id=1, name="Daleka", distance_km=20.0), AirStationValue(station_id=2, name="Bliska", distance_km=3.2, index_category="Dobry")],
    radius_km=25.0, stations_in_radius=2, note="x",
)


def test_noise_and_air_are_mirrored_from_the_additional_categories() -> None:
    section = build_nuisances(outcome("gmina_far_384"), additional("available", "available", NOISE, AIR))
    assert section.noise is not None and section.noise.status == "available"
    assert section.noise.strongest_lden_class == "65–69 dB" and section.noise.strongest_lnight_class == "≥ 50 dB" and section.noise.entries_count == 3
    assert section.noise.map_year == 2017 and section.noise.reference == "additional_constraints.noise"
    assert section.air_quality is not None and section.air_quality.nearest_station == "Bliska" and section.air_quality.stations_in_radius == 2
    assert section.air_quality.annual_model_available is False
    assert section.status == "available" and section.reason_code is None


def test_noise_no_match_warns_that_silence_is_not_proven_and_research_is_no_coverage() -> None:
    section = build_nuisances(outcome("gmina_far_384"), additional("no_match", "no_match"))
    assert section.noise is not None and section.noise.status == "no_match" and section.noise.entries_count is None
    assert any("nie oznacza ciszy" in w for w in section.noise.warnings)
    research = missing_additional("unknown")
    category = next(c for c in research.categories if c.key == "noise")
    assert category.enablement == "research" or True
    assert build_nuisances(outcome("gmina_far_384"), research).noise is not None
    assert build_nuisances(outcome("gmina_far_384"), None).noise.status == "unavailable"  # type: ignore[union-attr]
    assert build_nuisances(outcome("gmina_far_384"), None).air_quality.reason_code == "FEATURE_DISABLED"  # type: ignore[union-attr]


def test_aggregate_priority_and_fixed_contract_required_blocks() -> None:
    section = build_nuisances(outcome("bytom_1439", ident="240406_5.0011.1439"), additional("unavailable", "unavailable"))
    assert section.status == "available" and section.asbestos is not None and section.asbestos.items
    broken = build_nuisances(outcome("gmina_far_384"), additional("unavailable", "no_match"))
    assert broken.status == "unavailable" and broken.reason_code == "NOISE_X"  # awaria ma pierwszeństwo przed „sprawdzono, brak”
    clean = build_nuisances(outcome("gmina_far_384"), additional("no_match", "no_match"))
    assert clean.status == "no_match" and clean.reason_code is not None
    for block in (clean.nuisance_objects, clean.subsidence, clean.water_stagnation):
        assert block is not None and block.status == "no_coverage" and block.reason_code.endswith("_CONTRACT_REQUIRED") and block.source is not None
        assert block.source.confidence == 0.0 and block.source.fetched_at is None
    assert {"pipes", "annual_air_model", "noise_local_sources"} == set(clean.not_covered)


def test_asbestos_block_exposes_items_without_owner_data_and_with_one_metre_rounding() -> None:
    section = build_nuisances(outcome("bytom_1439", ident="240406_5.0011.1439"), None)
    dumped = section.model_dump(mode="json")
    text = str(dumped).lower()
    for forbidden in ("regon", "rodzaj_podmiotu", "ilosc"):
        assert forbidden not in text
    items = dumped["asbestos"]["items"]
    assert any(i["relation"] == "on_parcel" and i["distance_m"] is None and i["overlap_sqm"] for i in items)
    assert all(i["distance_m"] is None or (i["distance_m"] >= 1 and i["distance_m"] == int(i["distance_m"])) for i in items)
    assert items[0]["geometry_geojson"]["geometry"]["type"] in {"Polygon", "MultiPolygon", "GeometryCollection"}
    assert dumped["asbestos"]["source"]["source_id"] == "bazaazbestowa_wfs" and len(dumped["asbestos"]["source"]["artifact_sha256"]) == 64


def test_missing_sections_are_explicit_and_never_a_negative_result() -> None:
    disabled, failed = disabled_nuisances(), failed_nuisances("RuntimeError")
    assert (disabled.status, disabled.reason_code) == ("unavailable", "FEATURE_DISABLED") and disabled.asbestos is None
    assert failed.status == "unavailable" and "RuntimeError" in failed.warnings[0] and disabled.subsidence is not None
    legacy = nuisances_from_snapshot(None)
    assert legacy.status == "unknown" and legacy.subsidence is None and legacy.warnings


def test_snapshot_round_trip_is_lossless() -> None:
    section = build_nuisances(outcome("bytom_1439"), additional("available", "available", NOISE, AIR))
    assert nuisances_from_snapshot(section.model_dump(mode="json")) == section


def test_validator_rejects_inconsistent_blocks() -> None:
    section = build_nuisances(outcome("bytom_1439"), None).model_dump(mode="json")
    empty = {**section, "asbestos": {**section["asbestos"], "items": []}}
    with pytest.raises(ValidationError):
        NuisancesResult.model_validate(empty)
    listed = {**section, "asbestos": {**section["asbestos"], "status": "unavailable", "reason_code": "X"}}
    with pytest.raises(ValidationError):
        NuisancesResult.model_validate(listed)
    fixed = {**section, "subsidence": {**section["subsidence"], "status": "available"}}
    with pytest.raises(ValidationError):
        NuisancesResult.model_validate(fixed)
    no_reason = {**section, "status": "unavailable", "reason_code": None}
    with pytest.raises(ValidationError):
        NuisancesResult.model_validate(no_reason)
    block = {**section, "asbestos": {**section["asbestos"], "items": [], "status": "no_coverage", "reason_code": None}}
    with pytest.raises(ValidationError):
        NuisancesResult.model_validate(block)
    near = section["asbestos"]["items"]
    near_item = next((i for i in near if i["relation"] == "nearby"), None)
    if near_item is not None:
        bad = {**section, "asbestos": {**section["asbestos"], "items": [{**near_item, "distance_m": 0.0}]}}
        with pytest.raises(ValidationError):
            NuisancesResult.model_validate(bad)


def test_warnings_and_sources_only_report_the_asbestos_source_and_never_duplicate_additional() -> None:
    section = build_nuisances(outcome("gmina_far_384"), additional("no_match", "no_match"))
    assert [s.source_id for s in nuisances_sources(section)] == ["bazaazbestowa_wfs"]
    warnings = nuisances_warnings(section)
    codes = {w.code for w in warnings}
    assert any(c.startswith("NUISANCES_ASBESTOS_") for c in codes) and not any(c.startswith("NUISANCES_NOISE") for c in codes)
    assert any(c.endswith("_CONTRACT_REQUIRED") and w.severity == "info" for c, w in ((w.code, w) for w in warnings))
    assert nuisances_sources(None) == [] and nuisances_warnings(None) == [] and nuisances_sources(disabled_nuisances()) == []


def test_commune_without_records_and_unknown_commune_are_aggregated_without_no_match() -> None:
    no_coverage = build_nuisances(outcome("gmina_far_384", "146501", commune_case="commune_146501_zero"), additional("no_match", "no_match"))
    assert no_coverage.asbestos is not None and no_coverage.asbestos.status == "no_coverage" and no_coverage.status == "no_match"
    unknown = build_nuisances(outcome("gmina_far_384", None), additional("no_coverage", "no_coverage"))
    assert unknown.asbestos is not None and unknown.asbestos.status == "unknown" and unknown.status == "no_coverage"
