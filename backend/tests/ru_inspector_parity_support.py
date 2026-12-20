"""Porównanie inspektora POG z polami karty strefy wg urzędowych odpowiedzi RU (issue 335).

Wejście: zamrożone odpowiedzi WFS ``app-pog`` Rejestru Urbanistycznego dla pięciu punktów w Bielsku-Białej (JPT 246101),
nagrane przez ``scripts/capture_ru_inspector_parity.py`` (adres, czas i SHA-256 w ``manifest.json``), oraz zamrożony wykaz RU
(``ru_national``) z datą publikacji aktu.

Moduł buduje dla każdego punktu dwie rzeczy:

* ``official`` — wartości odczytane **bezpośrednio z XML** odpowiedzi RU (``ElementTree``), bez parsera aplikacji;
* ``details`` — odpowiedź ``GET …/features/{id}`` zbudowana przez produkcyjne ścieżki domenowe (parser GML, prezentacja
  atrybutów, ``feature_details`` i ``_details_response``), a ``tile`` — atrybuty kafla MVT tego samego obiektu.

Zapis ``frontend/test/fixtures/ru-inspector-parity-bielsko.json`` czyta test frontendu (te same dane wejściowe inspektora).
Regeneracja: ``python -m tests.ru_inspector_parity_support > ../frontend/test/fixtures/ru-inspector-parity-bielsko.json`` z ``backend``.
"""

from __future__ import annotations

import dataclasses
import json
import os
from datetime import date
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from shapely import Point
from shapely import wkt as shapely_wkt

from app.modules.imports.infrastructure.pog.reader import (
    assemble_ru_pog_acts,
    merge_ru_pog_objects,
    parse_ru_app_feature_collection,
)
from app.modules.planning.domain.pog_features import RAW_ATTRIBUTE_KEYS
from app.modules.planning.domain.pog_inspector import (
    PogActDetails,
    PogFeatureDetailsRow,
    PogStateHeader,
    feature_details,
)
from app.modules.planning.domain.pog_tiles import PogTileCandidate, tile_feature_properties
from app.routers.map_tiles import _details_response
from tests.national_support import frozen_listing

FIXTURES = Path(__file__).parent / "fixtures" / "ru_inspector_parity"
FRONTEND_FIXTURE = Path(os.environ.get("REPO_ROOT") or Path(__file__).resolve().parents[2]) / "frontend" / "test" / "fixtures" / "ru-inspector-parity-bielsko.json"
MANIFEST = FIXTURES / "manifest.json"
PUBLISHED_ACT_ID = 1175  # plan ogólny Bielska-Białej w wykazie RU
NS = {
    "app": "https://www.gov.pl/static/zagospodarowanieprzestrzenne/schemas/app/3.0",
    "gml": "http://www.opengis.net/gml/3.2",
    "xlink": "http://www.w3.org/1999/xlink",
}
XLINK_TITLE = "{http://www.w3.org/1999/xlink}title"
# (północ, wschód) środków prostokątów działek — te same, które odpytał skrypt nagrywający.
POINT_FILES = ("p1_real-009", "p2_real-010", "p3_real-012", "p4_real-027", "p5_real-029")


def _centre(point_id: str) -> tuple[float, float]:
    import re

    # Punkty są zapisane w manifeście jako bbox 2 m x 2 m wokół środka (północ, wschód).
    entry = next(item for item in json.loads(MANIFEST.read_text("utf-8"))["files"] if item["file"] == f"zone_{point_id}.xml")
    match = re.search(r"bbox=([\d.]+)%2C([\d.]+)%2C([\d.]+)%2C([\d.]+)", entry["url"])
    assert match, entry["url"]
    n0, e0, n1, e1 = (float(item) for item in match.groups())
    return (n0 + n1) / 2, (e0 + e1) / 2


def _text(element: ElementTree.Element | None) -> str | None:
    return element.text.strip() if element is not None and element.text and element.text.strip() else None


