"""Linie energetyczne z BDOT10k od końca do końca (#391): import prawdziwej klasy OT_SULN_L → PostGIS → orkiestrator → API →
odczyt historyczny → cache → raport PDF → pakiet audytowy ZIP.

Paczka powiatu 1261 z ``fixtures/source_contracts/bdot10k_base`` zawiera całą klasę OT_SULN_L (607 linii, bajty źródła bez
zmian). Wartości oczekiwane liczy test niezależnie od aplikacji: odczyt ``gml:posList`` (ElementTree) i odległości Shapely.
Działki korpusu leżą w Krakowie ponad kilometr od najbliższej linii, więc przypadek „linie są” używa syntetycznej działki
20 × 20 m postawionej przy prawdziwych liniach (położenie wybrane z danych źródła), a korpusowa działka pokazuje ``no_match``.
"""

from __future__ import annotations

import json
import zipfile
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from xml.etree import ElementTree

import pytest
from shapely.geometry import LineString, Point, box
from shapely.geometry.base import BaseGeometry
from sqlalchemy import text

from app.db.session import SessionLocal
from app.models.analysis import Analysis
from app.modules.analysis.application.bdot_ports import BdotIndexTimeout
from app.modules.analysis.composition import analyze_power_lines
from app.modules.analysis.domain.powerlines import INDICATIVE_STRIP_HALF_WIDTH_M, VOLTAGE_CLASS_BY_KIND
from app.modules.analysis.infrastructure.bdot_repository import PostgisBdotIndex
from app.schemas.optional_contexts import OPTIONAL_CONTEXTS_SCHEMA_VERSION
from app.schemas.power_lines import POWER_LINES_RESULT_SCHEMA_VERSION
from app.services import audit_package
from tests.bdot_support import FIXTURES_DIR, corpus_parcels, import_package, purge_bdot
from tests.test_audit_e2e import _catalog_with
from tests.test_bdot_context_e2e import KRAKOW, _analyze_parcel, _links, _members
from tests.test_terrain_e2e import CONTROL, _PREFIX, _pdf_text, _reread, client

pytestmark = pytest.mark.integration

BASE = Path(__file__).parent / "fixtures/source_contracts/bdot10k_base/1261/1261_GML.zip"
GML = "{http://www.opengis.net/gml/3.2}"
XLINK_TITLE = "{http://www.w3.org/1999/xlink}title"
# Środek 20 × 20 m działki: w promieniu 200 m są linie wszystkich trzech klas (najbliższa najwyższego napięcia, ok. 29 m).
PARCEL_CENTRE = (578594.885, 248437.41)
RADIUS = 200.0


@lru_cache(maxsize=1)
def reference_lines() -> list[tuple[str, str, str | None, LineString]]:
    """Linie OT_SULN_L odczytane bezpośrednio z GML (bez kodu aplikacji): lokalnyId, rodzaj, kategoria, oś."""
    with zipfile.ZipFile(BASE) as archive:
        name = next(item for item in archive.namelist() if item.endswith("__OT_SULN_L.xml"))
        root = ElementTree.fromstring(archive.read(name))
    rows = []
    for feature in root.iter():
        if not feature.tag.endswith("}OT_SULN_L"):
            continue
        local_id = kind = existence = None
        coordinates: list[float] = []
        for node in feature.iter():
            tag = node.tag.split("}")[1]
            if tag == "lokalnyId":
                local_id = node.text
            elif tag == "rodzaj":
                kind = node.attrib.get(XLINK_TITLE) or node.text
            elif tag == "kategoriaIstnienia":
                existence = node.attrib.get(XLINK_TITLE) or node.text
            elif tag == "posList":
                coordinates = [float(value) for value in (node.text or "").split()]
        assert local_id and kind and len(coordinates) >= 4
        rows.append((local_id, kind, existence, LineString(list(zip(coordinates[0::2], coordinates[1::2], strict=True)))))
    return rows


def synthetic_parcel() -> BaseGeometry:
    x, y = PARCEL_CENTRE
    return box(x - 10, y - 10, x + 10, y + 10)


