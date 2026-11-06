"""BK-805: hałas (mapy akustyczne 2017), geologia (atlas PIG-PIB) i jakość powietrza (stacje GIOŚ) — adaptery, przypadki i kontrakt.

Odpowiedzi usług są zamrożone z 2026-11-05 (``tests/fixtures/source_contracts/{noise,atlas,gios}``, centrum Krakowa; poligony przycięte
do okna 600 m). Test ręcznie liczy: działka 60 × 60 m (E 567000–567060, N 244200–244260) leży w klasie hałasu dróg aglomeracji,
w serii gruntów antropogenicznych (QhA, „małokorzystne”) Atlasu Krakowa (I04), z warunkami budowlanymi „ograniczone”.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

import pytest
from pydantic import ValidationError
from shapely.geometry import Polygon, box

from app.core.data_sources import CatalogError, DataSourceCatalog, SourceStatus, get_catalog
from app.modules.analysis import composition
from app.modules.analysis.application.additional import AdditionalServiceError, analyze_air_quality, analyze_overlay
from app.modules.analysis.domain.additional import (
    ATLAS_LAYERS,
    NOISE_LAYERS,
    REASON_NO_COVERAGE,
    REASON_NO_STATION,
    REASON_SERVICE_ERROR,
    REASON_SERVICE_TIMEOUT,
    REASON_SOURCE_NOT_RUNNABLE,
)
from app.modules.analysis.infrastructure.additional import air_quality as air_module
from app.modules.analysis.infrastructure.additional.air_quality import GiosAirQualitySource, haversine_km
from app.modules.analysis.infrastructure.additional.geology import AtlasRestSource, rings_to_geometry
from app.modules.analysis.infrastructure.additional import noise as noise_module
from app.modules.analysis.infrastructure.additional.noise import LayerCache, NoiseWfsSource, parse_member, snapped_bbox
from app.modules.imports.composition import OgcTransportError
from app.schemas.additional import AdditionalCategory, AdditionalConstraintsResult, NoiseValue
from app.services.additional_constraints import (
    additional_from_snapshot,
    additional_sources,
    build_additional_constraints,
)
from app.shared.provenance import Provenance

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "source_contracts"
WFS = "{http://www.opengis.net/wfs/2.0}"
PARCEL = box(567000.0, 244200.0, 567060.0, 244260.0)  # EPSG:2180 (easting, northing)
AREA = 3600.0
# Działka 20 × 20 m w całości w klasie hałasu 70–74 dB (Lden, ruch drogowy aglomeracji) — wybrana z zamrożonej odpowiedzi; pasma hałasu mają
# 10–30 m szerokości, więc większa działka przecina kilka klas.
NOISE_PARCEL = box(566705.0, 244095.0, 566725.0, 244115.0)
KRAKOW = (50.0614, 19.9372)


def members(name: str) -> list[bytes]:
    root = ElementTree.fromstring((FIXTURES / "noise" / name).read_bytes())
    return [ElementTree.tostring(next(iter(member)), encoding="utf-8") for member in root.iter(f"{WFS}member")]


@dataclass
class _Source:
    content_hash: str | None = "a" * 64


@dataclass
class _Wfs:
    features: list[bytes]
    source: _Source


@dataclass
class _Http:
    content: bytes
    source: _Source


class FakeOgc:
    """Podstawia zamrożone odpowiedzi; zapisuje żądania (warstwa, bbox) i pozwala wstrzyknąć błąd per warstwa."""

    def __init__(self, *, wfs: dict[str, str] | None = None, errors: dict[str, Exception] | None = None, rest: dict[str, bytes] | None = None) -> None:
        self.wfs, self.errors, self.rest = wfs or {}, errors or {}, rest or {}
        self.calls: list[tuple[str, str]] = []

    def fetch_wfs(self, url: str, *, type_name: str, srs_name: str, extra_params: dict[str, str]) -> _Wfs:
        layer = type_name.split(":")[-1]
        self.calls.append((layer, extra_params.get("bbox", "")))
        if layer in self.errors:
            raise self.errors[layer]
        fixture = next((file for needle, file in self.wfs.items() if needle in type_name), None)
        return _Wfs(members(fixture) if fixture else [], _Source())

    def fetch_resource(self, url: str, *, params: dict[str, str] | None = None, operation: str = "HTTP", **_: object) -> _Http:
        key = url.rsplit("/rest/", 1)[-1] if "/rest/" in url else url.rsplit("/", 2)[-2] + "/" + url.rsplit("/", 1)[-1]
        self.calls.append((operation, json.dumps(params or {}, sort_keys=True)[:60]))
        for needle, content in self.rest.items():
            if needle in url:
                return _Http(content, _Source())
        raise AssertionError(f"nieoczekiwane żądanie REST {key}")


@pytest.fixture(autouse=True)
def fresh_noise_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Każdy test dostaje czysty cache warstw — odpowiedzi atrapy nie mogą przeciekać między testami."""
    monkeypatch.setattr(noise_module, "DEFAULT_CACHE", LayerCache())


