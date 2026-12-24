import asyncio
import gzip
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
import respx
from shapely import from_wkt
from shapely.geometry import Polygon

from app.core.settings import settings
from app.services import isok as isok_module
from app.services.gml import GmlFeature
from app.services.isok import (
    ISOK_MAX_ATTEMPTS,
    ISOK_SRS_NAME,
    ISOK_TYPE_NAME,
    IsokServiceUnavailableError,
    RiskFeature,
    _build_risk_feature,
    _classify_flood_probability,
    _flood_class,
    _parse_zone_response,
    fetch_flood_risks,
    fetch_flood_risk_section,
)

SQUARE_PARCEL = Polygon.from_bounds(500000, 200000, 500100, 200100)

# Strefa p=1% w całości wewnątrz działki (500020,200020)-(500080,200080).
MOCK_GML_ZONE_HIGH_OVERLAP = """<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:isok="http://isok.example/">
  <wfs:member>
    <isok:StrefaZagrozenia gml:id="f1">
      <isok:prawdopodobienstwo>1%</isok:prawdopodobienstwo>
      <isok:geometria>
        <gml:Polygon srsName="EPSG:2180">
          <gml:exterior>
            <gml:LinearRing>
              <gml:posList>500020 200020 500080 200020 500080 200080 500020 200080 500020 200020</gml:posList>
            </gml:LinearRing>
          </gml:exterior>
        </gml:Polygon>
      </isok:geometria>
    </isok:StrefaZagrozenia>
  </wfs:member>
</wfs:FeatureCollection>"""

# Strefa p=1% stykająca się dokładnie z krawędzią działki x=500100 — zero pola wspólnego.
MOCK_GML_ZONE_BOUNDARY_TOUCH = """<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:isok="http://isok.example/">
  <wfs:member>
    <isok:StrefaZagrozenia gml:id="f1">
      <isok:prawdopodobienstwo>1%</isok:prawdopodobienstwo>
      <isok:geometria>
        <gml:Polygon srsName="EPSG:2180">
          <gml:exterior>
            <gml:LinearRing>
              <gml:posList>500100 200000 500150 200000 500150 200100 500100 200100 500100 200000</gml:posList>
            </gml:LinearRing>
          </gml:exterior>
        </gml:Polygon>
      </isok:geometria>
    </isok:StrefaZagrozenia>
  </wfs:member>
</wfs:FeatureCollection>"""

# Strefa całkowicie rozłączna z działką.
MOCK_GML_ZONE_OUTSIDE = """<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:isok="http://isok.example/">
  <wfs:member>
    <isok:StrefaZagrozenia gml:id="f1">
      <isok:prawdopodobienstwo>1%</isok:prawdopodobienstwo>
      <isok:geometria>
        <gml:Polygon srsName="EPSG:2180">
          <gml:exterior>
            <gml:LinearRing>
              <gml:posList>500200 200000 500250 200000 500250 200050 500200 200050 500200 200000</gml:posList>
            </gml:LinearRing>
          </gml:exterior>
        </gml:Polygon>
      </isok:geometria>
    </isok:StrefaZagrozenia>
  </wfs:member>
</wfs:FeatureCollection>"""

# Strefa nakładająca się na działkę, ale bez rozpoznawalnego atrybutu prawdopodobieństwa.
MOCK_GML_ZONE_UNKNOWN_PROBABILITY = """<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:isok="http://isok.example/">
  <wfs:member>
    <isok:StrefaZagrozenia gml:id="f1">
      <isok:prawdopodobienstwo>nieznana</isok:prawdopodobienstwo>
      <isok:geometria>
        <gml:Polygon srsName="EPSG:2180">
          <gml:exterior>
            <gml:LinearRing>
              <gml:posList>500020 200020 500080 200020 500080 200080 500020 200080 500020 200020</gml:posList>
            </gml:LinearRing>
          </gml:exterior>
        </gml:Polygon>
      </isok:geometria>
    </isok:StrefaZagrozenia>
  </wfs:member>
</wfs:FeatureCollection>"""

