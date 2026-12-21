"""Zabytki z rejestrów NID od końca do końca (#314): API → PostGIS → odczyt historyczny → PDF → pakiet audytowy ZIP.

Odpowiedzi usług NID są zamrożone (``fixtures/source_contracts/nid_heritage``), reszta toru (orkiestrator, zapis, raport, ZIP) jest
realna. Działka korpusu w centrum Krakowa leży w Pomniku Historii, w obiekcie UNESCO i nad stanowiskiem archeologicznym.
"""

from __future__ import annotations

import json
from uuid import uuid4

import httpx
import pytest
import respx

from app.core.settings import settings
from app.db.session import SessionLocal
from app.models.analysis import Analysis
from app.modules.analysis.infrastructure import heritage_nid
from tests import test_terrain_e2e as base
from tests.test_bdot_context_e2e import _links, _members
from tests.test_heritage_context import BASE, KRAKOW_CENTRE, _mock_nid, _parcel
from tests.test_terrain_e2e import _PREFIX, _pdf_text, _reread, client

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _heritage_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "heritage_enabled", True)

    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr(heritage_nid.asyncio, "sleep", no_sleep)


def _analyze(identifier: str, wkt: str, nid) -> httpx.Response:
    patches = base._patches(identifier, wkt, base._no_mpzp(), None)
    for item in patches:
        item.start()
    try:
        with respx.mock(assert_all_called=False) as router:
            router.get(settings.nmt_base_url).mock(return_value=httpx.Response(200, text=base._nmt("nmt_getminmaxbypolygon.txt")))
            nid(router)
            return client.post("/analyze?wait=true", json={"method": "parcel_id", "parcel_identifier": identifier})
    finally:
        for item in reversed(patches):
            item.stop()


def test_heritage_survives_api_db_reread_pdf_and_zip() -> None:
    identifier = f"{_PREFIX}HER_{uuid4().hex[:6]}"
    response = _analyze(identifier, _parcel(KRAKOW_CENTRE).wkt, _mock_nid)

    assert response.status_code == 200
    body = response.json()
    section = body["heritage"]
    assert section["status"] == "available" and section["schema_version"] == "1.0" and section["radius_m"] == 500.0
    registers = {item["register_id"]: item for item in section["objects"]}
    assert {"monuments_of_history", "world_heritage", "archaeological_register", "immovable_register"} <= set(registers)
    assert registers["monuments_of_history"]["relation"] == "intersects"
    assert registers["archaeological_register"]["distance_m"] is None
    assert registers["archaeological_register"]["geometry_geojson"] is None
    assert section["source"]["source_id"] == "nid_heritage_wfs" and section["probe_source"]["source_id"] == "nid_heritage_wms"
    assert "heritage" not in {item["section"] for item in body["section_quality"]["sections"]}
    assert "heritage" not in {item["section"] for item in body["completeness"]["sections"]}
    analysis_id = body["analysis_id"]

    with SessionLocal() as db:
        saved = db.get(Analysis, analysis_id)
        assert saved.optional_contexts["heritage"] == section
        assert "+heritage-v1.0" in saved.result_contract_version
    assert _reread(analysis_id)["heritage"] == section

    links = _links(analysis_id)
    pdf = client.get(links["report_url"])
    assert pdf.status_code == 200
    text_ = " ".join(_pdf_text(pdf.content).split())
    for needle in ("Zabytki i ochrona archeologiczna", "Tabela 7.8.", "Tabela 7.9.", "Tabela 7.10.", "Historyczne"):
        assert needle in text_, needle

    members = _members(client.get(links["audit_package_url"]).content)
    assert "layers/heritage.geojson" in members
    layer = json.loads(members["layers/heritage.geojson"])
    assert {f["properties"]["register"] for f in layer["features"]} == {"monuments_of_history", "world_heritage"}
    assert json.loads(members["analysis.json"])["result"]["heritage"]["status"] == "available"


def test_nid_outage_keeps_the_analysis_and_reports_unavailable_never_no_heritage() -> None:
    identifier = f"{_PREFIX}HER_{uuid4().hex[:6]}"

    def down(router: respx.MockRouter) -> None:
        router.get(url__startswith=BASE).mock(side_effect=httpx.ConnectError("down"))

    response = _analyze(identifier, _parcel(KRAKOW_CENTRE).wkt, down)

    assert response.status_code == 200
    section = response.json()["heritage"]
    assert section["status"] == "unavailable" and section["objects"] == [] and section["summary"] is None
    text_ = " ".join(_pdf_text(client.get(_links(response.json()["analysis_id"])["report_url"]).content).split())
    assert "Brak danych nie oznacza braku ochrony zabytków" in text_
