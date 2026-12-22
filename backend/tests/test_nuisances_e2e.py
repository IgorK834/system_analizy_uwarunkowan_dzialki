"""#319: zagrożenia i uciążliwości od końca do końca — analiza → API → PostGIS → odczyt historyczny → cache → PDF → pakiet audytowy ZIP.

Baza Azbestowa odpowiada zamrożonymi, rzeczywistymi odpowiedziami WFS (podmiana wywołania sieciowego); hałas i powietrze nie są odpytywane (klasy
dodatkowe są w testach wyłączone), więc podsekcje je odnotowujące mają jawny status „niedostępne”.
"""

from __future__ import annotations

import json
from uuid import uuid4

import pytest

from app.core.settings import settings
from app.db.session import SessionLocal
from app.models.analysis import Analysis
from app.modules.analysis.application.nuisances import analyze_asbestos
from app.services import audit_package
from tests.nuisances_support import asbestos_source, case_wkt
from tests.test_audit_e2e import _catalog_with
from tests.test_bdot_context_e2e import _analyze_parcel, _links, _members
from tests.test_terrain_e2e import _PREFIX, _pdf_text, _reread, client  # noqa: F401 - fixtures pytest

pytestmark = pytest.mark.integration

CASE = "bytom_1439"
PARCEL_ID = "240406_5.0011.1439"


def patch_asbestos(monkeypatch: pytest.MonkeyPatch, case: str = CASE, overrides: dict | None = None) -> None:
    monkeypatch.setattr(settings, "nuisances_enabled", True)  # testy domyślnie nie odpytują Bazy Azbestowej (conftest)

    def fake(parcel_wkt, parcel_identifier=None, **_kw):  # type: ignore[no-untyped-def]
        source, _ = asbestos_source(case, overrides)
        return analyze_asbestos(source, parcel_wkt, "240406", parcel_identifier, radius_m=float(settings.nuisances_asbestos_radius_m),
                                candidate_limit=int(settings.nuisances_candidate_limit))

    monkeypatch.setattr("app.services.optional_contexts.analyze_asbestos_section", fake)