def expected_lines(parcel: BaseGeometry, radius: float = RADIUS) -> list[dict]:
    """Oczekiwane linie w promieniu: odległość, klasa, długość osi w buforze — z danych źródła."""
    zone = parcel.buffer(radius)  # shapely: quad_segs=16, jak w zapytaniu PostGIS
    found = []
    for line_id, kind, existence, line in reference_lines():
        distance = float(line.distance(parcel))
        if existence == "eksploatowany" and distance <= radius:
            found.append({
                "id": line_id, "distance": distance, "class": VOLTAGE_CLASS_BY_KIND[kind], "kind": kind,
                "length": float(line.intersection(zone).length),
            })
    return sorted(found, key=lambda item: (round(item["distance"], 3), item["id"]))


@pytest.fixture
def release_with_lines(tmp_path: Path):
    with SessionLocal() as db:
        purge_bdot(db)
        outcome = import_package(db, "1261", tmp_path, package=BASE)
        assert outcome.status == "succeeded"
    try:
        yield
    finally:
        with SessionLocal() as db:
            purge_bdot(db)


def test_the_reference_lines_describe_the_whole_class_and_the_synthetic_parcel() -> None:
    assert len(reference_lines()) == 607
    near = expected_lines(synthetic_parcel())
    assert {item["class"] for item in near} == {"medium", "high", "extra_high"} and len(near) >= 6
    assert 25.0 < near[0]["distance"] < 35.0
    # Działki korpusu są daleko od linii: wynik „brak w promieniu” jest tu prawdziwy, nie zakładany.
    assert min(line.distance(corpus_parcels()[KRAKOW]) for *_rest, line in reference_lines()) > 1000.0


def test_postgis_search_matches_the_independent_gml_measurement(release_with_lines) -> None:
    parcel = synthetic_parcel()
    want = expected_lines(parcel)

    with SessionLocal() as db:
        outcome = analyze_power_lines(db, parcel)

    assert outcome.status == "available" and outcome.reason_code is None
    got = list(outcome.lines)
    assert [item.line_id for item in got] == [item["id"] for item in want]
    for line, ref in zip(got, want, strict=True):
        assert line.distance_m == pytest.approx(ref["distance"], abs=0.001)
        assert line.voltage_class == ref["class"] and line.kind == ref["kind"]
        assert line.length_in_radius_m == pytest.approx(ref["length"], abs=0.01)
        assert line.existence_category == "eksploatowany" and line.line_wkt
        assert line.within_indicative_strip is (line.distance_m <= INDICATIVE_STRIP_HALF_WIDTH_M[line.voltage_class])
    summary = outcome.summary
    assert summary is not None and summary.count == len(want)
    assert summary.nearest_distance_m == pytest.approx(want[0]["distance"], abs=0.01)
    for klass in ("medium", "high", "extra_high"):
        assert summary.by_class[klass] == sum(1 for item in want if item["class"] == klass)
    assert outcome.search_area_within_coverage is True and not outcome.truncated
    assert outcome.provenance.complete is True and outcome.release is not None and outcome.release.teryt_powiat == "1261"


def test_a_line_crossing_the_parcel_has_distance_zero_and_relation_intersects(release_with_lines) -> None:
    line_id, _kind, _existence, line = next(item for item in reference_lines() if item[1].endswith("średniego napięcia"))
    middle = line.interpolate(0.5, normalized=True)
    parcel = Point(middle.x, middle.y).buffer(5.0)

    with SessionLocal() as db:
        outcome = analyze_power_lines(db, parcel)

    nearest = outcome.lines[0]
    assert nearest.distance_m == 0.0 and nearest.relation == "intersects"
    assert outcome.summary is not None and outcome.summary.intersecting_count >= 1
    assert line_id in {item.line_id for item in outcome.lines if item.distance_m == 0.0}


