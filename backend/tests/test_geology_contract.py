"""Kontrakt geologii PIG-PIB (#320): zamrożone rzeczywiste odpowiedzi, niezależny pomiar Shapely i wstrzykiwanie awarii."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from shapely import from_wkt
from shapely.geometry import Point, Polygon

from app.core.data_sources import get_catalog
from app.modules.analysis.application.geology import analyze_geology
from app.modules.analysis.infrastructure.geology import GeologyRestSource
from app.modules.imports.composition import OgcContractError, OgcTransportError
from app.shared.provenance import Provenance

FIXTURES = Path(__file__).parent / "fixtures" / "source_contracts" / "pig_geology"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
RADIUS = MANIFEST["radius_m"]
EMPTY = json.dumps({"features": []}).encode()
FILES = {"geology_conditions": "conditions.json", "geology_cbdh": "cbdh.json", "geology_cbdg": "cbdg.json"}


@dataclass
class _Http:
    content: bytes
    source: Provenance


class FakeGeology:
    """Podstawia zamrożone odpowiedzi per rola zasobu; ``overrides`` i ``errors`` wstrzykują awarie."""

    def __init__(self, case: str, *, overrides: dict[str, bytes] | None = None, errors: dict[str, Exception] | None = None) -> None:
        self.dir = FIXTURES / case
        self.overrides = overrides or {}
        self.errors = errors or {}
        self.calls: list[tuple[str, dict[str, str]]] = []

    def fetch_resource(self, url: str, *, params: dict[str, str] | None = None, operation: str = "HTTP", **_: object) -> _Http:
        role = operation.rsplit(":", 1)[-1]
        self.calls.append((role, dict(params or {})))
        if role in self.errors:
            raise self.errors[role]
        content = self.overrides.get(role) or (self.dir / FILES[role]).read_bytes()
        return _Http(content, Provenance(source_id="pig_geology_rest", content_hash="0" * 64))


def _source(fake: FakeGeology) -> GeologyRestSource:
    return GeologyRestSource(get_catalog().get("pig_geology_rest"), fake)  # type: ignore[arg-type]


def _run(case: str, fake: FakeGeology | None = None):  # type: ignore[no-untyped-def]
    fake = fake or FakeGeology(case)
    return analyze_geology(_source(fake), MANIFEST["cases"][case]["parcel_wkt"], radius_m=RADIUS, candidate_limit=100)


def _raw(case: str, name: str) -> dict:
    return json.loads((FIXTURES / case / name).read_text(encoding="utf-8"))


def _independent_object_distances(case: str) -> dict[str, float]:
    """Odległości liczone wprost z surowych punktów zamrożonych odpowiedzi (bez kodu adaptera)."""
    parcel = from_wkt(MANIFEST["cases"][case]["parcel_wkt"])
    out: dict[str, float] = {}
    for name, key in (("cbdh.json", "ID"), ("cbdg.json", "ID_CBDG")):
        for feature in _raw(case, name)["features"]:
            distance = float(parcel.distance(Point(feature["geometry"]["x"], feature["geometry"]["y"])))
            if distance <= RADIUS:
                out[f"{name}:{int(feature['attributes'][key])}"] = distance
    return out


def test_gora_kalwaria_conditions_and_nearby_objects_match_independent_measurement() -> None:
    case = "gora_kalwaria_23_8"
    outcome = _run(case)
    assert outcome.status == "available" and outcome.reason_code is None
    assert outcome.conditions_status == "available" and len(outcome.conditions) == 1
    hit = outcome.conditions[0]
    assert hit.polygon.series == "18" and "glin zwałowych" in (hit.polygon.area_description or "")
    assert (hit.polygon.conditions or "").startswith("Warunki budowlane dobre")
    assert hit.polygon.scale == "1:300 000" and hit.polygon.year == 1955 and hit.polygon.sheet_name == "Radom"
    parcel = from_wkt(MANIFEST["cases"][case]["parcel_wkt"])
    rings = _raw(case, "conditions.json")["features"][0]["geometry"]["rings"]
    expected_overlap = parcel.intersection(Polygon(rings[0]).buffer(0)).area
    assert hit.overlap_sqm == pytest.approx(expected_overlap, rel=1e-6)
    assert outcome.conditions_covered_pct == pytest.approx(100.0, abs=0.01)
    expected = _independent_object_distances(case)
    assert expected, "przypadek kontrolny musi mieć obiekt w promieniu"
    assert len(outcome.objects) == len(expected)
    assert outcome.objects[0].distance_m == pytest.approx(min(expected.values()), abs=1e-6)
    assert outcome.objects_summary is not None and outcome.objects_summary.hydro_count >= 1
    assert outcome.objects_summary.nearest_hydro_distance_m is not None


def test_issue_values_for_23_8_are_documented_discrepancy_not_reproduced() -> None:
    """AC #320: OnGeo podaje „dostateczne lub złe” i wodę 5–10 m p.p.t. (skala 1:50 000); źródło 1:300 000 mówi „dobre”.

    Test utrwala rozbieżność: sekcja nie udaje wartości, których publiczne źródło nie ma (brak głębokości zwierciadła).
    """
    outcome = _run("gora_kalwaria_23_8")
    text = (outcome.conditions[0].polygon.conditions or "").casefold()
    assert "dobre" in text and "dostateczne" not in text
    assert all(item.obj.depth_m is None or item.obj.depth_m > 20 for item in outcome.objects)  # głębokość obiektu, nie zwierciadła


def test_mogilany_conditions_without_nearby_objects_is_available_with_no_match_objects() -> None:
    outcome = _run("mogilany_151_6")
    assert outcome.status == "available" and outcome.conditions_status == "available"
    assert outcome.objects_status == "no_match" and outcome.objects == ()
    assert outcome.objects_summary is not None and outcome.objects_summary.nearest_hydro_distance_m is None  # null, nie 0
    assert outcome.objects_summary.hydro_count == 0


def test_lodz_has_both_object_kinds_sorted_by_distance() -> None:
    case = "lodz_38_25"
    outcome = _run(case)
    kinds = {item.obj.kind for item in outcome.objects}
    assert kinds == {"hydro_object", "borehole"}
    distances = [item.distance_m for item in outcome.objects]
    assert distances == sorted(distances)
    expected = _independent_object_distances(case)
    assert len(outcome.objects) == len(expected)
    assert all(d <= RADIUS for d in distances)


def test_request_filters_use_envelope_in_epsg_2180() -> None:
    fake = FakeGeology("gora_kalwaria_23_8")
    _run("gora_kalwaria_23_8", fake)
    by_role = {role: params for role, params in fake.calls}
    assert set(by_role) == {"geology_conditions", "geology_cbdh", "geology_cbdg"}
    for params in by_role.values():
        assert params["inSR"] == "2180" and params["outSR"] == "2180" and params["geometryType"] == "esriGeometryEnvelope"
    # obiekty szukane w obwiedni powiększonej o promień, warunki — w obwiedni działki
    cond = [float(v) for v in by_role["geology_conditions"]["geometry"].split(",")]
    obj = [float(v) for v in by_role["geology_cbdh"]["geometry"].split(",")]
    assert obj[0] == pytest.approx(cond[0] - RADIUS, abs=0.02) and obj[3] == pytest.approx(cond[3] + RADIUS, abs=0.02)


def test_no_polygon_and_no_objects_is_no_coverage_not_good_conditions() -> None:
    fake = FakeGeology("mogilany_151_6", overrides={"geology_conditions": EMPTY})
    outcome = _run("mogilany_151_6", fake)
    assert outcome.status == "no_coverage" and outcome.reason_code == "GEOLOGY_CONDITIONS_NOT_MAPPED"
    assert outcome.conditions_status == "no_coverage" and outcome.conditions == () and outcome.conditions_covered_pct == 0.0


def test_no_polygon_but_objects_stays_available_and_flags_gap() -> None:
    fake = FakeGeology("gora_kalwaria_23_8", overrides={"geology_conditions": EMPTY})
    outcome = _run("gora_kalwaria_23_8", fake)
    assert outcome.status == "available" and outcome.reason_code == "GEOLOGY_CONDITIONS_NOT_MAPPED"
    assert outcome.conditions_status == "no_coverage" and outcome.objects


def test_polygon_covering_part_of_parcel_is_flagged_partial() -> None:
    case = "gora_kalwaria_23_8"
    raw = _raw(case, "conditions.json")
    parcel = from_wkt(MANIFEST["cases"][case]["parcel_wkt"])
    minx, miny, maxx, maxy = parcel.bounds
    half = [[minx - 50, miny - 50], [(minx + maxx) / 2, miny - 50], [(minx + maxx) / 2, maxy + 50], [minx - 50, maxy + 50], [minx - 50, miny - 50]]
    raw["features"][0]["geometry"]["rings"] = [list(reversed(half))]  # zewnętrzny pierścień ESRI = zgodny z ruchem wskazówek zegara
    outcome = _run(case, FakeGeology(case, overrides={"geology_conditions": json.dumps(raw).encode()}))
    assert outcome.status == "available" and outcome.reason_code == "GEOLOGY_CONDITIONS_PARTIALLY_MAPPED"
    assert 0 < (outcome.conditions_covered_pct or 0) < 99.5 and outcome.warnings


@pytest.mark.parametrize(
    "error, reason",
    [
        (OgcTransportError("timeout po 30 s", source=Provenance(source_id="pig_geology_rest")), "GEOLOGY_SERVICE_TIMEOUT"),
        (OgcTransportError("HTTP 500", source=Provenance(source_id="pig_geology_rest")), "GEOLOGY_SERVICE_ERROR"),
        (OgcContractError("zła odpowiedź", source=Provenance(source_id="pig_geology_rest")), "GEOLOGY_CONTRACT_MISMATCH"),
    ],
)
def test_total_outage_is_unavailable_never_no_coverage(error: Exception, reason: str) -> None:
    case = "gora_kalwaria_23_8"
    outcome = _run(case, FakeGeology(case, errors={role: error for role in FILES}))
    assert outcome.status == "unavailable" and outcome.reason_code == reason
    assert not outcome.conditions and not outcome.objects and outcome.objects_summary is None and outcome.conditions_covered_pct is None


def test_objects_outage_keeps_conditions_and_marks_objects_unavailable() -> None:
    case = "gora_kalwaria_23_8"
    error = OgcTransportError("HTTP 503", source=Provenance(source_id="pig_geology_rest"))
    outcome = _run(case, FakeGeology(case, errors={"geology_cbdg": error}))
    assert outcome.status == "available" and outcome.reason_code == "GEOLOGY_SERVICE_ERROR"
    assert outcome.conditions_status == "available" and outcome.objects_status == "unavailable"
    assert outcome.objects == () and outcome.objects_summary is None  # brak danych to nie zero obiektów
    assert any("braku wody" in w for w in outcome.warnings)


def test_conditions_outage_with_empty_objects_is_unavailable_not_no_coverage() -> None:
    case = "mogilany_151_6"
    error = OgcTransportError("timeout", source=Provenance(source_id="pig_geology_rest"))
    outcome = _run(case, FakeGeology(case, errors={"geology_conditions": error}))
    assert outcome.status == "unavailable" and outcome.conditions_status == "unavailable" and outcome.objects_status == "no_match"


def test_truncated_objects_response_is_unavailable_part() -> None:
    case = "lodz_38_25"
    raw = _raw(case, "cbdh.json")
    raw["exceededTransferLimit"] = True
    outcome = _run(case, FakeGeology(case, overrides={"geology_cbdh": json.dumps(raw).encode()}))
    # Zamrożona odpowiedź na żądanie listy identyfikatorów nie ma ``objectIds``, więc stronicowanie nie rusza (test_geology_paging).
    assert outcome.objects_status == "unavailable" and outcome.objects_reason == "GEOLOGY_CONTRACT_MISMATCH"
    assert outcome.objects == ()  # nie pokazujemy połowy wyniku jako kompletnego


def test_schema_change_missing_attribute_is_contract_mismatch() -> None:
    case = "lodz_38_25"
    raw = _raw(case, "cbdg.json")
    del raw["features"][0]["attributes"]["GLEBOKOSC"]
    outcome = _run(case, FakeGeology(case, overrides={"geology_cbdg": json.dumps(raw).encode()}))
    assert outcome.objects_status == "unavailable" and outcome.objects_reason == "GEOLOGY_CONTRACT_MISMATCH"


def test_non_json_service_error_and_wrong_geometry_are_contract_mismatch() -> None:
    case = "lodz_38_25"
    bad_point = _raw(case, "cbdh.json")
    bad_point["features"][0]["geometry"] = {"rings": [[[0, 0]]]}
    for role, body in (
        ("geology_conditions", b"<html>nie json</html>"),
        ("geology_cbdh", json.dumps({"error": {"code": 499, "message": "Token Required"}}).encode()),
        ("geology_cbdg", json.dumps(bad_point).encode()),
    ):
        outcome = _run(case, FakeGeology(case, overrides={role: body}))
        parts = {"geology_conditions": outcome.conditions_reason, "geology_cbdh": outcome.objects_reason, "geology_cbdg": outcome.objects_reason}
        assert parts[role] == "GEOLOGY_CONTRACT_MISMATCH", role


def test_condition_without_geometry_is_contract_mismatch() -> None:
    case = "lodz_38_25"
    raw = _raw(case, "conditions.json")
    raw["features"][0].pop("geometry")
    outcome = _run(case, FakeGeology(case, overrides={"geology_conditions": json.dumps(raw).encode()}))
    assert outcome.conditions_status == "unavailable" and outcome.conditions_reason == "GEOLOGY_CONTRACT_MISMATCH"


def test_empty_parcel_geometry_and_missing_parcel() -> None:
    fake = FakeGeology("lodz_38_25")
    empty = analyze_geology(_source(fake), "POLYGON EMPTY", radius_m=RADIUS, candidate_limit=10)
    assert empty.status == "unavailable" and fake.calls == []
    unknown = analyze_geology(_source(fake), None, radius_m=RADIUS, candidate_limit=10)
    assert unknown.status == "unknown"


def test_no_port_is_unavailable_not_no_coverage() -> None:
    outcome = analyze_geology(None, "POLYGON((0 0,1 0,1 1,0 0))", radius_m=200.0, candidate_limit=10)
    assert outcome.status == "unavailable" and outcome.reason_code == "GEOLOGY_SOURCE_NOT_RUNNABLE"


def test_unexpected_exception_is_unknown() -> None:
    class Boom:
        source_url = "https://example.invalid"

        def fetch(self, parcel_wkt: str, radius_m: float):  # type: ignore[no-untyped-def]
            raise RuntimeError("boom")

    outcome = analyze_geology(Boom(), MANIFEST["cases"]["lodz_38_25"]["parcel_wkt"], radius_m=RADIUS, candidate_limit=10)  # type: ignore[arg-type]
    assert outcome.status == "unknown"


def test_candidate_limit_truncates_nearest_first() -> None:
    case = "lodz_38_25"
    full = _run(case)
    limited = analyze_geology(_source(FakeGeology(case)), MANIFEST["cases"][case]["parcel_wkt"], radius_m=RADIUS, candidate_limit=2)
    assert limited.objects_truncated and len(limited.objects) == 2
    assert [i.obj.object_id for i in limited.objects] == [i.obj.object_id for i in full.objects[:2]]
    assert limited.objects_summary is not None and limited.objects_summary.hydro_count + limited.objects_summary.borehole_count == len(full.objects)


def test_catalog_entry_is_runnable_with_confirmed_contract_and_owner_decided_redistribution() -> None:
    entry = get_catalog().get("pig_geology_rest")
    assert entry.contract_confirmed and entry.status == "production"
    assert entry.redistribution == "allowed" and entry.last_manual_verification is not None
    assert entry.redistribution_owner_confirmed is False and entry.redistribution_decision is not None
    assert {r.role for r in entry.resources} == set(FILES)