def test_asbestos_survives_api_db_reread_cache_pdf_and_zip(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_asbestos(monkeypatch)
    identifier = f"{_PREFIX}NU_{uuid4().hex[:6]}"
    wkt = case_wkt(CASE)

    first, _ = _analyze_parcel(identifier, wkt)

    assert first.status_code == 200
    body = first.json()
    nuisances = body["nuisances"]
    assert nuisances["schema_version"] == "1.0" and nuisances["status"] == "available" and nuisances["distance_rounding_m"] == 1.0
    asbestos = nuisances["asbestos"]
    assert asbestos["status"] == "available" and asbestos["source"]["source_id"] == "bazaazbestowa_wfs" and len(asbestos["source"]["artifact_sha256"]) == 64
    assert asbestos["items"] and all(i["geometry_geojson"]["geometry"]["type"] for i in asbestos["items"])
    assert all(i["distance_m"] is None or i["distance_m"] >= 1 for i in asbestos["items"])
    assert "regon" not in json.dumps(nuisances).lower()
    for key in ("nuisance_objects", "subsidence", "water_stagnation"):
        assert nuisances[key]["status"] == "no_coverage" and nuisances[key]["reason_code"].endswith("_CONTRACT_REQUIRED")
    assert nuisances["noise"]["status"] in {"unavailable", "no_coverage", "unknown", "no_match", "available"}  # klasy dodatkowe: bez sieci w testach

    quality = {item["section"]: item for item in body["section_quality"]["sections"]}
    assert quality["nuisances_asbestos"]["source_id"] == "bazaazbestowa_wfs" and quality["nuisances_asbestos"]["status"] == "available"
    states = {item["section"]: item["state"] for item in body["completeness"]["sections"] if item["section"] == "nuisances_asbestos"}
    assert states == {"nuisances_asbestos": "checked"}
    analysis_id = body["analysis_id"]

    with SessionLocal() as db:
        saved = db.get(Analysis, analysis_id)
        assert saved.optional_contexts["nuisances"] == nuisances and "+nuis-v1.0" in saved.result_contract_version

    assert _reread(analysis_id)["nuisances"] == nuisances
    again, _ = _analyze_parcel(identifier, wkt)
    assert again.status_code == 200 and again.json()["analysis_id"] == analysis_id and again.json()["nuisances"] == nuisances

    links = _links(analysis_id)
    pdf = client.get(links["report_url"])
    assert pdf.status_code == 200
    text_ = " ".join(_pdf_text(pdf.content).split())
    for needle in ("Zagrożenia i uciążliwości", "Tabela 5.14.", "Tabela 5.15.", "Baza Azbestowa", "nie dowodzi"):
        assert needle.lower() in text_.lower(), needle

    members = _members(client.get(links["audit_package_url"]).content)
    assert "layers/nuisances_asbestos.geojson" in members
    layer = json.loads(members["layers/nuisances_asbestos.geojson"])
    assert {f["properties"]["layer"] for f in layer["features"]} == {"nuisances_asbestos"} and "regon" not in json.dumps(layer).lower()
    analysis = json.loads(members["analysis.json"])["result"]["nuisances"]
    assert analysis["asbestos"]["items"][0]["geometry_geojson"] == {"moved_to_geojson_files": True}
    assert "audit-exporter/1.14.0" in members["README.md"].decode("utf-8")


def test_the_asbestos_layer_is_copied_only_when_the_catalog_allows_it(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_asbestos(monkeypatch)
    response, _ = _analyze_parcel(f"{_PREFIX}NU_{uuid4().hex[:6]}", case_wkt(CASE))
    analysis_id = response.json()["analysis_id"]

    monkeypatch.setattr(audit_package, "_catalog", lambda: _catalog_with(bazaazbestowa_wfs="forbidden"))
    members = _members(client.get(_links(analysis_id)["audit_package_url"]).content)

    assert "layers/nuisances_asbestos.geojson" not in members
    assert "bazaazbestowa_wfs" in json.dumps(json.loads(members["manifest.json"]))


def test_a_source_failure_is_unavailable_and_never_no_asbestos(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.imports.composition import OgcTransportError
    from app.shared.provenance import Provenance

    boom = OgcTransportError("Przekroczono limit czasu", source=Provenance(source_id="bazaazbestowa_wfs"))
    patch_asbestos(monkeypatch, "gmina_far_384", {"wyroby_dzialki": boom, "budynki_z_azbestem": boom})
    response, _ = _analyze_parcel(f"{_PREFIX}NU_{uuid4().hex[:6]}", case_wkt("gmina_far_384"))

    assert response.status_code == 200
    body = response.json()
    asbestos = body["nuisances"]["asbestos"]
    assert asbestos["status"] == "unavailable" and asbestos["reason_code"] == "NUISANCES_ASBESTOS_SERVICE_TIMEOUT" and asbestos["summary"] is None
    assert body["nuisances"]["status"] != "no_match"
    assert any(w["code"].startswith("NUISANCES_ASBESTOS") for w in body["warnings"])
    quality = {item["section"]: item for item in body["section_quality"]["sections"]}
    assert quality["nuisances_asbestos"]["status"] == "unavailable"
    text_ = " ".join(_pdf_text(client.get(_links(body["analysis_id"])["report_url"]).content).split())
    assert "nie oznacza braku azbestu" in text_


def test_the_feature_flag_makes_an_explicit_disabled_section(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "nuisances_enabled", False)
    response, _ = _analyze_parcel(f"{_PREFIX}NU_{uuid4().hex[:6]}", case_wkt(CASE))
    nuisances = response.json()["nuisances"]
    assert response.status_code == 200 and nuisances["status"] == "unavailable" and nuisances["reason_code"] == "FEATURE_DISABLED"
    assert nuisances["asbestos"] is None
    assert nuisances["subsidence"]["status"] == "no_coverage"
