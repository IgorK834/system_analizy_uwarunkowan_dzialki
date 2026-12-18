"""Zamraża rzeczywiste odpowiedzi źródeł sieciowych kontekstów P2 dla E2E w przeglądarce (#388, D-18).

Uruchamia produkcyjne adaptery sekcji (rynek RCN, hydrogeologia GZWP, geologia PIG-PIB, jakość powietrza GIOŚ) dla działki
Kraków, Stare Miasto z korpusu E2E i zapisuje każdą wychodzącą odpowiedź (kilkadziesiąt żądań tylko do odczytu). Hałas
(Ekoportal) odpytywany jest wprost, warstwa po warstwie, z długim limitem czasu: usługa bywa przeciążona (HTTP 400 z
``ExceptionReport`` po ok. minucie) i taka realna odpowiedź też jest zamrażana — adapter ma ją obsłużyć jako „warstwa
niedostępna”, a nie jako „brak hałasu”.

Wynik: ``tests/fixtures/e2e_p2/<działka>/`` — pliki odpowiedzi i ``manifest.json`` (czas pobrania, adres, status,
Content-Type, rozmiar, SHA-256 odpowiedzi surowej). Z odpowiedzi RCN usuwane są atrybuty osobowe i adresowe (SHA-256 dotyczy
odpowiedzi sprzed czyszczenia). Skrypt wymaga internetu i jest uruchamiany ręcznie (nie w CI), w obrazie testowym backendu::

    python scripts/capture_e2e_p2_fixtures.py
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import httpx
from pyproj import Transformer
from shapely import wkt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.modules.analysis import composition as comp  # noqa: E402
from app.modules.analysis.domain.additional import NOISE_LAYERS  # noqa: E402
from app.modules.analysis.infrastructure.additional.noise import snapped_bbox  # noqa: E402
from tests import e2e_p2  # noqa: E402

PARCEL_ID = "126105_9.0001.580/4"
PACK = "krakow_126105_9.0001.580_4"
WKT_FILE = ROOT / "tests" / "fixtures" / "parcels" / "long_geometry" / "real-005-126105-9-0001-580-4.wkt"
NOISE_URL = "https://iip.ekoportal.gov.pl/geoserver/ows"
SRS = "urn:ogc:def:crs:EPSG::2180"
NOISE_MAX_BYTES = 8 * 1024 * 1024  # = settings.additional_noise_max_response_bytes
PERSONAL = (
    "TRAN_SPRZEDAJACY", "TRAN_KUPUJACY", "DOK_OZNACZENIE", "DOK_TWORCA", "NIER_OPIS", "DZI_ADRES", "DZI_INFO",
    "LOK_ADRES", "LOK_INFO", "BUD_ADRES", "BUD_INFO", "TRAN_OZNACZENIE_TRANS",
)

recorded: list[tuple[httpx.Request, httpx.Response]] = []
_original_send = httpx.Client.send


def _recording_send(self: httpx.Client, request: httpx.Request, **kwargs):  # type: ignore[no-untyped-def]
    response = _original_send(self, request, **kwargs)
    response.read()
    recorded.append((request, response))
    return response


def _strip_personal(xml: str) -> str:
    for name in PERSONAL:
        xml = re.sub(rf"\s*<ms:{name}[^>]*>.*?</ms:{name}>|\s*<ms:{name}[^>]*/>", "", xml, flags=re.S)
    return xml


def _noise(parcel_bounds: tuple[float, float, float, float]) -> list[tuple[httpx.Request, httpx.Response]]:
    min_e, min_n, max_e, max_n = snapped_bbox(parcel_bounds)
    bbox = f"{min_n:.1f},{min_e:.1f},{max_n:.1f},{max_e:.1f},{SRS}"

    def fetch(type_name: str) -> tuple[httpx.Request, httpx.Response] | None:
        params = {
            "service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": type_name,
            "outputFormat": "application/gml+xml; version=3.2", "srsName": SRS, "count": "100", "startIndex": "0", "bbox": bbox,
        }
        with httpx.Client(timeout=httpx.Timeout(300.0)) as client:
            request = client.build_request("GET", NOISE_URL, params=params)
            response = client.send(request, stream=True)
            try:
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > NOISE_MAX_BYTES:  # adapter i tak odrzuci odpowiedź ponad ``additional_noise_max_response_bytes``
                        print(f"pominięto {type_name}: odpowiedź większa niż {NOISE_MAX_BYTES} B (adapter zgłosi limit)")
                        return None
            finally:
                response.close()
            headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
            return request, httpx.Response(response.status_code, headers=headers, content=b"".join(chunks), request=request)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return [pair for pair in pool.map(fetch, [layer.type_name for layer in NOISE_LAYERS]) if pair is not None]


def main() -> int:
    geometry = wkt.loads(WKT_FILE.read_text("utf-8").strip())
    point = geometry.representative_point()
    lon, lat = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True).transform(point.x, point.y)
    reference = datetime.now(timezone.utc).date()
    httpx.Client.send = _recording_send  # type: ignore[method-assign]
    outcomes = {
        "market": comp.analyze_market_section(parcel_wkt=geometry.wkt, parcel_identifier=PARCEL_ID, powiat_code=PARCEL_ID[:4], reference_date=reference),
        "hydrogeology": comp.analyze_hydrogeology_section(geometry.wkt),
        "geology": comp.analyze_geology_section(geometry.wkt),
        "air": comp.analyze_air_quality_section(lat, lon),
    }
    httpx.Client.send = _original_send  # type: ignore[method-assign]
    for name, outcome in outcomes.items():
        print(name, outcome.status, outcome.reason_code)
    pairs = [*recorded, *_noise(geometry.bounds)]

    out = e2e_p2.P2_DIR / PACK
    out.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()
    for request, response in pairs:
        route = e2e_p2.route_of(request)
        if route is None:
            print("pominięto żądanie spoza źródeł P2:", request.url.host)
            continue
        key = e2e_p2.key_of(route, request)
        if (route, key) in seen:
            print("pominięto powtórzenie:", route, key)  # np. kolejne strony/zapytania o tę samą warstwę
            continue
        seen.add((route, key))
        raw = response.content
        body = _strip_personal(raw.decode("utf-8")).encode("utf-8") if route == "rcn" and key == "features" else raw
        name = re.sub(r"[^0-9A-Za-z_.-]+", "_", f"{route}__{key}") + (".json" if "json" in response.headers.get("content-type", "") else ".xml")
        if len(body) > 100_000:  # duże odpowiedzi GML (hałas) przechowujemy skompresowane; ``mtime=0`` = powtarzalny plik
            name += ".gz"
            (out / name).write_bytes(gzip.compress(body, 9, mtime=0))
        else:
            (out / name).write_bytes(body)
        items.append({
            "route": route, "key": key, "file": name, "status": response.status_code,
            "content_type": response.headers.get("content-type", "application/octet-stream"),
            "url": str(request.url)[:300], "bytes_raw": len(raw), "sha256_raw": hashlib.sha256(raw).hexdigest(),
            "personal_attributes_removed": body != raw,
        })
    manifest = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "parcel_identifier": PARCEL_ID,
        "note": "Odpowiedzi usług dla działki E2E; reference_date rynku w E2E jest zamrożona na dzień pobrania.",
        "reference_date": reference.isoformat(),
        "responses": sorted(items, key=lambda item: (str(item["route"]), str(item["key"]))),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", "utf-8")
    print(len(items), "odpowiedzi zapisano w", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