def test_the_candidate_limit_keeps_the_nearest_lines_and_flags_truncation(release_with_lines, monkeypatch) -> None:
    monkeypatch.setattr("app.core.settings.settings.power_lines_candidate_limit", 3)
    parcel = synthetic_parcel()
    want = expected_lines(parcel)
    assert len(want) > 3

    with SessionLocal() as db:
        outcome = analyze_power_lines(db, parcel)

    assert outcome.truncated is True and [item.line_id for item in outcome.lines] == [item["id"] for item in want[:3]]
    assert outcome.summary is not None and outcome.summary.count == 3
    assert any("więcej niż 3 linii" in message for message in outcome.warnings)


def test_an_empty_covered_radius_is_no_match_for_a_corpus_parcel(release_with_lines) -> None:
    with SessionLocal() as db:
        outcome = analyze_power_lines(db, corpus_parcels()[KRAKOW])

    assert (outcome.status, outcome.reason_code) == ("no_match", "SEARCH_RADIUS_EXHAUSTED")
    assert outcome.lines == () and outcome.summary is not None and outcome.summary.count == 0
    assert outcome.summary.nearest_distance_m is None  # null, nie 0 m


def test_a_parcel_outside_the_imported_counties_is_no_coverage_not_no_lines(release_with_lines) -> None:
    with SessionLocal() as db:
        outcome = analyze_power_lines(db, CONTROL)

    assert (outcome.status, outcome.reason_code) == ("no_coverage", "OUTSIDE_COVERAGE")
    assert outcome.lines == () and outcome.summary is None


def test_a_release_without_the_class_is_no_coverage_with_the_class_reason(tmp_path) -> None:
    with SessionLocal() as db:
        purge_bdot(db)
        import_package(db, "1261", tmp_path, package=FIXTURES_DIR / "1261/1261_GML.zip")  # paczka bez OT_SULN_L
    try:
        with SessionLocal() as db:
            outcome = analyze_power_lines(db, synthetic_parcel())
    finally:
        with SessionLocal() as db:
            purge_bdot(db)

    assert (outcome.status, outcome.reason_code) == ("no_coverage", "POWER_LINES_NOT_IMPORTED")
    assert outcome.lines == () and outcome.summary is None and outcome.release is not None


def test_lines_that_are_not_in_operation_are_not_counted(release_with_lines) -> None:
    parcel = synthetic_parcel()
    want = expected_lines(parcel)
    with SessionLocal() as db:
        db.execute(
            text("UPDATE bdot_powerlines SET existence_category = 'w budowie' WHERE local_id = :id"), {"id": want[0]["id"]}
        )
        db.commit()
        outcome = analyze_power_lines(db, parcel)

    assert want[0]["id"] not in {item.line_id for item in outcome.lines}
    assert [item.line_id for item in outcome.lines] == [item["id"] for item in want[1:]]


def test_a_missing_partition_is_unavailable_not_no_match(release_with_lines) -> None:
    with SessionLocal() as db:
        db.execute(text("DELETE FROM bdot_powerlines"))
        db.commit()
        outcome = analyze_power_lines(db, synthetic_parcel())

    assert (outcome.status, outcome.reason_code) == ("unavailable", "EMPTY_PARTITION")
    assert outcome.summary is None


def test_a_query_timeout_is_unavailable_with_the_reason_code(release_with_lines) -> None:
    with patch.object(PostgisBdotIndex, "lines", side_effect=BdotIndexTimeout("x")), SessionLocal() as db:
        outcome = analyze_power_lines(db, synthetic_parcel())

    assert (outcome.status, outcome.reason_code) == ("unavailable", "QUERY_TIMEOUT")
    assert outcome.lines == () and outcome.summary is None and outcome.provenance.complete is False


# --- API, snapshot, cache, PDF, ZIP -------------------------------------------------------------------------