def noise_entry():  # type: ignore[no-untyped-def]
    return get_catalog().get("ekoportal_noise_wfs")


def noise_source(ogc: FakeOgc) -> NoiseWfsSource:
    return NoiseWfsSource(noise_entry(), ogc)  # type: ignore[arg-type]


def _blocked_catalog(source_id: str) -> DataSourceCatalog:
    base = get_catalog()
    changed = base.get(source_id).model_copy(update={"status": SourceStatus.RESEARCH, "production_ready": False, "contract_confirmed": False, "redistribution": "unconfirmed"})
    return DataSourceCatalog(schema_version=base.schema_version, sources=[changed if i.source_id == source_id else i for i in base.sources])


# --- hałas ------------------------------------------------------------------------------------------------------------------


def test_real_noise_members_have_db_classes_and_overlap_the_parcel() -> None:
    layer = next(item for item in NOISE_LAYERS if item.type_name.endswith("AggRoad2017_Lden_polygon"))
    hits = [hit for member in members("agg_road_lden.xml") if (hit := parse_member(member, layer, NOISE_PARCEL)) is not None]
    assert len(hits) == 1 and (hits[0].indicator, hits[0].scope, hits[0].source_kind) == ("Lden", "agglomeration", "agg_road")
    assert (hits[0].db_low, hits[0].db_high, hits[0].map_year) == (70, 74, 2017)
    assert hits[0].overlap_sqm == pytest.approx(400.0, abs=0.5) and hits[0].overlap_share_pct == pytest.approx(100.0, abs=0.2)
    straddling = [hit for member in members("agg_road_lden.xml") if (hit := parse_member(member, layer, PARCEL)) is not None]
    assert sum(hit.overlap_sqm for hit in straddling) <= AREA + 1e-6  # klasy się nie nakładają — suma nie przekracza działki


def test_parser_ignores_polygons_outside_the_parcel_and_rejects_broken_members() -> None:
    layer = NOISE_LAYERS[6]
    far = box(0, 0, 10, 10)
    assert all(parse_member(member, layer, far) is None for member in members("agg_road_lden.xml"))
    with pytest.raises(AdditionalServiceError):
        parse_member(b"<nie-xml", layer, PARCEL)
    with pytest.raises(AdditionalServiceError):
        parse_member(b'<a xmlns:gml="http://www.opengis.net/gml/3.2"><gml:name>x</gml:name></a>', layer, PARCEL)


def test_noise_source_queries_lden_first_then_lnight_only_where_lden_hit() -> None:
    ogc = FakeOgc(wfs={"AggRoad2017Lden": "agg_road_lden.xml", "AggRoad2017Lnight": "agg_road_lden.xml"})
    fetched = noise_source(ogc).intersections(NOISE_PARCEL.wkt)
    layers = [call[0] for call in ogc.calls]
    lden = [layer for layer in layers if layer.endswith("Lden") or "Lden_" in layer]
    assert len(lden) == 7 and "PL_a_AggRoad2017_Lnight_Polygon" in layers
    assert "PL_a_AggRail2017_Lnight_Polygon" not in layers  # Lnight tylko tam, gdzie Lden dał trafienie
    assert "PL_a_Mroad_Lnight" not in layers  # brak trafienia Lden na głównej drodze → Lnight pominięty
    assert {hit.indicator for hit in fetched.hits} == {"Lden", "Lnight"} and fetched.covered is None
    assert any("pominięta" in layer for layer in fetched.layers_checked)
    min_e, min_n, max_e, max_n = snapped_bbox(NOISE_PARCEL.bounds)
    assert all(bbox.startswith(f"{min_n:.1f},{min_e:.1f},{max_n:.1f},{max_e:.1f},") for _, bbox in ogc.calls)  # northing pierwszy, siatka 250 m