# Strefa 50x50 pokrywająca dokładnie 25% powierzchni działki 100x100.
MOCK_GEOJSON_ZONE_MEDIUM = """{
  "type": "FeatureCollection",
  "features": [
    {
      "type": "Feature",
      "properties": {"prawdopodobienstwo": "10%"},
      "geometry": {
        "type": "Polygon",
        "coordinates": [[[500000, 200000], [500050, 200000], [500050, 200050], [500000, 200050], [500000, 200000]]]
      }
    }
  ]
}"""

EMPTY_GML = '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"></wfs:FeatureCollection>'
MALFORMED_GML = "<not><valid"

FETCHED_AT = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)
_CONTRACTS = Path(__file__).resolve().parent / "fixtures" / "source_contracts"


def _risks_from_zones(zones: list[GmlFeature]) -> list[RiskFeature]:
    risks = []
    for zone in zones:
        risk = _build_risk_feature(
            SQUARE_PARCEL, zone.geometry, zone.properties, "url", FETCHED_AT
        )
        if risk is not None:
            risks.append(risk)
    return risks


# --- Główne kryteria akceptacji ----------------------------------------------


def test_zone_fully_overlapping_parcel_with_p1_gets_severity_high() -> None:
    zones = _parse_zone_response(MOCK_GML_ZONE_HIGH_OVERLAP)
    result = _risks_from_zones(zones)

    assert len(result) == 1
    assert result[0].severity == "high"
    assert result[0].intersection_area_sqm > 0
    assert result[0].probability_class == "1%"


def test_zone_boundary_touch_gets_boundary_touch_warning_not_full_risk() -> None:
    zones = _parse_zone_response(MOCK_GML_ZONE_BOUNDARY_TOUCH)
    result = _risks_from_zones(zones)

    assert len(result) == 1
    assert result[0].severity == "low"
    assert result[0].intersection_area_sqm == pytest.approx(0.0, abs=1e-6)
    assert any("boundary_touch" in w for w in result[0].warnings)


def test_zone_outside_parcel_is_not_included_in_results() -> None:
    zones = _parse_zone_response(MOCK_GML_ZONE_OUTSIDE)
    result = _risks_from_zones(zones)

    assert result == []


def test_zone_medium_probability_10_percent() -> None:
    zones = _parse_zone_response(MOCK_GEOJSON_ZONE_MEDIUM)
    result = _risks_from_zones(zones)

    assert result[0].severity == "medium"


def test_zone_unknown_probability_gets_conservative_severity_and_warning() -> None:
    zones = _parse_zone_response(MOCK_GML_ZONE_UNKNOWN_PROBABILITY)
    result = _risks_from_zones(zones)

    assert result[0].severity == "medium"
    assert len(result[0].warnings) >= 1


def test_valid_empty_collection_returns_empty_list_not_exception() -> None:
    assert _parse_zone_response(EMPTY_GML) == []


def test_blank_response_is_unavailable_not_no_match() -> None:
    with pytest.raises(IsokServiceUnavailableError):
        _parse_zone_response("   ")


# --- Rozróżnienie wyjątek-vs-pusta-lista (critical_design_deviation) ---------


@pytest.mark.asyncio
@respx.mock
async def test_fetch_flood_risks_timeout_raises_isok_service_unavailable() -> None:
    respx.get(settings.isok_wfs_base_url).mock(
        side_effect=httpx.TimeoutException("timeout")
    )

    with pytest.raises(IsokServiceUnavailableError):
        await fetch_flood_risks(SQUARE_PARCEL)


@pytest.mark.asyncio
@respx.mock
async def test_fetch_flood_risks_http_500_raises_isok_service_unavailable() -> None:
    respx.get(settings.isok_wfs_base_url).mock(return_value=httpx.Response(500))

    with pytest.raises(IsokServiceUnavailableError):
        await fetch_flood_risks(SQUARE_PARCEL)


# Rzeczywista odpowiedź ISOK z 2026-10-27: wewnętrzny NPE GeoServera pod kodem HTTP 400.
_UPSTREAM_NPE_400 = (
    Path(__file__).parent / "fixtures" / "source_contracts" / "isok_proximity" / "upstream-npe-400.xml"
).read_text(encoding="utf-8")


