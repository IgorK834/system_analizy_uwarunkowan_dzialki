"""AU-212: w żadnej odpowiedzi, raporcie PDF ani paczce audytowej nie ma danych osobowych z EGiB.

Dwa poziomy dowodu:

* własność po schemacie — żaden model kontraktu API (``AnalyzeResponse`` i cały OpenAPI) nie ma pola o nazwie
  wskazującej na właściciela, władającego, grupę rejestrową, księgę wieczystą itp.; katalog źródeł nie mapuje takich
  atrybutów;
* przepływ end-to-end — usługa powiatu, która mimo ``PROPERTYNAME`` zwraca grupę rejestrową i właściciela, nie
  przepuszcza ich wartości do odpowiedzi API, bazy, raportu, ani żadnego pliku paczki audytowej.
"""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any
from unittest.mock import patch

import pytest
import respx
import yaml
from sqlalchemy import delete, select

from app.core.access_control import make_analysis_token
from app.core.data_sources import parse_catalog
from app.db.session import SessionLocal
from app.main import app
from app.models.analysis import Analysis
from app.models.analysis_pending_document import AnalysisPendingDocument
from app.models.infrastructure import Infrastructure
from app.models.mpzp_parameter import MpzpParameter
from app.models.mpzp_zone import MpzpZone
from app.models.parcel import Parcel
from app.models.pog_data import PogData
from app.models.risk import Risk
from app.models.source_record import SourceRecord
from app.modules.analysis import composition
from app.modules.analysis.domain.egib import (
    ALLOWED_ATTRIBUTES,
    EGIB_SOURCE_ID,
    PERSONAL_DATA_ATTRIBUTES,
    PERSONAL_FIELD_PATTERN,
)
from app.schemas.analyze import AnalyzeResponse
from tests import test_terrain_e2e as base
from tests.repo_structure import find_repo_root
from tests.test_egib import _Responder, _client, _entry, _synthetic, _xml
from tests.test_terrain_e2e import _nmt, _write_evidence, client

CATALOG_PATH = find_repo_root() / "docs" / "data_sources" / "catalog.yaml"
PARCEL_ID = "026201_1.0004.473"  # powiat 0262 (Legnica): jedyny z zasobem w katalogu testowym
# Wartości, które NIE mogą pojawić się nigdzie: kategoria podmiotu i dane właściciela zwrócone przez „niesforną” usługę.
CANARIES = ("OSOBY FIZYCZNE", "Jan Kowalski", "Kowalska", "PESEL 90010112345")


def _property_names(node: Any) -> set[str]:
    """Nazwy właściwości ze wszystkich zagnieżdżonych schematów JSON."""
    names: set[str] = set()
    if isinstance(node, dict):
        properties = node.get("properties")
        if isinstance(properties, dict):
            names |= set(properties)
        for value in node.values():
            names |= _property_names(value)
    elif isinstance(node, list):
        for item in node:
            names |= _property_names(item)
    return names


def test_no_response_model_exposes_a_personal_field() -> None:
    pattern = re.compile(PERSONAL_FIELD_PATTERN, re.IGNORECASE)
    names = _property_names(AnalyzeResponse.model_json_schema()) | _property_names(app.openapi())
    assert len(names) > 300  # test nie przechodzi „na pusto”
    assert {name for name in names if pattern.search(name)} == set()


def test_the_personal_field_pattern_actually_catches_personal_names() -> None:
    pattern = re.compile(PERSONAL_FIELD_PATTERN, re.IGNORECASE)
    for name in ("owner_name", "wlasciciel", "grupa_rejestrowa", "numer_kw", "uzytkownik_wieczysty", "pesel", "nazwisko"):
        assert pattern.search(name), name
    for name in ("official_area_sqm", "land_use", "soil_class", "parcel_identifier", "geometry_sha256", "access_token"):
        assert not pattern.search(name), name


def test_catalog_never_maps_a_personal_attribute_for_egib_sources() -> None:
    data = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    entry = next(item for item in data["sources"] if item["source_id"] == EGIB_SOURCE_ID)
    mapped = set(entry["field_mapping"].values())
    assert mapped <= set(ALLOWED_ATTRIBUTES)
    assert not mapped & set(PERSONAL_DATA_ATTRIBUTES)
    assert entry["status"] == "contract_required" and entry["contract_confirmed"] is False
    assert not entry.get("resources")  # zasobów nie ma, dopóki kontrakt nie jest potwierdzony


