"""Kontrakt SOPO (#315): zamrożone rzeczywiste odpowiedzi, niezależny pomiar Shapely i wstrzykiwanie awarii."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from shapely import from_wkt
from shapely.geometry import Polygon

from app.core.data_sources import get_catalog
from app.modules.analysis.application.landslides import analyze_landslides
from app.modules.analysis.infrastructure.landslides import SopoArcGisSource
from app.modules.imports.composition import OgcTransportError
from app.shared.provenance import Provenance

FIXTURES = Path(__file__).parent / "fixtures" / "source_contracts" / "sopo"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
RADIUS = MANIFEST["radius_m"]


@dataclass
class _Http:
    content: bytes
    source: Provenance


class FakeSopo:
    def __init__(self, case: str, *, overrides: dict[str, bytes] | None = None, error: Exception | None = None) -> None:
        self.dir = FIXTURES / case
        self.overrides = overrides or {}
        self.error = error
        self.calls: list[str] = []

    def fetch_resource(self, url: str, *, params: dict[str, str] | None = None, operation: str = "HTTP", **_: object) -> _Http:
        self.calls.append(operation)
        if self.error is not None:
            raise self.error
        key = "stan.json" if "sopo_stan" in url else f"identify_{operation.rsplit(':', 1)[-1]}.json"
        content = self.overrides.get(key) or (self.dir / key).read_bytes()
        return _Http(content, Provenance(source_id="sopo_rest", content_hash="0" * 64))


def _source(fake: FakeSopo) -> SopoArcGisSource:
    return SopoArcGisSource(get_catalog().get("sopo_rest"), fake)  # type: ignore[arg-type]


def _run(case: str, fake: FakeSopo | None = None):  # type: ignore[no-untyped-def]
    fake = fake or FakeSopo(case)
    return analyze_landslides(_source(fake), MANIFEST["cases"][case]["parcel_wkt"], radius_m=RADIUS, candidate_limit=200)


def _independent_distances(case: str) -> dict[tuple[str, str], float]:
    """Odległości liczone wprost z surowych pierścieni zamrożonej odpowiedzi (bez kodu adaptera)."""
    parcel = from_wkt(MANIFEST["cases"][case]["parcel_wkt"])
    raw = json.loads((FIXTURES / case / "identify_13.json").read_text(encoding="utf-8"))
    out: dict[tuple[str, str], float] = {}
    for item in raw["results"]:
        outer = Polygon(item["geometry"]["rings"][0]).buffer(0)
        out[(item["attributes"]["Numer osuwiska"], item["attributes"]["Stopień aktywności"])] = float(parcel.distance(outer))
    return out


def test_gora_kalwaria_zones_match_independent_measurement_and_ongeo_range() -> None:
    outcome = _run("gora_kalwaria_23_8")
    assert outcome.status == "available" and outcome.parcel_in_register and outcome.search_area_within_coverage
    expected = _independent_distances("gora_kalwaria_23_8")
    assert len(outcome.items) == len(expected) == 8
    nearest = outcome.items[0]
    assert nearest.distance_m == pytest.approx(min(expected.values()), abs=1e-6)
    assert outcome.summary is not None
    assert 32.0 <= outcome.summary.nearest_distance_m <= 33.0  # OnGeo: strefy w 33–71 m
    assert outcome.summary.nearest_active_distance_m == pytest.approx(71.05, abs=0.05)
    assert outcome.summary.periodic_count == 2 and outcome.summary.inactive_count == 6 and outcome.summary.continuous_count == 0
    assert all(item.relation == "disjoint" for item in outcome.items)


def test_mogilany_parcel_intersects_active_zone_with_area() -> None:
    outcome = _run("mogilany_151_6")
    assert outcome.status == "available"
    hits = [i for i in outcome.items if i.relation == "intersects"]
    assert hits and any(i.activity_class == "continuous" for i in hits)
    assert all(i.distance_m == 0 and i.intersection_area_sqm and i.intersection_pct for i in hits)
    assert outcome.summary is not None and outcome.summary.intersecting_count == len(hits)


def test_empty_identify_in_mapped_commune_is_no_match_not_available() -> None:
    empty = json.dumps({"results": []}).encode()
    fake = FakeSopo("gora_kalwaria_23_8", overrides={"identify_13.json": empty, "identify_12.json": empty})
    outcome = _run("gora_kalwaria_23_8", fake)
    assert outcome.status == "no_match" and outcome.items == () and outcome.summary is not None
    assert outcome.summary.nearest_distance_m is None  # null, nie 0


def test_commune_outside_register_without_features_is_no_coverage() -> None:
    empty_identify = json.dumps({"results": []}).encode()
    empty_stan = json.dumps({"features": []}).encode()
    fake = FakeSopo(
        "gora_kalwaria_23_8", overrides={"identify_13.json": empty_identify, "identify_12.json": empty_identify, "stan.json": empty_stan}
    )
    outcome = _run("gora_kalwaria_23_8", fake)
    assert outcome.status == "no_coverage" and outcome.reason_code == "SOPO_COMMUNE_NOT_MAPPED"
    assert outcome.summary is None


def test_features_outside_register_stay_available_but_flag_unconfirmed_coverage() -> None:
    fake = FakeSopo("gora_kalwaria_23_8", overrides={"stan.json": json.dumps({"features": []}).encode()})
    outcome = _run("gora_kalwaria_23_8", fake)
    assert outcome.status == "available" and outcome.parcel_in_register is False
    assert outcome.reason_code == "SOPO_COMMUNE_NOT_LISTED" and outcome.warnings


@pytest.mark.parametrize(
    "error, reason",
    [
        (OgcTransportError("timeout po 30 s", source=Provenance(source_id="sopo_rest")), "SOPO_SERVICE_TIMEOUT"),
        (OgcTransportError("HTTP 500", source=Provenance(source_id="sopo_rest")), "SOPO_SERVICE_ERROR"),
    ],
)
def test_transport_failures_are_unavailable_never_no_match(error: Exception, reason: str) -> None:
    outcome = _run("gora_kalwaria_23_8", FakeSopo("gora_kalwaria_23_8", error=error))
    assert outcome.status == "unavailable" and outcome.reason_code == reason and not outcome.items


def test_truncated_response_is_unavailable() -> None:
    raw = json.loads((FIXTURES / "gora_kalwaria_23_8" / "identify_13.json").read_text(encoding="utf-8"))
    raw["exceededTransferLimit"] = True
    outcome = _run("gora_kalwaria_23_8", FakeSopo("gora_kalwaria_23_8", overrides={"identify_13.json": json.dumps(raw).encode()}))
    assert outcome.status == "unavailable" and outcome.reason_code == "SOPO_RESPONSE_TRUNCATED"


def test_schema_change_unknown_activity_label_is_unavailable() -> None:
    raw = json.loads((FIXTURES / "gora_kalwaria_23_8" / "identify_13.json").read_text(encoding="utf-8"))
    raw["results"][0]["attributes"]["Stopień aktywności"] = "zupełnie nowa klasa"
    outcome = _run("gora_kalwaria_23_8", FakeSopo("gora_kalwaria_23_8", overrides={"identify_13.json": json.dumps(raw).encode()}))
    assert outcome.status == "unavailable" and outcome.reason_code == "SOPO_CONTRACT_MISMATCH"


def test_non_json_and_service_error_body_are_contract_mismatch() -> None:
    for body in (b"<html>nie json</html>", json.dumps({"error": {"code": 400}}).encode()):
        outcome = _run("gora_kalwaria_23_8", FakeSopo("gora_kalwaria_23_8", overrides={"stan.json": body}))
        assert outcome.status == "unavailable" and outcome.reason_code == "SOPO_CONTRACT_MISMATCH"


def test_no_port_is_unavailable_not_no_match() -> None:
    outcome = analyze_landslides(None, "POLYGON((0 0,1 0,1 1,0 0))", radius_m=500.0, candidate_limit=10)
    assert outcome.status == "unavailable"