@pytest.mark.asyncio
@respx.mock
async def test_upstream_npe_400_is_retried_and_the_next_response_is_used() -> None:
    route = respx.get(settings.isok_wfs_base_url).mock(
        side_effect=[
            httpx.Response(400, text=_UPSTREAM_NPE_400),
            httpx.Response(200, text=MOCK_GML_ZONE_HIGH_OVERLAP),
        ]
    )

    result = await fetch_flood_risks(SQUARE_PARCEL)

    assert route.call_count == 2
    assert len(result) == 1


@pytest.mark.asyncio
@respx.mock
async def test_persistent_upstream_npe_400_is_unavailable_never_an_empty_result() -> None:
    route = respx.get(settings.isok_wfs_base_url).mock(return_value=httpx.Response(400, text=_UPSTREAM_NPE_400))

    with pytest.raises(IsokServiceUnavailableError) as excinfo:
        await fetch_flood_risk_section(SQUARE_PARCEL)

    assert route.call_count == ISOK_MAX_ATTEMPTS  # ponowienia są ograniczone
    assert excinfo.value.reason_code == "SERVICE_HTTP_ERROR"
    assert excinfo.value.source_metadata is not None and excinfo.value.source_metadata.response_status == 400


@pytest.mark.asyncio
@respx.mock
async def test_other_http_400_is_a_client_error_and_is_not_retried() -> None:
    route = respx.get(settings.isok_wfs_base_url).mock(return_value=httpx.Response(400, text="Invalid BBOX"))

    with pytest.raises(IsokServiceUnavailableError):
        await fetch_flood_risks(SQUARE_PARCEL)

    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_two_consecutive_upstream_npe_400_are_survived_by_the_third_attempt() -> None:
    route = respx.get(settings.isok_wfs_base_url).mock(
        side_effect=[
            httpx.Response(400, text=_UPSTREAM_NPE_400),
            httpx.Response(400, text=_UPSTREAM_NPE_400),
            httpx.Response(200, text=MOCK_GML_ZONE_HIGH_OVERLAP),
        ]
    )

    section = await fetch_flood_risk_section(SQUARE_PARCEL)

    assert route.call_count == 3 == ISOK_MAX_ATTEMPTS
    assert len(section.features) == 1


@pytest.mark.asyncio
@respx.mock
async def test_fetch_flood_risks_malformed_response_raises_isok_service_unavailable_not_empty_list() -> None:
    respx.get(settings.isok_wfs_base_url).mock(
        return_value=httpx.Response(200, text=MALFORMED_GML)
    )

    with pytest.raises(IsokServiceUnavailableError):
        await fetch_flood_risks(SQUARE_PARCEL)


@pytest.mark.asyncio
@respx.mock
async def test_fetch_flood_risks_success_returns_risk_features_via_respx() -> None:
    respx.get(settings.isok_wfs_base_url).mock(
        return_value=httpx.Response(200, text=MOCK_GML_ZONE_HIGH_OVERLAP)
    )

    result = await fetch_flood_risks(SQUARE_PARCEL)

    assert len(result) == 1


@pytest.mark.asyncio
@respx.mock
async def test_fetch_flood_risks_sends_bbox_with_epsg2180() -> None:
    route = respx.get(settings.isok_wfs_base_url).mock(
        return_value=httpx.Response(200, text=MOCK_GML_ZONE_HIGH_OVERLAP)
    )

    await fetch_flood_risks(SQUARE_PARCEL)

    assert "EPSG:2180" in route.calls.last.request.url.params["bbox"]
    assert route.calls.last.request.url.params["bbox"].startswith(
        "499000.0,199000.0,501100.0,201100.0"
    )


@pytest.mark.asyncio
@respx.mock
async def test_nearest_base_q100_distance_is_measured_from_parcel_polygon() -> None:
    payload = MOCK_GML_ZONE_OUTSIDE.replace(
        "<isok:prawdopodobienstwo>1%</isok:prawdopodobienstwo>",
        "<isok:qualitativeLikelihood>scenariusz Q 1% (raz na 100 lat)</isok:qualitativeLikelihood>"
        "<isok:returnPeriod>100</isok:returnPeriod>",
    )
    payload = payload.replace("500200 200000", "500264 200000").replace(
        "500250 200000", "500300 200000"
    ).replace("500250 200050", "500300 200050").replace(
        "500200 200050", "500264 200050"
    )
    respx.get(settings.isok_wfs_base_url).mock(
        return_value=httpx.Response(200, text=payload)
    )

    section = await fetch_flood_risk_section(SQUARE_PARCEL)

    q100 = next(item for item in section.proximities if item.category == "q100")
    assert q100.status == "near"
    assert q100.distance_m == pytest.approx(164.0)
    assert section.features[0].flood_class == "q100"