def test_noise_failed_layer_is_never_a_no_match_and_all_failing_is_unavailable() -> None:
    timeout = OgcTransportError("timed out", source=Provenance(source_id="x"))
    ogc = FakeOgc(errors={"PL_a_Mroad_Lden": timeout})
    outcome = analyze_overlay(noise_source(ogc), PARCEL.wkt)
    assert outcome.status == "unavailable" and outcome.incomplete and outcome.layers_failed[0][0] == "PL_a_Mroad_Lden"
    assert outcome.reason_code == REASON_SERVICE_TIMEOUT
    # po awarii Lden rodzaj źródła nie wiadomo, czy ma trafienia — Lnight jest wtedy sprawdzany, nie pomijany
    assert "PL_a_Mroad_Lnight" in [call[0] for call in ogc.calls]
    everything = FakeOgc(errors={layer.type_name.split(":")[-1]: OgcTransportError("boom", source=Provenance(source_id="x")) for layer in NOISE_LAYERS})
    assert analyze_overlay(noise_source(everything), PARCEL.wkt).status == "unavailable"
    clean = analyze_overlay(noise_source(FakeOgc()), PARCEL.wkt)
    assert clean.status == "no_match" and not clean.incomplete and len(clean.layers_checked) == 14  # 7 Lden + 7 Lnight (pominięte, ale opisane)


def test_noise_has_a_shared_deadline_and_unfinished_layers_are_not_a_clean_result() -> None:
    import threading
    import time as real_time

    release = threading.Event()

    class Slow(FakeOgc):
        def fetch_wfs(self, url: str, *, type_name: str, srs_name: str, extra_params: dict[str, str]) -> _Wfs:
            if type_name.endswith("Mroad_Lden"):
                release.wait(5)  # warstwa „wisi” poza terminem
            return super().fetch_wfs(url, type_name=type_name, srs_name=srs_name, extra_params=extra_params)

    source = NoiseWfsSource(noise_entry(), Slow(), deadline_seconds=0.4)  # type: ignore[arg-type]
    started = real_time.monotonic()
    outcome = analyze_overlay(source, NOISE_PARCEL.wkt)
    release.set()
    assert real_time.monotonic() - started < 3.0  # analiza nie czeka na wiszącą warstwę
    assert outcome.status == "unavailable" and outcome.incomplete and ("PL_a_Mroad_Lden", REASON_SERVICE_TIMEOUT) in outcome.layers_failed
    assert len(outcome.layers_checked) >= 6  # pozostałe warstwy Lden zdążyły odpowiedzieć


def test_query_box_is_snapped_outward_to_a_grid_shared_by_neighbouring_parcels() -> None:
    inside = snapped_bbox((566705.0, 244095.0, 566725.0, 244115.0))
    assert inside == (566500.0, 244000.0, 566750.0, 244250.0)
    neighbour = snapped_bbox((566600.0, 244130.0, 566640.0, 244160.0))
    assert neighbour == inside  # sąsiednia działka w tej samej komórce: ten sam klucz cache
    exact = snapped_bbox((566750.0, 244250.0, 566750.0, 244250.0))  # punkt na węźle siatki: obwiednia nie może się zdegenerować
    assert exact[2] > exact[0] and exact[3] > exact[1]
    big = snapped_bbox((566100.0, 244100.0, 567100.0, 244900.0))
    assert big[0] <= 566100.0 and big[1] <= 244100.0 and big[2] >= 567100.0 and big[3] >= 244900.0  # zawsze obejmuje obiekt