# --- E2E ---------------------------------------------------------------------------------------------------------


def _cleanup() -> None:
    with SessionLocal() as db:
        parcel_ids = select(Parcel.id).where(Parcel.parcel_identifier == PARCEL_ID)
        analysis_ids = select(Analysis.id).where(Analysis.parcel_id.in_(parcel_ids))
        zone_ids = select(MpzpZone.id).where(MpzpZone.analysis_id.in_(analysis_ids))
        db.execute(delete(MpzpParameter).where(MpzpParameter.mpzp_zone_id.in_(zone_ids)))
        for model in (SourceRecord, PogData, MpzpZone, Infrastructure, Risk, AnalysisPendingDocument):
            db.execute(delete(model).where(model.analysis_id.in_(analysis_ids)))
        db.execute(delete(Analysis).where(Analysis.id.in_(analysis_ids)))
        db.execute(delete(Parcel).where(Parcel.id.in_(parcel_ids)))
        db.commit()


@pytest.fixture
def egib_db():
    _cleanup()
    yield
    _cleanup()


def _post(confirmed: bool, response_body: bytes | None = None):
    from app.core.settings import settings

    patches = list(base._patches(PARCEL_ID, base.CONTROL.wkt, base._no_mpzp()))
    if confirmed:
        responder = _Responder({"wms.legnica.eu": _xml(response_body or _synthetic())})
        patches.append(patch.object(composition, "ensure_source_runnable", lambda *_a, **_k: _entry()))
        patches.append(patch.object(composition, "build_ogc_client", lambda **_k: _client(responder)))
    for item in patches:
        item.start()
    try:
        with respx.mock(assert_all_called=False) as router:
            import httpx

            router.get(settings.nmt_base_url).mock(return_value=httpx.Response(200, text=_nmt("nmt_getminmaxbypolygon.txt")))
            return client.post("/analyze?wait=true", json={"method": "parcel_id", "parcel_identifier": PARCEL_ID})
    finally:
        for item in reversed(patches):
            item.stop()


def _auth(analysis_id: int) -> dict[str, str]:
    return {"X-Analysis-Token": make_analysis_token(analysis_id)}


@pytest.mark.integration
def test_production_catalog_gives_no_coverage_and_the_section_is_out_of_scope(egib_db) -> None:
    response = _post(confirmed=False)
    assert response.status_code == 200, response.text
    body = response.json()
    _write_evidence("egib_no_coverage_response.json", body)  # dowód / fixture frontendu (EVIDENCE_OUT)
    assert body["egib"]["status"] == "no_coverage" and body["egib"]["reason_code"] == "EGIB_CONTRACT_REQUIRED"
    assert body["egib"]["source"]["source_id"] == EGIB_SOURCE_ID and body["egib"]["parcels"][0]["official_area_sqm"] is None
    quality = next(item for item in body["section_quality"]["sections"] if item["section"] == "egib")
    assert quality["status"] == "no_coverage" and quality["source_id"] == EGIB_SOURCE_ID
    assert "EGIB_CONTRACT_REQUIRED" in quality["reason_codes"]
    completeness = next(item for item in body["completeness"]["sections"] if item["section"] == "egib")
    assert completeness["state"] == "out_of_scope"  # nie blokuje statusu complete, ale jest jawnie widoczna
    assert body["completeness"]["total"] == len([s for s in body["completeness"]["sections"] if s["state"] != "out_of_scope"])
    assert not any(w["code"].startswith("EGIB_") for w in body["warnings"])  # stały stan, nie ostrzeżenie