def test_levee_failure_scenario_is_not_classified_as_base_q100() -> None:
    assert (
        _flood_class(
            {
                "qualitativeLikelihood": (
                    "scenariusz calkowitego zniszczenia walu "
                    "przeciwpowodziowego przy przeplywie Q 1%"
                ),
                "returnPeriod": "100",
            }
        )
        is None
    )


@pytest.mark.asyncio
@respx.mock
async def test_fetch_flood_risks_empty_bbox_response_returns_empty_list_no_exception() -> None:
    respx.get(settings.isok_wfs_base_url).mock(
        return_value=httpx.Response(200, text=EMPTY_GML)
    )

    result = await fetch_flood_risks(SQUARE_PARCEL)

    assert result == []


# --- Klasyfikacja prawdopodobieństwa -----------------------------------------


def test_classify_flood_probability_1_percent_is_high() -> None:
    assert _classify_flood_probability({"prawdopodobienstwo": "1%"}) == (
        "1%",
        "high",
        None,
    )


def test_classify_flood_probability_10_percent_is_medium_not_high() -> None:
    # Regresja przeciw fałszywemu dopasowaniu substring '1%' wewnątrz '10%'.
    assert _classify_flood_probability({"prawdopodobienstwo": "10%"})[1] == "medium"


def test_classify_flood_probability_0_2_percent_is_low() -> None:
    assert _classify_flood_probability({"prawdopodobienstwo": "0,2%"})[1] == "low"


def test_classify_flood_probability_missing_attribute_returns_none_and_conservative_severity() -> None:
    result = _classify_flood_probability({})

    assert result[0] is None
    assert result[1] == "medium"
    assert result[2] is not None


# --- _build_risk_feature -------------------------------------------------------


def test_build_risk_feature_disjoint_returns_none() -> None:
    disjoint_zone = Polygon.from_bounds(500200, 200000, 500250, 200050)

    result = _build_risk_feature(SQUARE_PARCEL, disjoint_zone, {}, "url", FETCHED_AT)

    assert result is None


def test_risk_feature_area_ratio_calculated_correctly() -> None:
    # Strefa pokrywająca dokładnie 25% powierzchni działki (50x50 z 100x100).
    zone = Polygon.from_bounds(500000, 200000, 500050, 200050)

    result = _build_risk_feature(
        SQUARE_PARCEL, zone, {"prawdopodobienstwo": "1%"}, "url", FETCHED_AT
    )

    assert result is not None
    assert result.area_ratio == pytest.approx(0.25, abs=0.01)


def test_risk_feature_has_source_metadata_isok() -> None:
    zone = Polygon.from_bounds(500000, 200000, 500050, 200050)

    result = _build_risk_feature(
        SQUARE_PARCEL, zone, {"prawdopodobienstwo": "1%"}, "url", FETCHED_AT
    )

    assert result is not None
    assert result.source_metadata.source_name == "ISOK"


def test_risk_feature_is_dataclass_instance() -> None:
    zone = Polygon.from_bounds(500000, 200000, 500050, 200050)

    result = _build_risk_feature(
        SQUARE_PARCEL, zone, {"prawdopodobienstwo": "1%"}, "url", FETCHED_AT
    )

    assert isinstance(result, RiskFeature)


# --- Kontrakt realnej usługi INSPIRE (potwierdzony 2026-07-30) ----------------


@pytest.mark.asyncio
@respx.mock
async def test_fetch_requests_hazard_area_layer_and_projected_srs() -> None:
    """Bez jawnego srsName usługa zwróciłaby geometrię w stopniach (EPSG:4258).

    Serwer akceptuje wyłącznie formę URN — skrót ``EPSG:2180`` powoduje HTTP 500,
    dlatego kształt tego parametru jest częścią kontraktu, nie kosmetyką.
    """
    route = respx.get(settings.isok_wfs_base_url).mock(
        return_value=httpx.Response(200, text=EMPTY_GML)
    )

    await fetch_flood_risks(SQUARE_PARCEL)

    params = route.calls.last.request.url.params
    assert params["typeNames"] == ISOK_TYPE_NAME == "nz-core:HazardArea"
    assert params["srsName"] == ISOK_SRS_NAME
    assert params["srsName"].startswith("urn:ogc:def:crs:EPSG:")


