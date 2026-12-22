"""Osuwiska (#315): mapowanie na sekcję API, zapis snapshotu, brak fałszywego „braku osuwisk” i raport."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.schemas.landslides import LandslidesResult
from app.services.landslides import (
    build_landslides,
    disabled_landslides,
    failed_landslides,
    landslides_from_snapshot,
    landslides_sources,
    landslides_warnings,
)
from app.services.report_sections.landslides import _landslides_context, _landslides_finding, _landslides_limitations
from tests.test_landslides_contract import FakeSopo, _run

EMPTY = b'{"results": []}'


def _result(case: str = "gora_kalwaria_23_8") -> LandslidesResult:
    return build_landslides(_run(case))


def test_mapping_keeps_facts_geometry_and_snapshot_roundtrip() -> None:
    section = _result()
    assert section.status == "available" and section.summary is not None and len(section.items) == 8
    assert all(item.geometry_geojson for item in section.items)
    assert section.source is not None and section.source.source_id == "sopo_rest" and section.source.manual_review_required
    assert landslides_from_snapshot(json.loads(section.model_dump_json())) == section
    assert landslides_sources(section) == [section.source]
    assert all(w.code.startswith("LANDSLIDES_") for w in landslides_warnings(section))


def test_missing_states_are_never_a_clean_negative() -> None:
    legacy = landslides_from_snapshot(None)
    assert legacy.status == "unknown" and legacy.summary is None and not legacy.items
    for section in (disabled_landslides(), failed_landslides("RuntimeError")):
        assert section.status == "unavailable" and section.reason_code and section.summary is None
    text, basis = _landslides_finding(legacy)
    assert "Brak danych nie oznacza braku osuwiska" in text and basis is None


def test_no_match_in_register_and_no_coverage_are_distinct() -> None:
    overrides = {"identify_13.json": EMPTY, "identify_12.json": EMPTY}
    in_register = build_landslides(_run("gora_kalwaria_23_8", FakeSopo("gora_kalwaria_23_8", overrides=overrides)))
    assert in_register.status == "no_match" and not in_register.items and (in_register.summary is None or in_register.summary.count == 0)
    other = {**overrides, "stan.json": b'{"features": []}'}
    outside = build_landslides(_run("gora_kalwaria_23_8", FakeSopo("gora_kalwaria_23_8", overrides=other)))
    assert outside.status == "no_coverage" and outside.reason_code != in_register.reason_code


def test_validator_rejects_values_without_available_status() -> None:
    data = json.loads(_result().model_dump_json())
    data["status"] = "no_match"
    with pytest.raises(ValidationError):
        LandslidesResult.model_validate(data)


def test_report_context_and_limitations_state_scale() -> None:
    section = _result()
    context = _landslides_context(section)
    assert context["status"] == "available" and context["summary"]["count"] == 8
    text, basis = _landslides_finding(section)
    assert "najbliższa strefa" in text and basis == "computed"
    assert context["summary"]["nearest"] == "ok. 30\xa0m" and context["summary"]["nearest_active"] == "ok. 70\xa0m"
    assert all("overlap" not in row for row in context["listed"])
    assert "1:10 000" in " ".join(str(item) for item in _landslides_limitations(section))


def test_scale_disclaimer_gives_the_reason_for_the_tolerance_band() -> None:
    section = _result()
    for note in (section.interpretation_note, " ".join(_landslides_limitations(section))):
        assert "EGiB" in note and "±10 m" in note and "1:10 000" in note
    assert "Przecięcie" not in " ".join(_landslides_context(section)["listed"][0])
    assert "intersection_area_sqm" not in LandslidesResult.model_json_schema()["$defs"]["LandslideItem"]["properties"]
    assert "intersection_pct" not in LandslidesResult.model_json_schema()["$defs"]["LandslideItem"]["properties"]


def _legacy_1_0_snapshot() -> dict[str, object]:
    """Zapis sprzed kontraktu 1.1: dokładne odległości, relacje intersects/touches/disjoint, pole i udział przecięcia."""
    data = json.loads(_result().model_dump_json())
    data["schema_version"] = "1.0"
    items = data["items"]
    exact = [0.0, 0.0, 7.4, 32.5, 71.05, 95.5, 120.2, 301.7]
    relation = ["intersects", "touches", "disjoint", "disjoint", "disjoint", "disjoint", "disjoint", "disjoint"]
    for item, distance, rel in zip(items, exact, relation, strict=True):
        item["distance_m"] = distance
        item["relation"] = rel
        item["intersection_area_sqm"] = 123.456 if rel == "intersects" else None
        item["intersection_pct"] = 12.3456 if rel == "intersects" else None
        item["geometry_geojson"]["properties"]["distance_m"] = distance
    summary = data["summary"]
    summary.pop("within_or_near_count")
    summary.update(intersecting_count=2, nearest_distance_m=0.0, nearest_active_distance_m=0.0, nearest_threatened_distance_m=None)
    return data


def test_old_1_0_snapshot_still_loads_and_drops_area_percent_and_exact_distances() -> None:
    legacy = _legacy_1_0_snapshot()
    section = landslides_from_snapshot(legacy)
    assert section.schema_version == "1.1" and section.status == "available"
    assert [i.relation for i in section.items] == ["within_or_near"] * 3 + ["outside"] * 5
    # w pasie ±10 m: brak odległości (null, nie 0); dalej: zaokrąglenie do 10 m
    assert [i.distance_m for i in section.items] == [None, None, None, 30.0, 70.0, 100.0, 120.0, 300.0]
    dumped = json.loads(section.model_dump_json())
    assert all("intersection_area_sqm" not in i and "intersection_pct" not in i for i in dumped["items"])
    assert "intersecting_count" not in dumped["summary"]
    assert section.summary is not None and section.summary.within_or_near_count == 3
    assert section.summary.nearest_distance_m is None and section.summary.nearest_active_distance_m is None
    assert section.items[0].geometry_geojson["properties"]["distance_m"] is None  # type: ignore[index]
    assert any("1.0" in warning for warning in section.warnings)
    assert "±10 m" in section.interpretation_note
    # po migracji zapis jest już kontraktem 1.1 i ponowny odczyt jest identyczny
    assert landslides_from_snapshot(json.loads(section.model_dump_json())) == section


def test_old_1_0_snapshot_without_summary_or_with_odd_values_never_crashes() -> None:
    legacy = _legacy_1_0_snapshot()
    legacy["items"][0]["distance_m"] = None  # type: ignore[index]
    legacy["items"][1]["relation"] = "intersects"  # type: ignore[index]
    assert landslides_from_snapshot(legacy).items[0].distance_m is None
    no_match = {"schema_version": "1.0", "status": "no_match", "reason_code": "NO_LANDSLIDE_FEATURES_IN_RADIUS", "items": [],
                "summary": {"count": 0, "activity_zone_count": 0, "continuous_count": 0, "periodic_count": 0, "inactive_count": 0,
                            "threatened_area_count": 0, "intersecting_count": 0, "nearest_distance_m": None,
                            "nearest_active_distance_m": None, "nearest_threatened_distance_m": None},
                "source": json.loads(_result().model_dump_json())["source"]}
    migrated = landslides_from_snapshot(no_match)
    assert migrated.status == "no_match" and migrated.summary is not None and migrated.summary.within_or_near_count == 0
    assert landslides_from_snapshot({"status": "unavailable", "reason_code": "SOPO_SERVICE_ERROR",
                                     "source": no_match["source"]}).status == "unavailable"


# --- Tor od końca do końca: API -> zapis -> odczyt -> PDF -> pakiet audytowy (decyzja 2026-12-21: redystrybucja SOPO dopuszczona) ---


def test_landslides_survive_api_pdf_and_audit_zip_with_layer_and_attribution(monkeypatch: pytest.MonkeyPatch) -> None:
    from uuid import uuid4

    import httpx
    import respx

    from app.core.settings import settings
    from app.db.session import SessionLocal
    from app.models.analysis import Analysis
    from tests import test_terrain_e2e as base
    from tests.test_bdot_context_e2e import _links, _members
    from tests.test_terrain_e2e import _PREFIX, _pdf_text, _reread, client

    outcome = _run("gora_kalwaria_23_8")
    monkeypatch.setattr(settings, "landslides_enabled", True)
    monkeypatch.setattr("app.services.optional_contexts.analyze_landslides_section", lambda *a, **k: outcome)
    identifier = f"{_PREFIX}LS_{uuid4().hex[:6]}"
    wkt = "POLYGON ((637000 486000, 637100 486000, 637100 486100, 637000 486100, 637000 486000))"
    patches = base._patches(identifier, wkt, base._no_mpzp(), None)
    for item in patches:
        item.start()
    try:
        with respx.mock(assert_all_called=False) as router:
            router.get(settings.nmt_base_url).mock(return_value=httpx.Response(200, text=base._nmt("nmt_getminmaxbypolygon.txt")))
            response = client.post("/analyze?wait=true", json={"method": "parcel_id", "parcel_identifier": identifier})
    finally:
        for item in reversed(patches):
            item.stop()
    assert response.status_code == 200
    body = response.json()
    section = body["landslides"]
    assert section["schema_version"] == "1.1" and section["status"] == "available"
    assert all("intersection_area_sqm" not in i and "intersection_pct" not in i for i in section["items"])
    assert {i["relation"] for i in section["items"]} == {"outside"} and section["summary"]["nearest_distance_m"] == 30.0
    analysis_id = body["analysis_id"]
    with SessionLocal() as db:
        saved = db.get(Analysis, analysis_id)
        assert saved.optional_contexts["landslides"] == section
        assert "+landslides-v1.1" in saved.result_contract_version
    assert _reread(analysis_id)["landslides"] == section

    links = _links(analysis_id)
    text_ = " ".join(_pdf_text(client.get(links["report_url"]).content).split())
    assert "Tabela 5.5." in text_ and "Tabela 5.6." in text_ and "pasie niepewności mapy" in text_

    package = client.get(links["audit_package_url"]).content
    members = _members(package)
    assert "layers/landslides.geojson" in members  # redystrybucja sopo_rest: allowed (praca niekomercyjna)
    manifest = json.loads(members["manifest.json"])
    assert not any(item["name"] == "layers/landslides.geojson" for item in manifest["omitted_artifacts"])
    layer = json.loads(members["layers/landslides.geojson"])
    assert layer["features"] and all(
        f["properties"]["relation"] == "outside" and f["properties"]["distance_m"] % 10 == 0 for f in layer["features"]
    )
    sources = {s["source_id"]: s for s in json.loads(members["sources.json"])["sources"] if s["source_id"]}
    assert sources["sopo_rest"]["redistribution"] == "allowed"
    assert sources["sopo_rest"]["catalog"]["redistribution_decision"]["basis"] == "project_owner_decision"
    readme = members["README.md"].decode("utf-8")
    assert "geoportal.pgi.gov.pl/SOPO/cytowanie" in readme and "użycia niekomercyjnego" in readme