def _official_zone(zone: ElementTree.Element) -> dict[str, Any]:
    """Pola strefy tak, jak je pokazuje karta obiektu: oznaczenie, wskaźniki, profile (xlink:title)."""

    def number(name: str) -> float | None:
        value = _text(zone.find(f"app:{name}", NS))
        return float(value) if value is not None else None

    return {
        "designation": _text(zone.find("app:oznaczenie", NS)),
        "symbol": _text(zone.find("app:symbol", NS)),
        "zone_name": zone.find("app:nazwa", NS).get(XLINK_TITLE),  # type: ignore[union-attr]
        "max_overground_floor_area_ratio": number("maksNadziemnaIntensywnoscZabudowy"),
        "max_building_height_m": number("maksWysokoscZabudowy"),
        "max_building_coverage_pct": number("maksUdzialPowierzchniZabudowy"),
        "min_biologically_active_pct": number("minUdzialPowierzchniBiologicznieCzynnej"),
        "primary_profiles": [item.get(XLINK_TITLE) for item in zone.findall("app:profilPodstawowy", NS)],
        "additional_profiles": [item.get(XLINK_TITLE) for item in zone.findall("app:profilDodatkowy", NS)],
    }


def _official_act() -> dict[str, Any]:
    act_root = ElementTree.fromstring((FIXTURES / "act_246101.xml").read_bytes())
    act = act_root.find(".//app:AktPlanowaniaPrzestrzennego", NS)
    assert act is not None
    doc_root = ElementTree.fromstring((FIXTURES / "document_246101.xml").read_bytes())
    resolution = next(
        item
        for item in doc_root.findall(".//app:DokumentFormalny", NS)
        if _text(item.find("app:idIIP/app:Identyfikator/app:lokalnyId", NS)) == "1POG-U"
    )
    journal = resolution.find("app:dziennikUrzedowy", NS)
    listed = next(item for item in frozen_listing().acts if item.published_act_id == PUBLISHED_ACT_ID)
    return {
        "name": _text(act.find("app:tytul", NS)),
        "resolution_number": _text(resolution.find("app:numerIdentyfikacyjny", NS)),
        "resolution_date": _text(resolution.find("app:data/gmd:CI_Date/gmd:date/gco:Date", {**NS, "gmd": "http://www.isotc211.org/2005/gmd", "gco": "http://www.isotc211.org/2005/gco"})),
        "document_link": _text(resolution.find("app:lacze", NS)),
        "official_journal": journal.get(XLINK_TITLE) if journal is not None else None,
        "effective_date": _text(resolution.find("app:dataWejsciaWZycie", NS)),
        "valid_from": _text(act.find("app:obowiazujeOd", NS)),
        "publish_date": listed.publish_date.isoformat() if listed.publish_date else None,
    }