def test_power_lines_survive_api_db_reread_cache_pdf_and_zip(release_with_lines) -> None:
    identifier = f"{_PREFIX}PL_{uuid4().hex[:6]}"
    parcel = synthetic_parcel()
    want = expected_lines(parcel)

    first, _ = _analyze_parcel(identifier, parcel.wkt)

    assert first.status_code == 200
    body = first.json()
    section = body["power_lines"]
    assert section["status"] == "available" and section["schema_version"] == POWER_LINES_RESULT_SCHEMA_VERSION
    assert section["radius_m"] == RADIUS and section["distance_reference"] == "parcel_polygon_to_power_line_axis"
    assert [item["line_id"] for item in section["lines"]] == [item["id"] for item in want]
    assert section["lines"][0]["distance_m"] == pytest.approx(want[0]["distance"], abs=0.01)
    assert section["summary"]["count"] == len(want) and section["summary"]["nearest_distance_m"] == pytest.approx(want[0]["distance"], abs=0.01)
    assert section["lines"][0]["geometry_geojson"]["geometry"]["type"] in {"LineString", "MultiLineString"}
    assert "operatorem sieci" in section["interpretation_note"] and "orientacyjne" in section["strip_disclaimer"]
    assert section["source"]["source_id"] == "bdot10k" and len(section["source"]["artifact_sha256"]) == 64
    assert section["release"]["teryt_powiat"] == "1261"
    assert "legal" not in json.dumps(section).lower()
    # Sekcja informacyjna: nie wchodzi do macierzy jakości ani do kompletności.
    assert "power_lines" not in {item["section"] for item in body["section_quality"]["sections"]}
    assert "power_lines" not in {item["section"] for item in body["completeness"]["sections"]}
    analysis_id = body["analysis_id"]

    # PostGIS: pakiet opcjonalnych kontekstów i wersje kontraktu w kluczu cache.
    with SessionLocal() as db:
        saved = db.get(Analysis, analysis_id)
        assert saved.optional_contexts["power_lines"] == section
        assert f"+powerlines-v{POWER_LINES_RESULT_SCHEMA_VERSION}" in saved.result_contract_version
        assert f"+ctx-v{OPTIONAL_CONTEXTS_SCHEMA_VERSION}" in saved.result_contract_version

    # Odczyt historyczny i cache dają ten sam wynik bez ponownego liczenia.
    assert _reread(analysis_id)["power_lines"] == section
    again, nmt_calls = _analyze_parcel(identifier, parcel.wkt)
    assert again.status_code == 200 and nmt_calls == 0
    assert again.json()["analysis_id"] == analysis_id and again.json()["power_lines"] == section

    # PDF: tabele, klasa napięcia, zastrzeżenia.
    links = _links(analysis_id)
    pdf = client.get(links["report_url"])
    assert pdf.status_code == 200
    text_ = " ".join(_pdf_text(pdf.content).split())
    for needle in (
        "Linie energetyczne", "Tabela 7.6. Linie energetyczne w promieniu 200 m", "Tabela 7.7. Najbliższe linie energetyczne",
        "najwyższe napięcie", "średnie napięcie", "orientacyjne, nie zastępują uzgodnień z operatorem sieci",
        "nie zastępuje uzgodnień z operatorem sieci",
    ):
        assert needle in text_, needle

    # ZIP: warstwa pochodna z osiami, sekcja w analysis.json bez geometrii inline.
    members = _members(client.get(links["audit_package_url"]).content)
    assert "layers/power_lines.geojson" in members
    layer = json.loads(members["layers/power_lines.geojson"])
    assert {f["properties"]["line_id"] for f in layer["features"]} == {item["id"] for item in want}
    assert {f["properties"]["voltage_class"] for f in layer["features"]} == {"medium", "high", "extra_high"}
    analysis = json.loads(members["analysis.json"])["result"]["power_lines"]
    assert analysis["status"] == "available" and analysis["lines"][0]["geometry_geojson"] == {"moved_to_geojson_files": True}
    assert "audit-exporter/1.14.0" in members["README.md"].decode("utf-8")