def test_second_parcel_in_the_same_cell_is_served_from_the_cache_without_requests() -> None:
    ogc = FakeOgc(wfs={"AggRoad2017Lden": "agg_road_lden.xml", "AggRoad2017Lnight": "agg_road_lden.xml"})
    first = noise_source(ogc).intersections(NOISE_PARCEL.wkt)
    network_calls = len(ogc.calls)
    assert network_calls >= 8 and first.hits
    neighbour = box(566730.0, 244130.0, 566745.0, 244145.0)  # ta sama komórka 250 m, inna działka
    again = noise_source(ogc).intersections(neighbour.wkt)
    assert len(ogc.calls) == network_calls  # zero nowych żądań do usługi
    assert again.layers_failed == () and again.artifact_sha256 == first.artifact_sha256
    far = box(567510.0, 244130.0, 567525.0, 244145.0)  # inna komórka: nowe żądania
    noise_source(ogc).intersections(far.wkt)
    assert len(ogc.calls) > network_calls


def test_cache_expires_evicts_by_bytes_and_ignores_oversized_answers() -> None:
    now = [0.0]
    cache = LayerCache(ttl_seconds=100.0, max_bytes=50, clock=lambda: now[0])
    cache.put(("u", "a", "1"), [b"x" * 20], "h1")
    cache.put(("u", "b", "1"), [b"y" * 20], "h2")
    assert cache.get(("u", "a", "1")) == ([b"x" * 20], "h1") and cache.size_bytes == 40
    cache.put(("u", "c", "1"), [b"z" * 20], "h3")  # przekracza 50 B: wypierana jest najdawniej używana („b”, bo „a” była czytana)
    assert cache.get(("u", "b", "1")) is None and cache.get(("u", "a", "1")) is not None and len(cache) == 2
    cache.put(("u", "huge", "1"), [b"q" * 500], None)
    assert cache.get(("u", "huge", "1")) is None and cache.size_bytes == 40  # za duża odpowiedź nie czyści reszty
    now[0] = 101.0
    assert cache.get(("u", "a", "1")) is None and cache.size_bytes == 20  # po TTL wpis znika


def test_layer_that_missed_the_deadline_finishes_in_the_background_and_fills_the_cache() -> None:
    import threading
    import time as real_time

    release = threading.Event()

    class Slow(FakeOgc):
        def fetch_wfs(self, url: str, *, type_name: str, srs_name: str, extra_params: dict[str, str]) -> _Wfs:
            if type_name.endswith("Mroad_Lden") and not release.is_set():
                release.wait(5)
            return super().fetch_wfs(url, type_name=type_name, srs_name=srs_name, extra_params=extra_params)

    cache = LayerCache()
    ogc = Slow(wfs={"Mroad_Lden": "agg_road_lden.xml"})
    first = analyze_overlay(NoiseWfsSource(noise_entry(), ogc, deadline_seconds=0.4, cache=cache), NOISE_PARCEL.wkt)  # type: ignore[arg-type]
    assert first.status == "unavailable" and ("PL_a_Mroad_Lden", REASON_SERVICE_TIMEOUT) in first.layers_failed  # termin minął
    release.set()
    deadline = real_time.monotonic() + 5.0
    while real_time.monotonic() < deadline and not any(key[1].endswith("Mroad_Lden") for key in list(cache._items)):  # noqa: SLF001
        real_time.sleep(0.02)
    assert any(key[1].endswith("Mroad_Lden") for key in list(cache._items))  # odpowiedź dokończyła się w tle i jest w cache
    warm = NoiseWfsSource(noise_entry(), ogc, deadline_seconds=5.0, cache=cache).intersections(NOISE_PARCEL.wkt)  # type: ignore[arg-type]
    assert warm.layers_failed == () and any(hit.source_kind == "road" for hit in warm.hits)  # warstwa „Mroad_Lden” (fixture) jest już policzona
    assert any(layer.endswith("Mroad_Lden") for layer in warm.layers_checked)


