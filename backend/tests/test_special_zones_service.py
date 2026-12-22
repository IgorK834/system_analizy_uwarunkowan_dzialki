"""#322: zbiorczy status sekcji, walidator kontraktu, zapis sprzed sekcji i ostrzeżenia — bez bazy i sieci."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.analysis.application.special_zones import CemeteriesOutcome, analyze_cpk, analyze_spa
from app.modules.analysis.infrastructure.spa_register import JsonSpaRegister
from app.modules.imports.composition import OgcTransportError
from app.shared.provenance import Provenance
from app.schemas.special_zones import SpecialZonesResult
from app.services.special_zones import (
    build_special_zones,
    disabled_special_zones,
    failed_special_zones,
    special_zones_from_snapshot,
    special_zones_sources,
    special_zones_warnings,
)
from tests.special_zones_support import case_wkt, cpk_source

CPK_HIT = analyze_cpk(*[cpk_source("baranow_zaby_83")[0], case_wkt("baranow_zaby_83")], radius_m=500.0, candidate_limit=50)
CPK_NONE = analyze_cpk(*[cpk_source("gora_kalwaria_23_8")[0], case_wkt("gora_kalwaria_23_8")], radius_m=500.0, candidate_limit=50)
SPA_HIT = analyze_spa(JsonSpaRegister(), "121011")
SPA_NONE = analyze_spa(JsonSpaRegister(), "141801")


def cemeteries(status: str, reason: str | None) -> CemeteriesOutcome:
    return CemeteriesOutcome(status, reason, radius_m=300.0)


def test_aggregate_priority_available_then_unavailable_then_no_match_then_no_coverage() -> None:
    hit = build_special_zones(CPK_HIT, cemeteries("no_coverage", "SPECIAL_ZONES_CEMETERIES_NO_BDOT_RELEASE"), SPA_NONE)
    assert hit.status == "available" and hit.reason_code is None
    broken = build_special_zones(CPK_NONE, cemeteries("unavailable", "QUERY_TIMEOUT"), SPA_NONE)
    assert broken.status == "unavailable" and broken.reason_code == "QUERY_TIMEOUT"  # awaria ma pierwszeństwo przed „sprawdzono, brak”
    clean = build_special_zones(CPK_NONE, cemeteries("no_match", "SPECIAL_ZONES_NO_FEATURES_IN_RADIUS"), SPA_NONE)
    assert clean.status == "no_match" and clean.reason_code is not None
    nothing = build_special_zones(
        analyze_cpk(None, None, radius_m=500.0, candidate_limit=50), cemeteries("no_coverage", "SPECIAL_ZONES_CEMETERIES_NO_BDOT_RELEASE"),
        analyze_spa(JsonSpaRegister(), None),
    )
    assert nothing.status in {"unavailable", "no_coverage", "unknown"} and nothing.status != "no_match"
    assert hit.closed_areas is not None and hit.closed_areas.status == "no_coverage"  # tereny zamknięte nigdy nie bywają sprawdzone


def test_available_spa_is_a_commune_fact_and_never_a_location_in_a_zone() -> None:
    section = build_special_zones(CPK_NONE, cemeteries("no_match", None), SPA_HIT)
    assert section.status == "available" and section.spa is not None and section.spa.zones_located is False
    assert {item.name for item in section.spa.items} == {"Muszyna", "Złockie", "Żegiestów-Zdrój"}
    assert "nie granice stref A, B i C" in " ".join(section.spa.warnings)


def test_missing_sections_are_explicit_and_not_a_negative_result() -> None:
    disabled, failed = disabled_special_zones(), failed_special_zones("RuntimeError")
    assert (disabled.status, disabled.reason_code) == ("unavailable", "FEATURE_DISABLED") and disabled.cpk is None
    assert failed.status == "unavailable" and "RuntimeError" in failed.warnings[0]
    legacy = special_zones_from_snapshot(None)
    assert legacy.status == "unknown" and legacy.closed_areas is None and legacy.warnings


def test_snapshot_round_trip_is_lossless() -> None:
    section = build_special_zones(CPK_HIT, cemeteries("no_match", None), SPA_NONE)
    assert special_zones_from_snapshot(section.model_dump(mode="json")) == section


def test_validator_rejects_lists_without_available_and_available_without_facts() -> None:
    section = build_special_zones(CPK_HIT, cemeteries("no_match", None), SPA_NONE).model_dump(mode="json")
    broken = {**section, "cpk": {**section["cpk"], "status": "unavailable", "reason_code": "X"}}
    with pytest.raises(ValidationError):
        SpecialZonesResult.model_validate(broken)
    empty = {**section, "cpk": {**section["cpk"], "items": []}}
    with pytest.raises(ValidationError):
        SpecialZonesResult.model_validate(empty)
    closed = {**section, "closed_areas": {**section["closed_areas"], "status": "available"}}
    with pytest.raises(ValidationError):
        SpecialZonesResult.model_validate(closed)
    no_reason = {**section, "status": "unavailable", "reason_code": None}
    with pytest.raises(ValidationError):
        SpecialZonesResult.model_validate(no_reason)


def test_distance_never_below_ten_metres_in_the_contract() -> None:
    section = build_special_zones(CPK_HIT, cemeteries("no_match", None), SPA_NONE).model_dump(mode="json")
    section["cpk"]["items"][0]["distance_m"] = 0.0
    with pytest.raises(ValidationError):
        SpecialZonesResult.model_validate(section)


def test_warnings_and_sources_skip_the_closed_areas_pseudo_source() -> None:
    section = build_special_zones(CPK_HIT, cemeteries("unavailable", "QUERY_TIMEOUT"), SPA_NONE)
    sources = special_zones_sources(section)
    assert {source.source_id for source in sources} >= {"cpk_wfs"} and "closed_areas_geoportal" not in {s.source_id for s in sources}
    codes = {w.code for w in special_zones_warnings(section)}
    assert "SPECIAL_ZONES_CLOSED_AREAS_SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE" in codes or any(c.startswith("SPECIAL_ZONES_CLOSED_AREAS") for c in codes)
    assert special_zones_sources(None) == [] and special_zones_warnings(None) == []


def test_report_context_shows_the_kind_of_a_failed_cpk_layer_never_the_technical_layer_name() -> None:
    from app.services.report_sections.special_zones import _layer_kind_label, _special_zones_context

    assert _layer_kind_label("Plany_Rezerwacji_Terenu") != "Plany_Rezerwacji_Terenu" and "_" not in _layer_kind_label("Zakazy_inwestycyjne_sz")
    failure = OgcTransportError("HTTP 503", source=Provenance(source_id="cpk_wfs"))
    source, _ = cpk_source("baranow_zaby_83", {"Plany_Rezerwacji_Terenu": failure})
    partial = analyze_cpk(source, case_wkt("baranow_zaby_83"), radius_m=500.0, candidate_limit=50)
    section = build_special_zones(partial, cemeteries("no_match", None), SPA_NONE)
    context = _special_zones_context(section)
    assert context["cpk_failed_layers"] and all("_" not in item for item in context["cpk_failed_layers"])