def test_real_getfeature_fixture_parsed_with_swapped_axes_and_holes() -> None:
    """Realna cecha ma srsName w formie HTTP, czyli kolejność (northing, easting).

    Współrzędne w fixture to 374871..374899 (northing) i 698899..698907 (easting),
    więc po sprowadzeniu do konwencji systemu easting musi być pierwszą osią.
    Cecha ma też pierścienie wewnętrzne, które muszą trafić do geometrii.
    """
    payload = (_CONTRACTS / "isok_getfeature.xml").read_text(encoding="utf-8")

    zones = _parse_zone_response(payload)

    assert len(zones) == 1
    minx, miny, maxx, maxy = zones[0].geometry.bounds
    assert 698890 <= minx <= 698910
    assert 374860 <= miny <= 374910
    assert 698890 <= maxx <= 698910
    assert 374860 <= maxy <= 374910
    assert len(zones[0].geometry.interiors) == 2


def test_real_getfeature_fixture_classifies_probability_from_inspire_field() -> None:
    payload = (_CONTRACTS / "isok_getfeature.xml").read_text(encoding="utf-8")

    zones = _parse_zone_response(payload)
    probability_class, severity, warning = _classify_flood_probability(
        zones[0].properties
    )

    assert probability_class == "scenariusz Q 0,2% (raz na 500 lat)"
    assert severity == "low"
    assert warning is None


def test_gora_kalwaria_q10_measurement_from_frozen_real_geometry_evidence() -> None:
    evidence = json.loads(
        (_CONTRACTS / "isok_proximity" / "gora-kalwaria-q10.json").read_text(
            encoding="utf-8"
        )
    )
    parcel = from_wkt(evidence["parcel_wkt_epsg2180"])
    nearest_hazard_point = from_wkt(
        evidence["nearest_q10"]["nearest_point_on_hazard_wkt"]
    )

    assert evidence["parcel_identifier"] == "141801_4.0701.23/8"
    assert parcel.distance(nearest_hazard_point) == pytest.approx(
        evidence["nearest_q10"]["distance_m"], abs=1e-9
    )
    assert evidence["nearest_q10"]["distance_m"] == pytest.approx(164.0, abs=5.0)
    assert evidence["nearest_q10"]["return_period_years"] == 10


def test_probability_ignores_inconsistent_numeric_field() -> None:
    """probabilityOfOccurrence bywa 0.02 dla scenariusza 0,2% — nie używamy go.

    Klasyfikacja opiera się na tekście qualitativeLikelihood, więc niespójna
    wartość liczbowa nie może zmienić wyniku.
    """
    properties = {
        "qualitativeLikelihood": "scenariusz Q 1% (raz na 100 lat)",
        "probabilityOfOccurrence": "0.02",
        "returnPeriod": "100.0",
    }

    assert _classify_flood_probability(properties)[1] == "high"


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("scenariusz Q 10% (raz na 10 lat)", "medium"),
        ("scenariusz Q 1% (raz na 100 lat)", "high"),
        ("scenariusz Q 0,2% (raz na 500 lat)", "low"),
    ],
)
def test_real_inspire_scenarios_map_to_expected_severity(
    scenario: str, expected: str
) -> None:
    assert _classify_flood_probability({"qualitativeLikelihood": scenario})[1] == (
        expected
    )


def test_return_period_is_used_when_scenario_text_is_unrecognized() -> None:
    properties = {"qualitativeLikelihood": "brak opisu", "returnPeriod": "100.0"}

    _, severity, warning = _classify_flood_probability(properties)

    assert severity == "high"
    assert warning is None