def test_noise_source_requires_a_confirmed_resource_and_blocks_unconfirmed_catalog() -> None:
    with pytest.raises(ValueError):
        NoiseWfsSource(noise_entry().model_copy(update={"resources": []}), FakeOgc())  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        resource = noise_entry().resources[0].model_copy(update={"type_names": ["x:y"]})
        NoiseWfsSource(noise_entry().model_copy(update={"resources": [resource]}), FakeOgc())  # type: ignore[arg-type]
    blocked = composition.analyze_noise_section(PARCEL.wkt, catalog=_blocked_catalog("ekoportal_noise_wfs"), client=FakeOgc())  # type: ignore[arg-type]
    assert (blocked.status, blocked.reason_code) == ("unavailable", REASON_SOURCE_NOT_RUNNABLE)
    with pytest.raises(CatalogError):
        composition.ensure_source_runnable("ekoportal_noise_wfs", _blocked_catalog("ekoportal_noise_wfs"))
    assert composition.analyze_noise_section(None, client=FakeOgc()).status == "unknown"  # type: ignore[arg-type]


# --- geologia ---------------------------------------------------------------------------------------------------------------


def atlas_rest(**overrides: bytes | None) -> dict[str, bytes]:
    rest = {f"MapServer/{layer}/query": (FIXTURES / "atlas" / f"layer_{layer}.json").read_bytes() for layer in (20, 6, 14, 17, 16, 19, 12)}
    for key, value in overrides.items():
        if value is None:
            rest.pop(f"MapServer/{key.removeprefix('layer_')}/query")
        else:
            rest[f"MapServer/{key.removeprefix('layer_')}/query"] = value
    return rest


def atlas_source(ogc: FakeOgc) -> AtlasRestSource:
    return AtlasRestSource(get_catalog().get("pig_geoinz_atlas"), ogc)  # type: ignore[arg-type]


def test_esri_rings_orientation_decides_outer_ring_and_hole() -> None:
    outer = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]  # zgodnie z ruchem wskazówek zegara
    hole = [[2, 2], [8, 2], [8, 8], [2, 8], [2, 2]]  # przeciwnie
    shape = rings_to_geometry([outer, hole])
    assert shape.area == pytest.approx(100.0 - 36.0) and rings_to_geometry([]).is_empty
    assert rings_to_geometry([outer, [[20, 20], [20, 30], [30, 30], [30, 20], [20, 20]]]).area == pytest.approx(200.0)


def test_real_krakow_parcel_is_in_the_atlas_with_series_conditions_and_water_depth() -> None:
    fetched = atlas_source(FakeOgc(rest=atlas_rest())).intersections(PARCEL.wkt)
    assert fetched.covered is True and fetched.coverage_share_pct == pytest.approx(100.0, abs=0.5)
    by_layer: dict[str, list] = {}
    for hit in fetched.hits:
        by_layer.setdefault(hit.layer, []).append(hit)  # type: ignore[union-attr]
    series = by_layer["soil_series"][0]
    values = dict(series.attributes)  # type: ignore[union-attr]
    assert values["symbol serii"] == "QhA" and values["przydatność"] == "małokorzystne" and series.atlas == "Atlas Krakowa"
    assert dict(by_layer["building_conditions"][0].attributes)["warunki budowlane"] == "ograniczone"  # type: ignore[union-attr]
    assert dict(by_layer["groundwater_depth"][0].attributes)["głębokość [m]"] == "5 - 10"  # type: ignore[union-attr]
    assert "weak_soils" not in by_layer and "voids" not in by_layer and "anthropogenic" not in by_layer  # sprawdzone, bez trafień
    assert all(0 < hit.overlap_share_pct <= 100 and hit.overlap_sqm <= AREA + 1e-6 for hit in fetched.hits)
    assert len(fetched.layers_checked) == 1 + len(ATLAS_LAYERS) and not fetched.layers_failed