def test_the_power_line_layer_is_copied_only_when_the_catalog_allows_redistribution(release_with_lines, monkeypatch) -> None:
    identifier = f"{_PREFIX}PL_{uuid4().hex[:6]}"
    response, _ = _analyze_parcel(identifier, synthetic_parcel().wkt)
    analysis_id = response.json()["analysis_id"]

    monkeypatch.setattr(audit_package, "_catalog", lambda: _catalog_with(bdot10k="forbidden"))
    members = _members(client.get(_links(analysis_id)["audit_package_url"]).content)

    assert "layers/power_lines.geojson" not in members
    omitted = json.dumps(json.loads(members["manifest.json"]))
    assert "power_lines" in omitted and "bdot10k" in omitted


def test_a_parcel_without_coverage_is_no_coverage_in_api_and_pdf_never_no_lines(release_with_lines) -> None:
    identifier = f"{_PREFIX}PL_{uuid4().hex[:6]}"

    response, _ = _analyze_parcel(identifier, CONTROL.wkt)  # Warszawa, a zaimportowano tylko powiat 1261

    assert response.status_code == 200
    section = response.json()["power_lines"]
    assert (section["status"], section["reason_code"]) == ("no_coverage", "OUTSIDE_COVERAGE")
    assert section["lines"] == [] and section["summary"] is None
    assert section["interpretation_note"]  # uwaga jest także przy braku danych
    links = _links(response.json()["analysis_id"])
    text_ = " ".join(_pdf_text(client.get(links["report_url"]).content).split())
    assert "Brak danych nie oznacza braku linii energetycznych" in text_
    assert "Tabela 7.6." not in text_.replace("Tabele 7.6–7.7", "")  # bez tabeli z wartościami nie wymyślamy zer
    members = _members(client.get(links["audit_package_url"]).content)
    assert "layers/power_lines.geojson" not in members


def test_a_corpus_parcel_shows_no_match_with_the_bounded_radius_wording(release_with_lines) -> None:
    identifier = f"{_PREFIX}PL_{uuid4().hex[:6]}"

    response, _ = _analyze_parcel(identifier, corpus_parcels()[KRAKOW].wkt)

    section = response.json()["power_lines"]
    assert (section["status"], section["reason_code"]) == ("no_match", "SEARCH_RADIUS_EXHAUSTED")
    assert section["lines"] == [] and section["summary"]["count"] == 0 and section["summary"]["nearest_distance_m"] is None
    text_ = " ".join(_pdf_text(client.get(_links(response.json()["analysis_id"])["report_url"]).content).split())
    assert "Tabela 7.6." not in text_.replace("Tabele 7.6–7.7", "")  # pusty promień: bez tabeli z zerami
    assert "nie znaleziono istniejących linii energetycznych BDOT10k" in text_ and "nie dowodzą braku linii" in text_


def test_a_failing_query_does_not_break_the_analysis(release_with_lines) -> None:
    identifier = f"{_PREFIX}PL_{uuid4().hex[:6]}"

    with patch.object(PostgisBdotIndex, "lines", side_effect=BdotIndexTimeout("x")):
        response, _ = _analyze_parcel(identifier, synthetic_parcel().wkt)

    assert response.status_code == 200  # żaden wyjątek źródła nie kończy się surowym 5xx
    body = response.json()
    section = body["power_lines"]
    assert (section["status"], section["reason_code"]) == ("unavailable", "QUERY_TIMEOUT")
    assert section["lines"] == [] and section["summary"] is None and section["source"]["manual_review_required"] is True
    assert body["road_context"]["status"] != "unavailable"  # inne sekcje BDOT10k nie są dotknięte
    assert any(item["code"].startswith("POWER_LINES_") and item["severity"] == "warning" for item in body["warnings"])


def test_the_feature_flag_makes_an_explicit_unavailable_section(release_with_lines, monkeypatch) -> None:
    monkeypatch.setattr("app.core.settings.settings.power_lines_enabled", False)
    response, _ = _analyze_parcel(f"{_PREFIX}PL_{uuid4().hex[:6]}", synthetic_parcel().wkt)

    section = response.json()["power_lines"]
    assert (section["status"], section["reason_code"]) == ("unavailable", "FEATURE_DISABLED")
    assert section["lines"] == [] and section["summary"] is None