@pytest.mark.asyncio
@respx.mock
async def test_fetch_exception_report_http_200_raises_not_empty_list() -> None:
    """Usługi WFS zgłaszają błędy statusem 200, więc raise_for_status milczy."""
    payload = (_CONTRACTS / "gdos_exception_report.xml").read_text(encoding="utf-8")
    respx.get(settings.isok_wfs_base_url).mock(
        return_value=httpx.Response(200, text=payload)
    )

    with pytest.raises(IsokServiceUnavailableError):
        await fetch_flood_risks(SQUARE_PARCEL)


@pytest.mark.asyncio
@respx.mock
async def test_fetch_unexpected_crs_raises_instead_of_silent_miss() -> None:
    """Geometria w innym układzie nie może cicho dać "brak zagrożenia"."""
    payload = """<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:nz="http://inspire.example/">
  <wfs:member>
    <nz:HazardArea>
      <nz:geometry>
        <gml:Polygon srsName="urn:ogc:def:crs:EPSG::4258">
          <gml:exterior><gml:LinearRing><gml:posList>52.2 21.0 52.3 21.0 52.3 21.1 52.2 21.1 52.2 21.0</gml:posList></gml:LinearRing></gml:exterior>
        </gml:Polygon>
      </nz:geometry>
    </nz:HazardArea>
  </wfs:member>
</wfs:FeatureCollection>"""
    respx.get(settings.isok_wfs_base_url).mock(
        return_value=httpx.Response(200, text=payload)
    )

    with pytest.raises(IsokServiceUnavailableError):
        await fetch_flood_risks(SQUARE_PARCEL)


# --- Odpowiedzi większe niż limit: filtr przecięcia i stronicowanie ----------

_Q100 = "scenariusz Q 1% (raz na 100 lat)"


def _collection(members: list[str], matched: int | str | None = None, returned: int | None = None) -> str:
    matched = len(members) if matched is None else matched
    returned = len(members) if returned is None else returned
    return (
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:nz="http://inspire.example/" '
        f'numberMatched="{matched}" numberReturned="{returned}">{"".join(members)}</wfs:FeatureCollection>'
    )


def _member(feature_id: str, minx: float = 500020) -> str:
    """Kwadrat 40 x 40 m; domyślnie wewnątrz działki ``SQUARE_PARCEL``."""
    ring = f"{minx} 200020 {minx + 40} 200020 {minx + 40} 200060 {minx} 200060 {minx} 200020"
    return (
        f'<wfs:member><nz:HazardArea gml:id="{feature_id}">'
        f"<nz:qualitativeLikelihood>{_Q100}</nz:qualitativeLikelihood><nz:returnPeriod>100</nz:returnPeriod>"
        '<nz:geometry><gml:Polygon srsName="EPSG:2180"><gml:exterior><gml:LinearRing>'
        f"<gml:posList>{ring}</gml:posList>"
        "</gml:LinearRing></gml:exterior></gml:Polygon></nz:geometry></nz:HazardArea></wfs:member>"
    )


class _IsokStub:
    """Imituje usługę: ``bbox``, ``filter`` i strony ``count``/``startIndex``."""

    def __init__(self, members: list[str], *, bbox: str | None = None) -> None:
        self.members = members
        self.bbox = bbox
        self.requests: list[httpx.QueryParams] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        self.requests.append(params)
        if "bbox" in params:
            body = self.bbox if self.bbox is not None else _collection(self.members)
        else:
            start, count = int(params["startIndex"]), int(params["count"])
            body = _collection(self.members[start : start + count], matched=len(self.members))
        return httpx.Response(200, text=body)


def _limit(monkeypatch: pytest.MonkeyPatch, features: float) -> None:
    """Limit mieszczący podaną liczbę cech testowych (z nagłówkiem kolekcji)."""
    size = len(_collection([]).encode()) + int(features * len(_member("x0").encode()))
    monkeypatch.setattr(isok_module, "ISOK_MAX_RESPONSE_BYTES", size)


_HUGE_BBOX = _collection([_member(f"far{i}", 600000) for i in range(30)])


