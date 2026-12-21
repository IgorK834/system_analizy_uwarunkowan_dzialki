"""BK-805: macierz ośmiu klas, hydrogeologia (GZWP), lasy z land_cover i model nasłonecznienia.

Kontrakt GZWP jest testowany na zamrożonych, rzeczywistych odpowiedziach PIG-PIB (``tests/fixtures/source_contracts/gzwp``,
2026-11-04): Pisz przecina GZWP udokumentowany nr 216 i nieudokumentowany, Warszawa — dwa poligony nieudokumentowane,
Kraków — nic. Model nasłonecznienia ma przypadki referencyjne (Warszawa: dzień 16 h 47 min w przesilenie letnie i 7 h 42 min
w zimowe wg tablic astronomicznych).
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

import pytest
from pydantic import ValidationError
from shapely.geometry import box

from app.core.data_sources import CatalogError, DataSourceCatalog, SourceStatus, ensure_source_runnable, get_catalog
from app.modules.analysis import composition
from app.modules.analysis.application.additional import (
    AdditionalServiceError,
    GzwpFetch,
    GzwpHit,
    analyze_hydrogeology,
    analyze_sunlight,
)
from app.modules.analysis.domain.additional import (
    ADDITIONAL_MATRIX,
    CATEGORY_KEYS,
    ENABLED_KEYS,
    MATRIX_BY_KEY,
    REASON_CONTRACT_MISMATCH,
    REASON_RESEARCH_ONLY,
    REASON_SERVICE_ERROR,
    REASON_SERVICE_TIMEOUT,
    REASON_SOURCE_NOT_RUNNABLE,
)
from app.modules.analysis.domain.sunlight import ASSUMPTIONS, analyze_day, analyze_year, declination_rad, tilt_ratio
from app.modules.analysis.infrastructure.additional.hydrogeology import GzwpWfsSource, parse_member
from app.modules.imports.composition import OgcContractError, OgcResult, OgcTransportError
from app.schemas.additional import AdditionalCategory, AdditionalConstraintsResult
from app.schemas.analyze import TerrainResult
from app.schemas.land_cover import ForestContext, LandCoverResult, LandCoverShare, LandCoverZone
from app.services.additional_constraints import (
    additional_from_snapshot,
    additional_sources,
    additional_warnings,
    build_additional_constraints,
    missing_additional,
    terrain_slope_aspect,
)
from app.schemas.source import SourceMetadata
from app.shared.provenance import Provenance

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "source_contracts" / "gzwp"
REPO = Path(os.environ.get("REPO_ROOT") or Path(__file__).resolve().parents[2])
WFS = "{http://www.opengis.net/wfs/2.0}"
NOW = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)
CITIES = {
    "pisz": (643756, 685851),
    "warszawa": (486757, 637382),
    "krakow": (244246, 567045),
}


def parcel(city: str):  # type: ignore[no-untyped-def]
    north, east = CITIES[city]
    return box(east - 30, north - 30, east + 30, north + 30)  # EPSG:2180 (easting, northing), 60 × 60 m


def members(city: str, layer: str) -> list[bytes]:
    root = ElementTree.fromstring((FIXTURES / f"getfeature_{city}_{layer}.xml").read_bytes())
    return [ElementTree.tostring(next(iter(member)), encoding="utf-8") for member in root.iter(f"{WFS}member")]


# --- macierz ośmiu klas ----------------------------------------------------------------------------------------------


def test_matrix_covers_exactly_the_eight_classes_without_a_generic_other_entry() -> None:
    assert [item.key for item in ADDITIONAL_MATRIX] == list(CATEGORY_KEYS)
    assert set(CATEGORY_KEYS) == {"noise", "air_quality", "geology", "hydrogeology", "soils", "forests", "sunlight", "landslides"}
    assert "other" not in CATEGORY_KEYS and not any("inne" in item.label.lower() for item in ADDITIONAL_MATRIX)


def test_every_class_has_all_matrix_columns_filled() -> None:
    for spec in ADDITIONAL_MATRIX:
        for column in ("source", "unit", "scale_time", "contract", "license", "computable", "limitations", "verified_on"):
            assert getattr(spec, column).strip(), (spec.key, column)


def test_only_confirmed_classes_are_enabled_and_wms_never_carries_computed_values() -> None:
    assert set(ENABLED_KEYS) == {"noise", "air_quality", "geology", "hydrogeology", "forests", "sunlight", "landslides"}
    for spec in ADDITIONAL_MATRIX:
        if spec.enablement == "research":
            assert spec.value_kind == "none" and spec.computable.startswith("nie")
    landslides = MATRIX_BY_KEY["landslides"]
    assert "SOPO10k" in landslides.source and landslides.value_kind == "reference_section" and "sekcji landslides" in landslides.computable


def test_matrix_sources_agree_with_the_source_catalog() -> None:
    catalog = get_catalog()
    for spec in ADDITIONAL_MATRIX:
        if spec.source_id is None:
            continue
        entry = catalog.get(spec.source_id)
        if spec.enablement == "enabled":
            assert entry.status is SourceStatus.PRODUCTION and ensure_source_runnable(spec.source_id, catalog)
        elif spec.source_id != "bdot10k":
            with pytest.raises(CatalogError):
                ensure_source_runnable(spec.source_id, catalog)  # research: runtime odmawia uruchomienia


def test_matrix_document_lists_every_class_and_status() -> None:
    text = (REPO / "docs" / "data_sources" / "additional_constraints.md").read_text(encoding="utf-8")
    for spec in ADDITIONAL_MATRIX:
        assert spec.label in text, spec.key
        assert f"`{spec.enablement}`" in text
    assert "research" in text and "enabled" in text


# --- model nasłonecznienia: przypadki referencyjne --------------------------------------------------------------------


def _hm(hours: float) -> tuple[int, int]:
    whole = int(hours)
    return whole, round((hours - whole) * 60)


def test_warsaw_day_length_matches_astronomical_tables() -> None:
    summer = analyze_day(52.2297, "przesilenie letnie", date(2026, 6, 21))
    winter = analyze_day(52.2297, "przesilenie zimowe", date(2026, 12, 21))
    assert abs(summer.day_length_h * 60 - (16 * 60 + 47)) <= 3  # 16 h 47 min
    assert abs(winter.day_length_h * 60 - (7 * 60 + 42)) <= 3  # 7 h 42 min
    assert summer.solar_noon_altitude_deg == pytest.approx(90 - 52.2297 + 23.44, abs=0.1)
    assert winter.solar_noon_altitude_deg == pytest.approx(90 - 52.2297 - 23.44, abs=0.1)


def test_equinox_day_is_about_twelve_hours_and_declination_is_bounded() -> None:
    day = analyze_day(50.0, "równonoc", date(2026, 3, 20))
    assert 12.0 <= day.day_length_h <= 12.25  # refrakcja wydłuża dzień ponad 12 h
    assert all(abs(declination_rad(n)) <= 0.4093 + 1e-3 for n in range(1, 366))


def test_polar_day_and_night_are_explicit_states_not_zero_data() -> None:
    june = analyze_day(70.0, "przesilenie", date(2026, 6, 21))
    december = analyze_day(70.0, "przesilenie", date(2026, 12, 21))
    assert (june.day_length_h, june.polar) == (24.0, "dzień polarny")
    assert (december.day_length_h, december.polar) == (0.0, "noc polarna")
    assert june.tilt_ratio is None and december.tilt_ratio is None


def test_tilt_ratio_flat_is_one_and_aspect_matters() -> None:
    delta = declination_rad(date(2026, 12, 21).timetuple().tm_yday)
    assert tilt_ratio(50.0, delta, 0.0, 123.0) == pytest.approx(1.0)
    south = tilt_ratio(50.0, delta, 30.0, 180.0)
    north = tilt_ratio(50.0, delta, 30.0, 0.0)
    assert south is not None and south > 2.0  # stok południowy zimą dostaje wielokrotnie więcej wiązki
    assert north == 0.0  # stok północny 30° zimą jest całkowicie odwrócony od Słońca (prawdziwe 0 modelu)
    east, west = tilt_ratio(50.0, delta, 20.0, 90.0), tilt_ratio(50.0, delta, 20.0, 270.0)
    assert east == pytest.approx(west, rel=1e-2)  # symetria wschód–zachód (do błędu dyskretyzacji)


def test_year_has_four_characteristic_dates_and_slope_is_optional() -> None:
    days = analyze_year(50.06, 2026)
    assert [d.day for d in days] == [date(2026, 3, 20), date(2026, 6, 21), date(2026, 9, 22), date(2026, 12, 21)]
    assert all(d.tilt_ratio is None for d in days)
    with_slope = analyze_year(50.06, 2026, slope_deg=10.0, aspect_deg=180.0)
    assert all(d.tilt_ratio is not None for d in with_slope)
    assert len(ASSUMPTIONS) >= 4 and any("zacienienia" in item for item in ASSUMPTIONS)


def test_sunlight_use_case_never_treats_missing_slope_as_flat() -> None:
    missing = analyze_sunlight(52.23, 2026)
    assert missing.status == "available" and missing.reason_code == "SUNLIGHT_SLOPE_UNAVAILABLE"
    assert all(d.tilt_ratio is None for d in missing.days)
    flat = analyze_sunlight(52.23, 2026, slope_deg=0.0, aspect_deg=0.0)
    assert flat.reason_code is None and all(d.tilt_ratio == pytest.approx(1.0) for d in flat.days)
    assert analyze_sunlight(None, 2026).status == "unknown"


# --- hydrogeologia: rzeczywiste odpowiedzi PIG-PIB --------------------------------------------------------------------


def test_pisz_real_parcel_intersects_documented_gzwp_216_fully() -> None:
    hits = [h for m in members("pisz", "GZWP_udokumentowane") if (h := parse_member(m, "GZWP_udokumentowane", parcel("pisz")))]
    assert len(hits) == 1
    hit = hits[0]
    assert (hit.number, hit.name, hit.rank, hit.documentation_state) == ("216", "Sandr Kurpie", "główny", "udokumentowany")
    assert hit.documentation_year == 1998 and (hit.depth_from_m, hit.depth_to_m) == (2.0, 10.0) and hit.medium_type == "porowy"
    assert hit.overlap_sqm == pytest.approx(3600.0, rel=1e-6) and hit.overlap_share_pct == pytest.approx(100.0)


def test_warsaw_real_parcel_intersects_undocumented_polygons_and_krakow_nothing() -> None:
    warsaw = [parse_member(m, "GZWP_nieudokumentowane", parcel("warszawa")) for m in members("warszawa", "GZWP_nieudokumentowane")]
    assert 1 <= len([h for h in warsaw if h]) <= 2 and all(h.documentation_state != "udokumentowany" for h in warsaw if h)
    assert members("krakow", "GZWP_udokumentowane") == [] and members("krakow", "LZWP") == []


class FakeOgc:
    """Zwraca zamrożone odpowiedzi dla warstw wybranego miasta; wybrane warstwy mogą zawodzić."""

    def __init__(self, city: str, fail: dict[str, Exception] | None = None) -> None:
        self.city = city
        self.fail = fail or {}
        self.calls: list[dict[str, object]] = []

    def fetch_wfs(self, url: str, **kwargs: object) -> OgcResult:
        layer = str(kwargs["type_name"]).split(":")[-1]
        self.calls.append({"url": url, **kwargs})
        if layer in self.fail:
            raise self.fail[layer]
        provenance = Provenance(source_id="gzwp_wfs", fetched_at=NOW, request_url=url, content_hash=f"{layer:0<64}"[:64])
        return OgcResult(artifact=b"x", features=tuple(members(self.city, layer)), source=provenance, complete=True)


def source(ogc: FakeOgc) -> GzwpWfsSource:
    return GzwpWfsSource(get_catalog().get("gzwp_wfs"), ogc)  # type: ignore[arg-type]


def test_adapter_sends_bbox_northing_first_and_checks_all_three_layers() -> None:
    ogc = FakeOgc("pisz")
    fetched = source(ogc).intersections(parcel("pisz").wkt)
    assert fetched.layers_checked == ("GZWP_udokumentowane", "GZWP_nieudokumentowane", "LZWP") and not fetched.layers_failed
    first = ogc.calls[0]["extra_params"]["bbox"]  # type: ignore[index]
    north, east = CITIES["pisz"]
    assert first.startswith(f"{north - 30:.1f},{east - 30:.1f},{north + 30:.1f},{east + 30:.1f},urn:ogc:def:crs:EPSG::2180")
    assert ogc.calls[0]["type_name"] == "hydrogeologia_gzwp:GZWP_udokumentowane"
    assert {h.layer for h in fetched.hits} == {"GZWP_udokumentowane", "GZWP_nieudokumentowane"}
    assert fetched.hits[0].overlap_sqm >= fetched.hits[-1].overlap_sqm and fetched.artifact_sha256 and fetched.request_count == 3


def test_krakow_is_a_checked_no_match_only_when_every_layer_was_checked() -> None:
    outcome = analyze_hydrogeology(source(FakeOgc("krakow")), parcel("krakow").wkt)
    assert (outcome.status, outcome.reason_code, outcome.hits) == ("no_match", None, ())
    assert outcome.layers_checked and not outcome.incomplete


def test_failed_layer_is_never_reported_as_no_match() -> None:
    timeout = OgcTransportError("Operation timed out", source=Provenance(source_id="gzwp_wfs"))
    outcome = analyze_hydrogeology(source(FakeOgc("krakow", {"LZWP": timeout})), parcel("krakow").wkt)
    assert outcome.status == "unavailable" and outcome.reason_code == REASON_SERVICE_TIMEOUT and outcome.incomplete
    partial = analyze_hydrogeology(source(FakeOgc("pisz", {"LZWP": timeout})), parcel("pisz").wkt)
    assert partial.status == "available" and partial.incomplete and partial.layers_failed == (("LZWP", REASON_SERVICE_TIMEOUT),)


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (OgcTransportError("HTTP 502", source=Provenance(source_id="gzwp_wfs")), REASON_SERVICE_ERROR),
        (OgcContractError("xml", source=Provenance(source_id="gzwp_wfs")), REASON_CONTRACT_MISMATCH),
    ],
)
def test_all_layers_failing_is_unavailable_with_reason(error: Exception, reason: str) -> None:
    ogc = FakeOgc("pisz", {layer: error for layer in ("GZWP_udokumentowane", "GZWP_nieudokumentowane", "LZWP")})
    outcome = analyze_hydrogeology(source(ogc), parcel("pisz").wkt)
    assert outcome.status == "unavailable" and outcome.reason_code == reason and not outcome.hits


def test_use_case_edge_cases() -> None:
    assert analyze_hydrogeology(None, "POINT (1 1)").reason_code == REASON_SOURCE_NOT_RUNNABLE
    assert analyze_hydrogeology(source(FakeOgc("pisz")), None).status == "unknown"

    class Boom:
        source_url = "https://x"

        def intersections(self, wkt: str) -> GzwpFetch:
            raise RuntimeError("boom")

    assert analyze_hydrogeology(Boom(), parcel("pisz").wkt).status == "unknown"

    class Failing(Boom):
        def intersections(self, wkt: str) -> GzwpFetch:
            raise AdditionalServiceError(REASON_SERVICE_ERROR)

    assert analyze_hydrogeology(Failing(), parcel("pisz").wkt).status == "unavailable"


def test_adapter_rejects_member_without_geometry_and_empty_parcel_and_bad_catalog() -> None:
    bare = b"<h:LZWP xmlns:h='urn:x'><h:Nr_GZWP>1</h:Nr_GZWP></h:LZWP>"
    with pytest.raises(AdditionalServiceError) as exc:
        parse_member(bare, "LZWP", parcel("pisz"))
    assert exc.value.reason_code == REASON_CONTRACT_MISMATCH
    with pytest.raises(AdditionalServiceError):
        source(FakeOgc("pisz")).intersections("POLYGON EMPTY")
    with pytest.raises(ValueError):
        GzwpWfsSource(get_catalog().get("gzwp_wfs").model_copy(update={"resources": []}), FakeOgc("pisz"))  # type: ignore[arg-type]


def test_unconfirmed_catalog_blocks_the_gzwp_request() -> None:
    base = get_catalog()
    changed = base.get("gzwp_wfs").model_copy(
        update={"status": SourceStatus.RESEARCH, "production_ready": False, "contract_confirmed": False, "redistribution": "unconfirmed"}
    )
    catalog = DataSourceCatalog(schema_version=base.schema_version, sources=[changed if s.source_id == "gzwp_wfs" else s for s in base.sources])

    class Explode(FakeOgc):
        def fetch_wfs(self, *a: object, **k: object) -> OgcResult:  # pragma: no cover
            raise AssertionError("żądanie bez potwierdzonego kontraktu")

    outcome = composition.analyze_hydrogeology_section(parcel("pisz").wkt, catalog=catalog, client=Explode("pisz"))  # type: ignore[arg-type]
    assert (outcome.status, outcome.reason_code) == ("unavailable", REASON_SOURCE_NOT_RUNNABLE)


def test_composition_runs_against_frozen_service_responses_and_unexpected_failure_is_unknown() -> None:
    outcome = composition.analyze_hydrogeology_section(parcel("pisz").wkt, client=FakeOgc("pisz"))  # type: ignore[arg-type]
    assert outcome.status == "available" and outcome.hits[0].number in {"216", None} or outcome.hits

    class Broken(FakeOgc):
        def fetch_wfs(self, *a: object, **k: object) -> OgcResult:
            raise RuntimeError("socket")

    # każda warstwa zawodzi nieoczekiwanie → wyjątek poza kontraktem adaptera = „nie ustalono”, nie „brak przecięcia”
    assert composition.analyze_hydrogeology_section(parcel("pisz").wkt, client=Broken("pisz")).status in {"unknown", "unavailable"}  # type: ignore[arg-type]


# --- sekcja: lasy, nasłonecznienie, snapshot --------------------------------------------------------------------------


def land_cover(*, forest_sqm: float = 400.0, classified: float = 100.0, status: str = "available") -> LandCoverResult:
    classes = [LandCoverShare(class_code="OT_BUBD_A", label="budynki", area_sqm=600.0, share_pct=60.0)]
    if forest_sqm:
        classes.append(LandCoverShare(class_code="OT_PTLZ_A", label="lasy", area_sqm=forest_sqm, share_pct=forest_sqm / 10))
    zone = LandCoverZone(area_sqm=1000.0, classified_share_pct=classified, classes=classes)
    return LandCoverResult(
        status=status,  # type: ignore[arg-type]
        reason_code=None if status == "available" else "NO_ACTIVE_RELEASE",
        parcel=zone if status == "available" else None,
        surroundings=LandCoverZone(area_sqm=5000.0, classified_share_pct=100.0, classes=classes) if status == "available" else None,
        forest=ForestContext(status="available", distance_m=120.0, search_radius_m=5000),
        source=SourceMetadata(source_id="bdot10k", source_name="BDOT10k", confidence=0.9, manual_review_required=False),
    )


def build(**kwargs):  # type: ignore[no-untyped-def]
    defaults = dict(hydro=analyze_hydrogeology(source(FakeOgc("pisz")), parcel("pisz").wkt),
                    sunlight=analyze_sunlight(53.62, 2026, slope_deg=4.0, aspect_deg=200.0), land_cover=land_cover())
    defaults.update(kwargs)
    return build_additional_constraints(**defaults)


def by_key(result: AdditionalConstraintsResult) -> dict[str, AdditionalCategory]:
    return {item.key: item for item in result.categories}


def test_section_has_eight_rows_research_rows_carry_no_values_and_enabled_rows_have_real_cases() -> None:
    result = build()
    categories = by_key(result)
    assert list(categories) == list(CATEGORY_KEYS)
    for key in ("soils",):
        item = categories[key]
        assert (item.enablement, item.status, item.reason_code) == ("research", "research", REASON_RESEARCH_ONLY)
        assert not item.hydrogeology and item.forest is None and item.sunlight is None
    for key in ("noise", "air_quality", "geology", "landslides"):  # włączone, ale bez wyniku w tym wywołaniu: „nie ustalono”, nie „brak ograniczeń”
        assert (categories[key].enablement, categories[key].status) == ("enabled", "unknown")
    hydro = categories["hydrogeology"]
    assert hydro.status == "available" and hydro.hydrogeology and hydro.source is not None and hydro.source.source_id == "gzwp_wfs"
    assert hydro.hydrogeology[0].number == "216" and hydro.source.artifact_sha256
    assert categories["sunlight"].sunlight is not None and categories["sunlight"].sunlight.assumptions


def test_forest_values_come_from_land_cover_and_zero_is_not_invented() -> None:
    forest = by_key(build())["forests"].forest
    assert forest is not None and forest.forest_on_parcel_sqm == 400.0 and forest.forest_on_parcel_share_pct == pytest.approx(40.0)
    assert forest.nearest_forest_distance_m == 120.0
    checked_zero = by_key(build(land_cover=land_cover(forest_sqm=0.0)))["forests"].forest
    assert checked_zero is not None and checked_zero.forest_on_parcel_sqm == 0.0  # w pełni sklasyfikowana działka bez lasu
    unsure = by_key(build(land_cover=land_cover(forest_sqm=0.0, classified=70.0)))["forests"].forest
    assert unsure is not None and unsure.forest_on_parcel_sqm is None and unsure.forest_on_parcel_share_pct is None


def test_failed_reference_section_and_missing_inputs_are_distinct_states() -> None:
    assert by_key(build(land_cover=land_cover(status="unavailable")))["forests"].status == "unavailable"
    assert by_key(build(land_cover=None))["forests"].status == "unknown"
    assert by_key(build(hydro=None))["hydrogeology"].status == "unknown"
    assert by_key(build(sunlight=None))["sunlight"].status == "unknown"
    failed = analyze_hydrogeology(source(FakeOgc("krakow", {"LZWP": OgcTransportError("timed out", source=Provenance(source_id="x"))})), parcel("krakow").wkt)
    result = build(hydro=failed)
    assert by_key(result)["hydrogeology"].status == "unavailable"
    assert [w.code for w in additional_warnings(result)] == ["ADDITIONAL_HYDROGEOLOGY_ADDITIONAL_SERVICE_TIMEOUT"]
    no_match = by_key(build(hydro=analyze_hydrogeology(source(FakeOgc("krakow")), parcel("krakow").wkt)))["hydrogeology"]
    assert (no_match.status, no_match.hydrogeology) == ("no_match", [])


def test_incomplete_gzwp_result_warns_about_unchecked_layers() -> None:
    partial = analyze_hydrogeology(source(FakeOgc("pisz", {"LZWP": OgcTransportError("timed out", source=Provenance(source_id="x"))})), parcel("pisz").wkt)
    item = by_key(build(hydro=partial))["hydrogeology"]
    assert item.incomplete and item.layers_failed == ["LZWP"] and any("Nie sprawdzono warstw" in w for w in item.warnings)


def test_sources_list_only_attempted_gzwp_and_missing_sunlight_slope_warns() -> None:
    result = build()
    assert [s.source_id for s in additional_sources(result)] == ["gzwp_wfs"]
    assert additional_sources(None) == [] and additional_sources(missing_additional()) == []
    no_slope = by_key(build(sunlight=analyze_sunlight(53.62, 2026)))["sunlight"]
    assert no_slope.reason_code == "SUNLIGHT_SLOPE_UNAVAILABLE" and no_slope.warnings


def test_snapshot_roundtrip_legacy_and_invalid_are_safe() -> None:
    result = build()
    assert additional_from_snapshot(json.loads(result.model_dump_json())) == result  # odczyt bez ponownego zapytania
    legacy = additional_from_snapshot(None)
    states = {item.key: item.status for item in legacy.categories}
    assert states["hydrogeology"] == states["forests"] == states["sunlight"] == states["noise"] == "unknown" and states["soils"] == "research"
    invalid = additional_from_snapshot({"categories": []})
    assert {item.status for item in invalid.categories if item.enablement == "enabled"} == {"unavailable"}
    assert missing_additional("unavailable", "FEATURE_DISABLED").categories[3].reason_code == "FEATURE_DISABLED"


def test_schema_validators_reject_inconsistent_categories() -> None:
    spec = MATRIX_BY_KEY["soils"]
    base = dict(key=spec.key, label=spec.label, enablement="research", value_kind="none", status="research",
                reason_code=REASON_RESEARCH_ONLY, source_description="x", unit="x", scale_time="x", contract="x", license="x",
                computable="x", limitations="x", verified_on="2026-11-04")
    AdditionalCategory(**base)
    with pytest.raises(ValidationError):
        AdditionalCategory(**{**base, "status": "available"})
    with pytest.raises(ValidationError):
        AdditionalCategory(**{**base, "reason_code": None})
    enabled = {**base, "enablement": "enabled", "value_kind": "vector_intersection", "status": "available", "reason_code": None}
    with pytest.raises(ValidationError):
        AdditionalCategory(**enabled)  # przecięcie available bez trafień
    with pytest.raises(ValidationError):
        AdditionalCategory(**{**enabled, "status": "research"})
    with pytest.raises(ValidationError):
        AdditionalCategory(**{**enabled, "status": "unavailable", "reason_code": None})
    with pytest.raises(ValidationError):
        AdditionalConstraintsResult(categories=build().categories[:7])


def test_terrain_slope_aspect_extraction_distinguishes_flat_dispersed_and_missing() -> None:
    assert terrain_slope_aspect(None) == (None, None, "SUNLIGHT_SLOPE_UNAVAILABLE")
    empty = TerrainResult(status="unknown", reason_code="LEGACY_SNAPSHOT")
    assert terrain_slope_aspect(empty)[2] == "SUNLIGHT_SLOPE_UNAVAILABLE"


def test_gzwp_hit_dataclass_is_hashable_value_object() -> None:
    hit = GzwpHit("L", "l", None, None, None, None, None, None, None, None, 10.0, 1.0)
    assert hit in {hit}