def _candidate(pk: int, feature: Any, act_identifier: str, legal_status: str) -> PogTileCandidate:
    def jsonable(value: Any) -> Any:
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            return jsonable(dataclasses.asdict(value))
        if isinstance(value, dict):
            return {str(key): jsonable(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [jsonable(item) for item in value]
        if isinstance(value, date):
            return value.isoformat()
        return value

    raw = jsonable(dict(feature.raw_attributes))
    return PogTileCandidate(
        pk=pk,
        feature_type=feature.feature_type,
        feature_identifier=feature.stable_id,
        feature_version=feature.object_id.version_id if feature.object_id else None,
        symbol=feature.symbol,
        label=feature.label,
        parameters=feature.parameters.values() if feature.parameters else None,
        primary_profiles=jsonable(feature.primary_profiles),
        additional_profiles=jsonable(feature.additional_profiles),
        raw_attributes={key: value for key, value in raw.items() if key.lower() in RAW_ATTRIBUTE_KEYS},
        act_identifier=act_identifier,
        teryt="246101",
        legal_status=legal_status,
    )


def build_payload() -> dict[str, Any]:
    manifest = json.loads(MANIFEST.read_text("utf-8"))
    parts = [
        parse_ru_app_feature_collection((FIXTURES / name).read_bytes())
        for name in ("act_246101.xml", "document_246101.xml", *(f"zone_{point}.xml" for point in POINT_FILES))
    ]
    act = assemble_ru_pog_acts(merge_ru_pog_objects(tuple(parts)))[0]
    listed = next(item for item in frozen_listing().acts if item.published_act_id == PUBLISHED_ACT_ID)
    zone_features = {feature.stable_id: feature for feature in act.features if feature.feature_type == "planning_zone"}
    official_act = _official_act()
    state = PogStateHeader(state_id=1, kind="import", created_at=None, is_current=True)
    cases = []
    for index, point_id in enumerate(POINT_FILES, start=1):
        north, east = _centre(point_id)
        point = Point(east, north)
        root = ElementTree.fromstring((FIXTURES / f"zone_{point_id}.xml").read_bytes())
        covering = [
            zone
            for zone in root.findall(".//app:StrefaPlanistyczna", NS)
            if (feature := zone_features.get(_zone_stable_id(zone))) is not None
            and shapely_wkt.loads(feature.geometry.wkt).covers(point)
        ]
        assert len(covering) == 1, f"{point_id}: punkt musi leżeć w dokładnie jednej strefie (jest {len(covering)})"
        zone_element = covering[0]
        feature = zone_features[_zone_stable_id(zone_element)]
        candidate = _candidate(index, feature, act.act_identifier, act.legal_status)
        act_details = PogActDetails(
            act_id=act.act_identifier,
            act_version=act.object_id.version_id if act.object_id else None,
            name=act.name,
            teryt=act.teryt,
            legal_status=act.legal_status,
            legal_status_code=act.raw_legal_status,
            resolution_number=act.resolution_number,
            resolution_date=act.resolution_date,
            legal_valid_from=act.valid_from,
            legal_valid_to=act.valid_to,
            publication_id=act.publication_id,
            manual_review_required=False,
            effective_date=next(
                (doc.effective_date for doc in act.documents if doc.relation == "uchwala" and doc.resolution_status == "resolved"),
                None,
            ),
            official_journal=next(
                (
                    (doc.raw_attributes.get("dziennikUrzedowy") or {}).get("label")
                    for doc in act.documents
                    if doc.relation == "uchwala" and doc.resolution_status == "resolved"
                ),
                None,
            ),
            document_link=next(
                (doc.link for doc in act.documents if doc.relation == "uchwala" and doc.resolution_status == "resolved"),
                None,
            ),
            ru_published_act_id=PUBLISHED_ACT_ID,
            ru_publish_date=listed.publish_date,
        )
        details = feature_details(PogFeatureDetailsRow(candidate, act_details, feature.source_reference), state)
        cases.append(
            {
                "point": point_id,
                "northing_easting_2180": [north, east],
                "official": {**_official_zone(zone_element), "act": official_act},
                "tile": json.loads(json.dumps(tile_feature_properties(candidate), default=str)),
                "details": json.loads(_details_response(details).model_dump_json(by_alias=True)),
            }
        )
    return {
        "schema": "ru-inspector-parity/1",
        "source": "Rejestr Urbanistyczny: WFS app-pog i wykaz aktów (zamrożone odpowiedzi, manifest.json zawiera adres, czas i SHA-256)",
        "manifest_sha256": {item["file"]: item.get("sha256") for item in manifest["files"] if item.get("sha256")},
        "cases": cases,
    }


def _zone_stable_id(zone: ElementTree.Element) -> str:
    ident = zone.find("app:idIIP/app:Identyfikator", NS)
    assert ident is not None
    return f"{_text(ident.find('app:przestrzenNazw', NS))}/{_text(ident.find('app:lokalnyId', NS))}"


def render_payload() -> str:
    return json.dumps(build_payload(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    print(render_payload(), end="")