@pytest.mark.asyncio
@respx.mock
async def test_oversized_bbox_response_uses_geometry_intersects_filter(monkeypatch: pytest.MonkeyPatch) -> None:
    _limit(monkeypatch, 3)
    stub = _IsokStub([_member("a")], bbox=_HUGE_BBOX)
    respx.get(settings.isok_wfs_base_url).mock(side_effect=stub)

    section = await fetch_flood_risk_section(SQUARE_PARCEL)

    assert [item.feature_id for item in section.features] == ["a"]
    assert section.features[0].intersection_area_sqm == pytest.approx(1600.0)
    assert len(stub.requests) == 2
    query = stub.requests[1]
    assert "bbox" not in query and (query["startIndex"], query["count"]) == ("0", "4")
    # Okno z zapasem 10 m, osie w kolejności (N, E) zgodnie z URN.
    assert "<fes:Intersects><fes:ValueReference>nz-core:geometry</fes:ValueReference>" in query["filter"]
    assert f'srsName="{ISOK_SRS_NAME}"' in query["filter"]
    assert (
        "<gml:posList>198990.000 498990.000 198990.000 501110.000 201110.000 501110.000 "
        "201110.000 498990.000 198990.000 498990.000</gml:posList>"
    ) in query["filter"]
    assert section.source_metadata.source_version.endswith("; fes:Intersects, stron: 1")
    assert "filter=" in section.source_metadata.source_url
    assert section.source_metadata.artifact_sha256 == hashlib.sha256(_collection([_member("a")]).encode()).hexdigest()


@pytest.mark.asyncio
@respx.mock
async def test_pages_are_collected_completely_and_hashed_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    _limit(monkeypatch, 2.5)
    members = [_member(f"z{i}") for i in range(7)]
    stub = _IsokStub(members, bbox=_HUGE_BBOX)
    respx.get(settings.isok_wfs_base_url).mock(side_effect=stub)

    section = await fetch_flood_risk_section(SQUARE_PARCEL)

    assert [item.feature_id for item in section.features[:7]] == [f"z{i}" for i in range(7)]
    pages = [(int(q["startIndex"]), int(q["count"])) for q in stub.requests if "startIndex" in q]
    # Za duża strona (4) jest dzielona na pół i ponawiana od tej samej pozycji.
    assert pages == [(0, 4), (0, 2), (2, 2), (4, 2), (6, 2)]
    bodies = "".join(_collection(members[i : i + 2], matched=7) for i in (0, 2, 4, 6))
    assert section.source_metadata.artifact_sha256 == hashlib.sha256(bodies.encode()).hexdigest()
    assert section.source_metadata.source_version.endswith("; fes:Intersects, stron: 4")
    assert "startIndex" not in section.source_metadata.source_url


@pytest.mark.asyncio
@respx.mock
async def test_bbox_response_truncated_by_server_is_not_accepted_as_complete() -> None:
    """``CountDefault`` = 100: brak reszty nie może wyglądać jak brak zagrożenia."""
    stub = _IsokStub([_member("a")], bbox=_collection([], matched=1, returned=0))
    respx.get(settings.isok_wfs_base_url).mock(side_effect=stub)

    result = await fetch_flood_risks(SQUARE_PARCEL)

    assert [item.feature_id for item in result] == ["a"]