@pytest.mark.integration
def test_values_from_a_misbehaving_service_never_leak_to_api_pdf_or_audit_package(egib_db) -> None:
    extra = (
        "<ms:GRUPA_REJESTROWA>OSOBY FIZYCZNE</ms:GRUPA_REJESTROWA>"
        "<ms:WLASCICIEL>Jan Kowalski</ms:WLASCICIEL><ms:UWAGI>Kowalska, PESEL 90010112345</ms:UWAGI>"
    )
    response = _post(confirmed=True, response_body=_synthetic(extra=extra))
    assert response.status_code == 200, response.text
    body = response.json()
    _write_evidence("egib_available_response.json", body)  # dowód / fixture frontendu (EVIDENCE_OUT)
    parcel = body["egib"]["parcels"][0]
    assert body["egib"]["status"] == "available" and parcel["official_area_sqm"] == 1199.0
    assert [item["use_code"] for item in parcel["land_use"]] == ["R", "B"]
    quality = next(item for item in body["section_quality"]["sections"] if item["section"] == "egib")
    assert quality["status"] == "available" and quality["source_id"] == EGIB_SOURCE_ID
    completeness = next(item for item in body["completeness"]["sections"] if item["section"] == "egib")
    assert completeness["state"] == "checked"

    analysis_id = body["analysis_id"]
    from app.services.persistence import build_analyze_response_from_analysis
    from app.services.report import _build_report_context, _render_report_html

    with SessionLocal() as db:
        reread = build_analyze_response_from_analysis(db.get(Analysis, analysis_id), db)
        html = _render_report_html(_build_report_context(reread))
        stored = str(db.execute(select(Analysis.egib).where(Analysis.id == analysis_id)).scalar_one())
    package = client.get(f"/report/{analysis_id}/audit.zip", headers=_auth(analysis_id))
    assert package.status_code == 200
    members = {}
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}

    assert reread.egib is not None and reread.egib.parcels[0].official_area_sqm == 1199.0  # odczyt ze snapshotu
    visible = html.replace("\xa0", " ")  # liczby w raporcie mają twarde spacje
    assert "Tabela 1.5" in visible and "1 199,00 m²" in visible and "R IVa" in visible
    everything = {"api": response.text, "reread": reread.model_dump_json(), "stored": stored, "report": html,
                  **{f"zip:{name}": data.decode("utf-8", "replace") for name, data in members.items()}}
    for place, text in everything.items():
        for canary in CANARIES:
            assert canary not in text, (place, canary)
    # Nazwa odrzuconego atrybutu jest w ostrzeżeniu (diagnostyka), jego wartość — nigdzie.
    assert "GRUPA_REJESTROWA" in response.text

    # ZIP: katalog nie potwierdza redystrybucji danych EGiB → rekordy to tylko referencja, SHA-256 i powód.
    import json

    analysis_json = json.loads(members["analysis.json"])
    assert analysis_json["result"]["egib"]["parcels"] is None and analysis_json["result"]["egib"]["status"] == "available"
    omitted = {item["name"]: item for item in json.loads(members["manifest.json"])["omitted_artifacts"]}
    reference = omitted["analysis.json#/result/egib/parcels"]
    assert reference["source_ids"] == [EGIB_SOURCE_ID] and len(reference["sha256"]) == 64 and reference["bytes"] > 0
    assert reference["reason"] == "redistribution_unconfirmed"


@pytest.mark.integration
def test_catalog_with_allowed_redistribution_is_the_only_way_records_enter_the_package(egib_db, monkeypatch) -> None:
    """Przy ``redistribution: allowed`` (źródło produkcyjne) rekordy trafiają do paczki; domyślnie — nie."""
    from app.services import audit_package

    data = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    for item in data["sources"]:
        if item["source_id"] == EGIB_SOURCE_ID:
            item.update(
                status="production", production_ready=True, contract_confirmed=True, redistribution="allowed",
                type_names=["wfs:dzialki"], capabilities_url="https://wms2.um.warszawa.pl/geoserver/wfs/wfs?service=WFS",
            )
    monkeypatch.setattr(audit_package, "_catalog", lambda: parse_catalog(data))
    response = _post(confirmed=True)
    analysis_id = response.json()["analysis_id"]
    package = client.get(f"/report/{analysis_id}/audit.zip", headers=_auth(analysis_id))
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        import json

        parcels = json.loads(archive.read("analysis.json"))["result"]["egib"]["parcels"]
    assert parcels and parcels[0]["official_area_sqm"] == 1199.0
