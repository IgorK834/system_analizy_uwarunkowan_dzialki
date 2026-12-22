"""#322: strefy ochronne od końca do końca — analiza → API → PostGIS → odczyt historyczny → cache → PDF → pakiet audytowy ZIP.

CPK odpowiada zamrożonymi, rzeczywistymi odpowiedziami WFS (podmiana wywołania sieciowego), cmentarze pochodzą z zaimportowanego
wydania BDOT10k powiatu Legnica, a status uzdrowiskowy z migawki rejestru Ministra Zdrowia.
"""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from shapely import from_wkt

from app.core.settings import settings
from app.db.session import SessionLocal
from app.models.analysis import Analysis
from app.modules.analysis.application.special_zones import analyze_cpk
from app.services import audit_package
from tests.bdot_support import import_package, purge_bdot
from tests.special_zones_support import case_wkt, cpk_source
from tests.test_audit_e2e import _catalog_with
from tests.test_bdot_context_e2e import _analyze_parcel, _links, _members
from tests.test_special_zones_cemeteries import PARCELS, package
from tests.test_terrain_e2e import _PREFIX, _pdf_text, _reread, client  # noqa: F401 - fixtures pytest

pytestmark = pytest.mark.integration

CPK_CASE = "baranow_zaby_83"
IDENTIFIER_PREFIX = f"{_PREFIX}SZ_"


def patch_cpk(monkeypatch: pytest.MonkeyPatch, case: str, overrides: dict | None = None) -> None:
    monkeypatch.setattr(settings, "special_zones_enabled", True)  # testy domyślnie nie odpytują CPK (conftest)
    def fake(parcel_wkt, **_kw):  # type: ignore[no-untyped-def]
        source, _ = cpk_source(case, overrides)
        return analyze_cpk(source, parcel_wkt, radius_m=float(settings.special_zones_cpk_radius_m), candidate_limit=int(settings.special_zones_candidate_limit))

    monkeypatch.setattr("app.services.optional_contexts.analyze_special_zones_cpk_section", fake)


@pytest.fixture()
def legnica_release(tmp_path):  # type: ignore[no-untyped-def]
    with SessionLocal() as db:
        purge_bdot(db)
        import_package(db, "0262", tmp_path, package=package("0262"))
    try:
        yield
    finally:
        with SessionLocal() as db:
            purge_bdot(db)


def legnica_parcel_wkt() -> str:
    return from_wkt(PARCELS["legnica_200"]["parcel_wkt"]).wkt