@pytest.mark.parametrize(
    "page",
    [
        _collection([_member("z0")], matched=3),  # krótsza strona niż zapowiedziana
        _collection([], matched=3, returned=0),  # pusta strona przed końcem
        _collection([_member("z0"), _member("z0"), _member("z1")], matched=3),  # powtórzony obiekt
        _collection([_member("z0"), _member("z1"), _member("z2")], matched="unknown"),
        _collection([_member("z0"), _member("z1"), _member("z2"), _member("z3")], matched=101),
        _collection([_member("z0"), _member("z1"), "<wfs:member><nz:HazardArea/></wfs:member>"], matched=3),
        "",
    ],
    ids=["short", "empty", "duplicate", "unknown-total", "too-many", "no-geometry", "blank"],
)
@pytest.mark.asyncio
@respx.mock
async def test_incomplete_pages_raise_instead_of_partial_result(
    page: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _limit(monkeypatch, 4.5)

    def handler(request: httpx.Request) -> httpx.Response:
        if "startIndex" in request.url.params:
            return httpx.Response(200, text=page)
        return httpx.Response(200, text=_HUGE_BBOX)

    respx.get(settings.isok_wfs_base_url).mock(side_effect=handler)

    with pytest.raises(IsokServiceUnavailableError) as excinfo:
        await fetch_flood_risk_section(SQUARE_PARCEL)

    assert excinfo.value.reason_code == "INVALID_RESPONSE"


@pytest.mark.asyncio
@respx.mock
async def test_intersects_without_features_is_a_checked_empty_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """Duży ``bbox`` z samych dalekich stref: filtr geometrii zwraca jawne 0."""
    _limit(monkeypatch, 3)
    stub = _IsokStub([], bbox=_HUGE_BBOX)
    respx.get(settings.isok_wfs_base_url).mock(side_effect=stub)

    section = await fetch_flood_risk_section(SQUARE_PARCEL)

    assert section.features == []
    assert [item.status for item in section.proximities] == ["none_within_radius"] * 3
    assert section.source_metadata.manual_review_required is False


@pytest.mark.asyncio
@respx.mock
async def test_changing_total_between_pages_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    _limit(monkeypatch, 2.5)
    members = [_member(f"z{i}") for i in range(4)]

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if "startIndex" not in params:
            return httpx.Response(200, text=_HUGE_BBOX)
        start, count = int(params["startIndex"]), int(params["count"])
        return httpx.Response(200, text=_collection(members[start : start + count], matched=4 + start))

    respx.get(settings.isok_wfs_base_url).mock(side_effect=handler)

    with pytest.raises(IsokServiceUnavailableError):
        await fetch_flood_risk_section(SQUARE_PARCEL)


@pytest.mark.asyncio
@respx.mock
async def test_single_feature_over_the_limit_fails_explicitly(monkeypatch: pytest.MonkeyPatch) -> None:
    _limit(monkeypatch, 0.5)
    stub = _IsokStub([_member("a")])
    respx.get(settings.isok_wfs_base_url).mock(side_effect=stub)

    with pytest.raises(IsokServiceUnavailableError) as excinfo:
        await fetch_flood_risk_section(SQUARE_PARCEL)

    assert excinfo.value.reason_code == "INVALID_RESPONSE"
    assert [q.get("count") for q in stub.requests] == [None, "4", "2", "1"]


@pytest.mark.asyncio
@respx.mock
async def test_limit_counts_decompressed_bytes_and_stops_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isok_module, "ISOK_MAX_RESPONSE_BYTES", 1_000)
    read: list[int] = []

    async def chunks():
        for index in range(50):
            read.append(index)
            yield b"x" * 600

    respx.get(settings.isok_wfs_base_url).mock(side_effect=lambda request: httpx.Response(200, content=chunks()))

    with pytest.raises(IsokServiceUnavailableError):
        await fetch_flood_risk_section(SQUARE_PARCEL)

    # bbox i strony 4, 2, 1: każda przerwana po dwóch porcjach.
    assert len(read) == 8

    compressed = gzip.compress(_collection([_member(f"z{i}") for i in range(20)]).encode())
    assert len(compressed) < 1_000
    respx.get(settings.isok_wfs_base_url).mock(
        return_value=httpx.Response(200, content=compressed, headers={"content-encoding": "gzip"})
    )
    with pytest.raises(IsokServiceUnavailableError, match="przekracza limit"):
        await fetch_flood_risk_section(SQUARE_PARCEL)


@pytest.mark.asyncio
@respx.mock
async def test_http_500_is_retried_and_the_next_response_is_used() -> None:
    route = respx.get(settings.isok_wfs_base_url).mock(
        side_effect=[httpx.Response(500), httpx.Response(200, text=MOCK_GML_ZONE_HIGH_OVERLAP)]
    )

    result = await fetch_flood_risks(SQUARE_PARCEL)

    assert route.call_count == 2
    assert len(result) == 1


@pytest.mark.asyncio
@respx.mock
async def test_section_deadline_ends_with_timeout_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isok_module, "ISOK_SECTION_DEADLINE_S", 0.05)

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200, text=EMPTY_GML)

    respx.get(settings.isok_wfs_base_url).mock(side_effect=slow)

    with pytest.raises(IsokServiceUnavailableError) as excinfo:
        await fetch_flood_risk_section(SQUARE_PARCEL)

    assert excinfo.value.reason_code == "SERVICE_TIMEOUT"
    assert excinfo.value.source_metadata.manual_review_required is True
