"""Nagrywa zamrożone odpowiedzi urzędowych usług Rejestru Urbanistycznego dla porównania inspektora POG (issue 335).

Dla pięciu punktów w Bielsku-Białej (JPT 246101) zapisuje do katalogu wyjściowego (domyślnie
``backend/tests/fixtures/ru_inspector_parity``):

* ``zone_<punkt>.xml`` — WFS ``app-pog:StrefaPlanistyczna``, filtr BBOX 2 m x 2 m wokół punktu (EPSG:2180);
* ``act_246101.xml`` — WFS ``app-pog:AktPlanowaniaPrzestrzennego`` dla JPT 246101;
* ``document_246101.xml`` — WFS ``app-pog:DokumentFormalny`` dla JPT 246101 (uchwała, link, dziennik urzędowy);
* ``catalog_246101.json`` — próba odczytu wykazu RU (``POST /api/public/published/query``) dla TERC 246101; 2026-12-19 RU
  odpowiada kodem 3000 (HTTP 400) także dla ciała żądania z ``capture_ru_pog_national.py``, więc plik nie powstaje, a
  data publikacji pochodzi z zamrożonego wykazu ``ru_national`` (nagranie 2026-10-13);
* ``download_1175.head.json`` — nagłówki ``HEAD`` pliku GML aktu 1175 (nazwa pliku zawiera znacznik wersji aktu);
* ``manifest.json`` — adres, czas pobrania UTC, status HTTP i SHA-256 każdej odpowiedzi.

Odpytywane są wyłącznie usługi ``rejestr-urbanistyczny.gov.pl`` (jeden host, kilka żądań tylnych, odstęp między
nimi). Skrypt jest narzędziem operatora; testy i CI czytają zamrożone pliki. Pobrane pliki są niezaufane — skrypt ich
nie parsuje. Punkty to środki prostokątów działek z korpusu ``centroid_zone_layers`` (kolejność osi: północ, wschód).

Użycie::

    python scripts/capture_ru_inspector_parity.py --out tests/fixtures/ru_inspector_parity
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import httpx

WFS = "https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-pog/wfs"
CATALOG = "https://rejestr-urbanistyczny.gov.pl/api/public/published/query"
NS = "https://www.gov.pl/static/zagospodarowanieprzestrzenne/schemas/app/3.0"
TERC = "246101"
ACT_ID = 1175  # publishedActId planu ogólnego Bielska-Białej w wykazie RU (zamrożony wykaz ru_national)
DOWNLOAD = "https://rejestr-urbanistyczny.gov.pl/api/public/published"
INTERVAL_SECONDS = 1.5
# Punkty: identyfikator korpusu centroidów (Bielsko-Biała) i bbox działki (północ, wschód) z manifestu korpusu.
POINTS = {
    "p1_real-009": (217202.745, 503223.042, 217302.770, 503257.169),
    "p2_real-010": (217484.298, 503410.354, 217564.199, 503493.537),
    "p3_real-012": (217715.483, 502794.145, 217883.737, 502973.165),
    "p4_real-027": (216703.189, 501557.310, 216870.380, 501610.625),
    "p5_real-029": (217894.851, 502110.472, 217966.849, 502232.469),
}


def _like_filter(path: str) -> str:
    return (
        f'<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0" xmlns:app-pog="{NS}">'
        '<fes:PropertyIsLike wildCard="%" singleChar="_" escapeChar="\\">'
        f"<fes:ValueReference>{path}</fes:ValueReference><fes:Literal>%{TERC}%</fes:Literal>"
        "</fes:PropertyIsLike></fes:Filter>"
    )


def _wfs_url(type_name: str, count: int, **extra: str) -> str:
    params = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": f"app-pog:{type_name}",
        "count": str(count),
        "srsName": "urn:ogc:def:crs:EPSG::2180",
        "namespaces": f"xmlns(app-pog,{NS})",
        **extra,
    }
    return f"{WFS}?{urlencode(params)}"


def _fetch(client: httpx.Client, method: str, url: str, **kwargs: object) -> httpx.Response:
    for attempt in range(5):
        response = client.request(method, url, **kwargs)  # type: ignore[arg-type]
        if response.status_code != 429:
            return response
        time.sleep(5.0 * (attempt + 1))
    raise SystemExit(f"RU odpowiada 429 mimo odczekań: {url}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    requests: list[tuple[str, str, str, dict[str, object]]] = []
    for name, (n0, e0, n1, e1) in POINTS.items():
        north, east = round((n0 + n1) / 2, 1), round((e0 + e1) / 2, 1)
        bbox = f"{north - 1},{east - 1},{north + 1},{east + 1},urn:ogc:def:crs:EPSG::2180"
        requests.append((f"zone_{name}.xml", "GET", _wfs_url("StrefaPlanistyczna", 10, bbox=bbox), {}))
    requests.append(
        (
            "act_246101.xml",
            "GET",
            _wfs_url("AktPlanowaniaPrzestrzennego", 2, FILTER=_like_filter("app-pog:idIIP/app-pog:Identyfikator/app-pog:przestrzenNazw")),
            {},
        )
    )
    requests.append(
        (
            "document_246101.xml",
            "GET",
            _wfs_url("DokumentFormalny", 20, FILTER=_like_filter("app-pog:idIIP/app-pog:Identyfikator/app-pog:przestrzenNazw")),
            {},
        )
    )
    body = {
        "page": {"number": 0, "size": 20, "sort": {"sortBy": "publishDate", "direction": "desc"}},
        "criteria": {
            "query": None, "parcelIdentifier": None, "statusList": [], "publishedActVersions": "CURRENT",
            "tercCodeList": [TERC], "publishDateFrom": None, "publishDateTo": None, "planValidFrom": None,
            "planValidTo": None, "planTypeList": ["MUNICIPAL_GENERAL_PLAN"], "plansGroup": "MUNICIPAL_GENERAL_PLAN",
        },
    }
    requests.append(("catalog_246101.json", "POST", CATALOG, {"json": body}))
    requests.append(("download_1175.head.json", "HEAD", f"{DOWNLOAD}/{ACT_ID}/download", {}))

    manifest: dict[str, object] = {
        "source": "Rejestr Urbanistyczny — urzędowe usługi WFS app-pog i publiczny wykaz aktów (jedyny odpytywany host)",
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": [],
    }
    files: list[dict[str, object]] = manifest["files"]  # type: ignore[assignment]
    failed: list[str] = []
    with httpx.Client(timeout=httpx.Timeout(30.0, read=120.0), follow_redirects=False) as client:
        for name, method, url, kwargs in requests:
            response = _fetch(client, method, url, **kwargs)
            entry: dict[str, object] = {"file": name, "method": method, "url": url, "status": response.status_code}
            if method == "HEAD" and response.status_code == 200:
                headers = {key: response.headers[key] for key in ("content-disposition", "content-length", "date")}
                (args.out / name).write_text(json.dumps(headers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                entry.update(headers=headers)
            elif response.status_code == 200:
                (args.out / name).write_bytes(response.content)
                entry.update(
                    bytes=len(response.content),
                    sha256=hashlib.sha256(response.content).hexdigest(),
                    fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    content_type=response.headers.get("content-type", ""),
                )
            else:
                failed.append(name)
                entry["error_body"] = response.text[:300]
            if method == "POST":
                entry["request_body"] = kwargs["json"]
            files.append(entry)
            time.sleep(INTERVAL_SECONDS)
    manifest["failed"] = failed
    (args.out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"zapisano {len(files) - len(failed)}/{len(files)}; niepowodzenia: {failed or 'brak'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