def test_cpk_and_missing_bdot_release_survive_api_db_reread_cache_pdf_and_zip(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_cpk(monkeypatch, CPK_CASE)
    identifier = f"{IDENTIFIER_PREFIX}{uuid4().hex[:6]}"
    wkt = case_wkt(CPK_CASE)
    with SessionLocal() as db:
        purge_bdot(db)

    first, _ = _analyze_parcel(identifier, wkt)

    assert first.status_code == 200
    body = first.json()
    zones = body["special_zones"]
    assert zones["schema_version"] == "1.0" and zones["status"] == "available"
    assert zones["positional_tolerance_m"] == 10.0 and zones["distance_rounding_m"] == 10.0
    cpk = zones["cpk"]
    assert cpk["status"] == "available" and cpk["source"]["source_id"] == "cpk_wfs" and len(cpk["source"]["artifact_sha256"]) == 64
    by_kind = {item["kind"]: item for item in cpk["items"]}
    assert by_kind["pre_emption"]["relation"] == "within_or_near" and by_kind["pre_emption"]["distance_m"] is None
    assert cpk["summary"]["pre_emption_within_or_near"] is True and by_kind["pre_emption"]["geometry_geojson"]["geometry"]["type"] in {"Polygon", "MultiPolygon"}
    assert all("area" not in json.dumps(item).lower() for item in cpk["items"])  # żadnych m² ani procentów przecięcia
    cemeteries, spa, closed = zones["cemeteries"], zones["spa"], zones["closed_areas"]
    assert cemeteries["status"] == "no_coverage" and cemeteries["items"] == [] and cemeteries["summary"] is None  # brak wydania: nie „brak cmentarza”
    assert spa["status"] == "unknown" and spa["reason_code"] == "SPECIAL_ZONES_SPA_COMMUNE_UNKNOWN"  # identyfikator testowy nie jest kodem działki
    assert closed["status"] == "no_coverage" and closed["reason_code"] == "SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE"
    assert {"aviation_zones", "closed_areas"} <= set(zones["not_covered"])
    assert "legal" not in json.dumps(zones).lower().replace("legal_basis", "")

    quality = {item["section"]: item for item in body["section_quality"]["sections"]}
    assert quality["special_zones_cpk"]["source_id"] == "cpk_wfs" and quality["special_zones_cpk"]["status"] == "available"
    assert quality["special_zones_cemeteries"]["status"] == "no_coverage"
    assert quality["special_zones_cpk"]["freshness"]["state"] in {"fresh", "unknown", "not_applicable"}
    states = {item["section"]: item["state"] for item in body["completeness"]["sections"] if item["section"].startswith("special_zones")}
    assert states == {"special_zones_cpk": "checked", "special_zones_cemeteries": "out_of_scope", "special_zones_spa": "out_of_scope"}  # bez wydania / gminy: poza zakresem, nie „brak”
    analysis_id = body["analysis_id"]

    with SessionLocal() as db:
        saved = db.get(Analysis, analysis_id)
        assert saved.optional_contexts["special_zones"] == zones and "+zones-v1.0" in saved.result_contract_version

    assert _reread(analysis_id)["special_zones"] == zones
    again, _ = _analyze_parcel(identifier, wkt)
    assert again.status_code == 200 and again.json()["analysis_id"] == analysis_id and again.json()["special_zones"] == zones

    links = _links(analysis_id)
    pdf = client.get(links["report_url"])
    assert pdf.status_code == 200
    text_ = " ".join(_pdf_text(pdf.content).split())
    for needle in ("Strefy ochronne i ograniczenia specjalne", "Tabela 5.10.", "Tabela 5.11.", "tereny zamknięte", "tolerancji", "±10 m"):
        assert needle.lower() in text_.lower(), needle

    members = _members(client.get(links["audit_package_url"]).content)
    assert "layers/special_zones_cpk.geojson" in members and "layers/special_zones_cemeteries.geojson" not in members
    layer = json.loads(members["layers/special_zones_cpk.geojson"])
    assert {f["properties"]["kind"] for f in layer["features"]} == set(by_kind)
    analysis = json.loads(members["analysis.json"])["result"]["special_zones"]
    assert analysis["cpk"]["items"][0]["geometry_geojson"] == {"moved_to_geojson_files": True}
    assert "audit-exporter/1.13.0" in members["README.md"].decode("utf-8")


def test_the_cpk_layer_is_copied_only_when_the_catalog_allows_it(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_cpk(monkeypatch, CPK_CASE)
    response, _ = _analyze_parcel(f"{IDENTIFIER_PREFIX}{uuid4().hex[:6]}", case_wkt(CPK_CASE))
    analysis_id = response.json()["analysis_id"]

    monkeypatch.setattr(audit_package, "_catalog", lambda: _catalog_with(cpk_wfs="forbidden"))
    members = _members(client.get(_links(analysis_id)["audit_package_url"]).content)

    assert "layers/special_zones_cpk.geojson" not in members
    assert "cpk_wfs" in json.dumps(json.loads(members["manifest.json"]))


def test_cemeteries_from_the_release_and_a_cpk_failure_are_independent(monkeypatch: pytest.MonkeyPatch, legnica_release) -> None:
    from app.modules.imports.composition import OgcTransportError
    from app.shared.provenance import Provenance

    patch_cpk(monkeypatch, CPK_CASE, {layer: OgcTransportError("Przekroczono limit czasu", source=Provenance(source_id="cpk_wfs")) for layer in (
        "Zakazy_inwestycyjne_sz", "Zakazy_inwestycyjne", "Prawo_wykonywania_badan", "Plany_Rezerwacji_Terenu")})
    response, _ = _analyze_parcel(f"{IDENTIFIER_PREFIX}{uuid4().hex[:6]}", legnica_parcel_wkt())

    assert response.status_code == 200
    body = response.json()
    zones = body["special_zones"]
    assert zones["cpk"]["status"] == "unavailable" and zones["cpk"]["summary"] is None and zones["cpk"]["items"] == []
    assert zones["cpk"]["reason_code"] == "SPECIAL_ZONES_CPK_SERVICE_TIMEOUT"
    cemeteries = zones["cemeteries"]
    assert cemeteries["status"] == "available" and cemeteries["summary"]["near_state"] == "beyond" and cemeteries["summary"]["presence_state"] == "within"
    assert all(item["relation"] == "outside" and item["distance_m"] % 10 == 0 for item in cemeteries["items"])
    assert zones["status"] == "available"  # najlepszy status podwarstw; niedostępna podwarstwa jest widoczna osobno
    assert any(w["code"].startswith("SPECIAL_ZONES_") for w in body["warnings"])
    links = _links(body["analysis_id"])
    text_ = " ".join(_pdf_text(client.get(links["report_url"]).content).split())
    assert "Tabela 5.12." in text_ and "Brak danych nie oznacza braku" in text_ or "nie oznacza braku" in text_
    members = _members(client.get(links["audit_package_url"]).content)
    assert "layers/special_zones_cemeteries.geojson" in members and "layers/special_zones_cpk.geojson" not in members


def test_the_feature_flag_makes_an_explicit_disabled_section(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "special_zones_enabled", False)
    response, _ = _analyze_parcel(f"{IDENTIFIER_PREFIX}{uuid4().hex[:6]}", case_wkt(CPK_CASE))
    zones = response.json()["special_zones"]
    assert response.status_code == 200 and zones["status"] == "unavailable" and zones["reason_code"] == "FEATURE_DISABLED"
    assert zones["cpk"] is None and zones["cemeteries"] is None