def test_atlas_query_uses_a_short_envelope_filter_not_the_long_polygon() -> None:
    """Regresja z żywego uruchomienia: wielokąt działki z ULDK (dziesiątki wierzchołków) w adresie GET dawał HTTP 404 serwera PIG-PIB."""
    many_vertices = Polygon([(567000 + i * 0.3, 244200 + (i % 7)) for i in range(60)] + [(567030, 244260), (567000, 244260)])
    ogc = FakeOgc(rest=atlas_rest())
    seen: list[dict] = []
    original = ogc.fetch_resource

    def spy(url: str, *, params: dict[str, str] | None = None, **kw: object):  # type: ignore[no-untyped-def]
        seen.append(dict(params or {}))
        return original(url, params=params, **kw)

    ogc.fetch_resource = spy  # type: ignore[method-assign]
    atlas_source(ogc).intersections(many_vertices.buffer(0).wkt)
    assert seen and all(call["geometryType"] == "esriGeometryEnvelope" and len(call["geometry"]) < 60 for call in seen)  # krótki adres
    bounds = many_vertices.bounds
    assert seen[0]["geometry"] == f"{bounds[0]:.2f},{bounds[1]:.2f},{bounds[2]:.2f},{bounds[3]:.2f}"


def test_parcel_outside_the_atlas_is_no_coverage_and_no_further_layers_are_queried() -> None:
    empty = json.dumps({"features": []}).encode()
    ogc = FakeOgc(rest=atlas_rest(layer_20=empty))
    outcome = analyze_overlay(atlas_source(ogc), PARCEL.wkt)
    assert (outcome.status, outcome.reason_code) == ("no_coverage", REASON_NO_COVERAGE)
    assert len(ogc.calls) == 1  # tylko warstwa „Obszar atlasu”; brak danych ≠ brak warunków


def test_layer_failures_and_transfer_limit_are_never_reported_as_clean() -> None:
    limited = json.dumps({"features": [], "exceededTransferLimit": True}).encode()
    outcome = analyze_overlay(atlas_source(FakeOgc(rest=atlas_rest(layer_17=limited))), PARCEL.wkt)
    assert outcome.status == "available" and outcome.incomplete and outcome.layers_failed[0][1] == REASON_SERVICE_ERROR  # trafienia są, ale niepełne
    only_failing = analyze_overlay(atlas_source(FakeOgc(rest=atlas_rest(layer_6=limited, layer_14=limited, layer_17=limited, layer_16=limited, layer_19=limited, layer_12=limited))), PARCEL.wkt)
    assert only_failing.status == "unavailable" and len(only_failing.layers_failed) == 6
    for broken in (b"to nie json", json.dumps({"error": {"code": 400}}).encode(), json.dumps({"features": "x"}).encode()):
        assert analyze_overlay(atlas_source(FakeOgc(rest=atlas_rest(layer_20=broken))), PARCEL.wkt).status == "unavailable"
    assert analyze_overlay(atlas_source(FakeOgc(rest=atlas_rest())), None).status == "unknown"


def test_geology_returns_only_allowlisted_attributes() -> None:
    fetched = atlas_source(FakeOgc(rest=atlas_rest())).intersections(PARCEL.wkt)
    allowed = {label for layer in ATLAS_LAYERS for _, label in layer.fields}
    assert all(label in allowed for hit in fetched.hits for label, _ in hit.attributes)  # type: ignore[union-attr]
    dumped = json.dumps([hit.attributes for hit in fetched.hits], default=str)  # type: ignore[union-attr]
    assert "SHAPE" not in dumped and "OBJECTID" not in dumped


# --- jakość powietrza -------------------------------------------------------------------------------------------------------


def gios_rest() -> dict[str, bytes]:
    rest = {"station/findAll": (FIXTURES / "gios" / "station_findAll.json").read_bytes()}
    for path in (FIXTURES / "gios").glob("getIndex_*.json"):
        rest[f"aqindex/getIndex/{path.stem.split('_')[1]}"] = path.read_bytes()
    return rest


def gios_source(ogc: FakeOgc, clock=None) -> GiosAirQualitySource:  # type: ignore[no-untyped-def]
    return GiosAirQualitySource(get_catalog().get("gios_api"), ogc, **({"clock": clock} if clock else {}))  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def fresh_station_cache() -> None:
    air_module.reset_cache()


