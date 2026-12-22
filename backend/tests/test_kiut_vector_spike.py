"""#313 (SW1): spike kontraktu WEKTOROWEGO KIUT/GESUT — zamrożone odpowiedzi publicznej usługi GUGiK i decyzja z ADR-071.

Wniosek spike'u (2026-12-22): krajowa usługa ``KrajowaIntegracjaUzbrojeniaTerenu`` jest wyłącznie WMS (rastrowy podgląd + tekstowy
``GetFeatureInfo``); żądanie WFS zwraca ``WMS_Capabilities``, ``DescribeFeatureType`` — stronę HTML, a ``GetFeatureInfo`` — brak wyników,
tekst albo wyjątek serwisu, nigdy geometrię. Kontrakt wektorowy nie jest potwierdzony, więc ``kiut_gesut`` zostaje ``contract_required``,
a podgląd WMS nie służy do odległości. Testy pilnują, żeby nikt nie „odblokował” wektora bez nowego dowodu.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from pathlib import Path

import pytest

from app.core.data_sources import get_catalog
from app.services.kiut import REASON_VECTOR_SOURCE_NOT_CONFIRMED, KiutSourceNotRunnableError, fetch_kiut_network_section

DIR = Path(__file__).parent / "fixtures/source_contracts/kiut_vector_spike"
MANIFEST = json.loads((DIR / "manifest.json").read_text(encoding="utf-8"))


def _text(name: str) -> str:
    return (DIR / name).read_text(encoding="utf-8")


def test_frozen_files_match_the_manifest_hashes() -> None:
    assert MANIFEST["files"], "manifest bez plików"
    for name, meta in MANIFEST["files"].items():
        data = (DIR / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == meta["sha256"], name
        assert len(data) == meta["bytes"], name
    assert {"gora_kalwaria_1418", "krakow_rynek_1261", "wolow_0262"} <= set(MANIFEST["points_epsg2180_xy"])  # trzy gminy korpusu


def test_wfs_request_to_the_national_service_returns_wms_capabilities_without_any_wfs_operation() -> None:
    body = _text("wfs_request_returns_wms_capabilities.xml")
    assert "<WMS_Capabilities" in body and "WFS_Capabilities" not in body
    assert not re.search(r"GetFeature\b|DescribeFeatureType|<wfs:", body)  # brak operacji WFS
    assert "<Fees>Brak opłat / none</Fees>" in body and "<AccessConstraints>NONE</AccessConstraints>" in body
    layers = re.findall(r'<Layer [^>]*queryable="(\d)"[^>]*>\s*<Name>([^<]+)</Name>', body)
    assert ("1", "przewod_elektroenergetyczny") in layers  # sieć jest tylko warstwą WMS (rastrową)
    assert "image/png" in body and "application/vnd.ogc.gml" not in body  # GetFeatureInfo: tylko text/xml i text/html
    assert re.search(r"<GetFeatureInfo>\s*<Format>text/xml</Format>\s*<Format>text/html</Format>", body)
    assert "<MaxScaleDenominator>1000" in body  # sieci widoczne tylko w skali ≤ 1:1000 (nie do analizy w otoczeniu 200 m)
    assert "dysponują usługą WMS" in body  # usługa zbiorcza składa WMS-y jednostek powiatowych


def test_describe_feature_type_is_an_html_page_not_a_schema() -> None:
    body = _text("wfs_describefeaturetype_returns_html.txt")
    assert body.lstrip().startswith("<!DOCTYPE html>") and "xsd:schema" not in body and "<schema" not in body


@pytest.mark.parametrize("commune", ["gora_kalwaria_1418", "krakow_rynek_1261", "wolow_0262"])
def test_get_feature_info_never_returns_vector_geometry_for_corpus_communes(commune: str) -> None:
    files = sorted(DIR.glob(f"gfi__{commune}__*"))
    assert len(files) == 4
    for path in files:
        body = path.read_text(encoding="utf-8")
        assert not re.search(r"<gml:|posList|coordinates|FeatureCollection|\"coordinates\"|POINT\(|LINESTRING", body, re.I), path.name
        assert len(body) < 600  # krótki komunikat, nie tabela cech


def test_each_commune_shows_a_distinct_non_data_outcome() -> None:
    no_results = "usługa źródłowa nie zwróciła wyników"
    assert no_results in _text("gfi__gora_kalwaria_1418__gesut__text_xml.txt")
    assert no_results in _text("gfi__wolow_0262__przewod_elektroenergetyczny__text_xml.txt")
    # Kraków: warstwa pokrycia zwraca wyjątek serwisu (LayerNotDefined) — to NIE jest „brak sieci”.
    assert "LayerNotDefined" in _text("gfi__krakow_rynek_1261__gesut__text_xml.txt")
    assert "powiatowy" not in _text("gfi__krakow_rynek_1261__gesut__text_xml.txt")


def test_getmap_without_redirect_handling_gives_a_302_to_a_load_balanced_host_not_a_data_contract() -> None:
    headers = _text("getmap_redirect_gora_kalwaria.headers.txt")
    assert headers.startswith("HTTP/1.1 302") and re.search(r"Location: https://integracja0\d\.gugik\.gov\.pl/", headers)


def test_catalog_keeps_the_vector_source_unconfirmed_and_the_adapter_does_not_run() -> None:
    entry = get_catalog().get("kiut_gesut")
    assert entry.status == "contract_required" and entry.contract_confirmed is False and entry.production_ready is False
    assert "ADR-071" in (entry.notes or "")
    with pytest.raises(KiutSourceNotRunnableError) as raised:
        asyncio.run(fetch_kiut_network_section((0.0, 0.0, 1.0, 1.0), catalog=get_catalog()))  # guard katalogu: żadnego żądania
    assert raised.value.reason_code == REASON_VECTOR_SOURCE_NOT_CONFIRMED


def test_wms_preview_stays_labelled_as_unusable_for_distances() -> None:
    source = (Path(__file__).parents[1] / "app/services/kiut_coverage.py").read_text(encoding="utf-8")
    assert source.count("Podgląd nie służy do obliczania odległości.") >= 2