def test_haversine_matches_a_known_distance() -> None:
    assert haversine_km(50.0614, 19.9372, 52.2297, 21.0122) == pytest.approx(252.0, abs=3.0)  # Kraków–Warszawa
    assert haversine_km(*KRAKOW, *KRAKOW) == 0.0


def test_krakow_gets_the_three_nearest_stations_sorted_with_index_categories() -> None:
    fetched = gios_source(FakeOgc(rest=gios_rest())).nearby(*KRAKOW)
    assert 1 <= len(fetched.stations) <= 3 and fetched.radius_km == 25.0 and fetched.stations_in_radius >= len(fetched.stations)
    distances = [s.distance_km for s in fetched.stations]
    assert distances == sorted(distances) and all(d <= 25.0 for d in distances)
    assert all(code in dict(s.pollutant_categories) for s in fetched.stations for code in ("NO2", "PM10", "PM2.5", "O3", "SO2"))
    assert all(s.index_category != "Brak indeksu" for s in fetched.stations)  # „Brak indeksu” to brak wartości (None), nie kategoria


def test_no_index_is_none_not_a_category_and_far_points_have_no_stations() -> None:
    outcome = analyze_air_quality(gios_source(FakeOgc(rest=gios_rest())), *KRAKOW)
    assert outcome.status == "available" and outcome.stations
    remote = analyze_air_quality(gios_source(FakeOgc(rest=gios_rest())), 54.6, 14.4)  # Bałtyk — poza zasięgiem 25 km od stacji
    assert (remote.status, remote.reason_code) == ("no_match", REASON_NO_STATION) and not remote.stations
    assert analyze_air_quality(None, *KRAKOW).reason_code == REASON_SOURCE_NOT_RUNNABLE
    assert analyze_air_quality(gios_source(FakeOgc(rest=gios_rest())), None, None).status == "unknown"


def test_station_list_is_cached_for_a_day_and_refetched_after_expiry() -> None:
    ogc = FakeOgc(rest=gios_rest())
    now = [0.0]
    source = gios_source(ogc, clock=lambda: now[0])
    source.nearby(*KRAKOW)
    first = sum(1 for call in ogc.calls if call[0] == "GIOS:station")
    source.nearby(*KRAKOW)
    assert sum(1 for call in ogc.calls if call[0] == "GIOS:station") == first  # lista stacji z cache
    now[0] = 25 * 3600.0
    source.nearby(*KRAKOW)
    assert sum(1 for call in ogc.calls if call[0] == "GIOS:station") == first + 1


def test_air_service_failures_are_unavailable_not_clean_air() -> None:
    class Failing(FakeOgc):
        def fetch_resource(self, *a: object, **k: object) -> _Http:  # type: ignore[override]
            raise OgcTransportError("timed out", source=Provenance(source_id="gios_api"))

    outcome = analyze_air_quality(gios_source(Failing()), *KRAKOW)
    assert outcome.status == "unavailable" and outcome.reason_code == REASON_SERVICE_TIMEOUT
    garbage = FakeOgc(rest={"station/findAll": b"[1, 2]"})
    assert analyze_air_quality(gios_source(garbage), *KRAKOW).status == "unavailable"


# --- sekcja: składanie klas, snapshot i walidatory --------------------------------------------------------------------------


def built() -> AdditionalConstraintsResult:
    noise = analyze_overlay(noise_source(FakeOgc(wfs={"AggRoad2017Lden": "agg_road_lden.xml"})), NOISE_PARCEL.wkt)
    geology = analyze_overlay(atlas_source(FakeOgc(rest=atlas_rest())), PARCEL.wkt)
    air = analyze_air_quality(gios_source(FakeOgc(rest=gios_rest())), *KRAKOW)
    from app.modules.analysis.application.additional import analyze_sunlight

    return build_additional_constraints(hydro=None, sunlight=analyze_sunlight(50.06, 2026), land_cover=None, noise=noise, geology=geology, air=air)


def test_section_has_six_enabled_classes_and_two_research_classes_with_the_remaining_blockers() -> None:
    categories = {item.key: item for item in built().categories}
    assert {key for key, item in categories.items() if item.enablement == "enabled"} == {"noise", "air_quality", "geology", "hydrogeology", "forests", "sunlight"}
    assert {key for key, item in categories.items() if item.status == "research"} == {"soils", "landslides"}
    noise, geology, air = categories["noise"], categories["geology"], categories["air_quality"]
    assert noise.status == "available" and noise.noise and noise.source is not None and noise.source.source_id == "ekoportal_noise_wfs"
    assert geology.status == "available" and geology.geology and geology.source is not None and geology.source.source_id == "pig_geoinz_atlas"
    assert air.status == "available" and air.air_quality is not None and air.air_quality.stations and "nie wartość dla działki" in air.air_quality.note
    assert any("ciszy" in w for w in categories["noise"].warnings) is False  # trafienie istnieje — ostrzeżenie o braku przecięcia dotyczy no_match
    assert "gzwp_wfs" not in {s.source_id for s in additional_sources(built())}  # hydro=None — nie było zapytania
    assert {s.source_id for s in additional_sources(built())} == {"ekoportal_noise_wfs", "pig_geoinz_atlas", "gios_api"}


def test_noise_no_match_warns_that_silence_is_not_implied_and_geology_partial_coverage_is_flagged() -> None:
    clean = analyze_overlay(noise_source(FakeOgc()), PARCEL.wkt)
    air_none = analyze_air_quality(gios_source(FakeOgc(rest=gios_rest())), 54.6, 14.4)
    result = build_additional_constraints(hydro=None, sunlight=None, land_cover=None, noise=clean, air=air_none)
    categories = {item.key: item for item in result.categories}
    assert categories["noise"].status == "no_match" and any("nie oznacza ciszy" in w for w in categories["noise"].warnings)
    assert categories["air_quality"].status == "no_match" and any("nie oznacza czystego powietrza" in w for w in categories["air_quality"].warnings)
    assert categories["geology"].status == "unknown"  # brak wyniku to „nie ustalono”, nie „brak warunków”
    edge = atlas_source(FakeOgc(rest=atlas_rest())).intersections(box(567000.0, 244200.0, 567060.0, 244260.0).wkt)
    from app.modules.analysis.application.additional import OverlayOutcome

    partial = OverlayOutcome("available", None, hits=edge.hits, layers_checked=edge.layers_checked, coverage_share_pct=60.0)
    warned = build_additional_constraints(hydro=None, sunlight=None, land_cover=None, geology=partial)
    geology = next(item for item in warned.categories if item.key == "geology")
    assert any("pokrywa tylko 60%" in w for w in geology.warnings)


def test_snapshot_roundtrip_and_validators_for_the_new_values() -> None:
    result = built()
    assert additional_from_snapshot(json.loads(result.model_dump_json())) == result
    assert result.schema_version == "1.1" and result.matrix_version == "additional-matrix/1.1"
    spec = result.categories[0]
    base = spec.model_dump()
    with pytest.raises(ValidationError):
        AdditionalCategory(**{**base, "noise": [], "status": "available"})  # przecięcie available bez trafień
    with pytest.raises(ValidationError):
        AdditionalCategory(**{**result.categories[1].model_dump(), "air_quality": None})  # kontekst punktowy available bez stacji
    with pytest.raises(ValidationError):
        AdditionalCategory(**{**base, "status": "no_match", "reason_code": None, "noise": base["noise"]})  # wartości tylko przy available
    with pytest.raises(ValidationError):
        NoiseValue(source_kind="x", source_label="x", indicator="Ldn", scope="main", map_year=2017, overlap_sqm=1.0, overlap_share_pct=1.0)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        NoiseValue(source_kind="x", source_label="x", indicator="Lden", scope="main", map_year=2017, overlap_sqm=0.0, overlap_share_pct=1.0)  # pole przecięcia > 0


def test_noise_polygon_geometry_used_in_tests_is_a_real_polygon() -> None:
    assert isinstance(PARCEL, Polygon) and PARCEL.area == AREA
