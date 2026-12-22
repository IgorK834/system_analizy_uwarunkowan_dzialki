"""Nagrywa zamrożone odpowiedzi publicznego API RU dla szukania uchwały po numerze (Task 28.10, ADR-070).

Dla każdego przypadku (gmina, numer uchwały z KIMPZP, działka) zapisuje do katalogu wyjściowego (domyślnie
``backend/tests/fixtures/ru_resolution_lookup``):

* ``<przypadek>/listing_page_N.json`` — strony wykazu aktów MPZP gminy (``POST /api/public/published/query`` z ``tercCodeList``);
* ``<przypadek>/parcel_listing.json`` — wykaz aktów dla działki (``parcelIdentifier``; RU rozwiązuje działkę przez ULDK i bywa
  błędem ``code 1024`` — odpowiedź błędu też jest zapisywana, bo jest częścią kontraktu);
* ``<przypadek>/act_<publishedActId>.gml`` — pliki GML aktów z wykazu, bajt w bajt (``GET /api/public/published/<id>/download``);
* ``manifest.json`` — adres, czas pobrania UTC, status HTTP, SHA-256, rozmiar i wybrane nagłówki każdego pliku.

Żądania są rozstawione w czasie (RU odpowiada HTTP 429 powyżej kilku żądań na sekundę), skrypt czyta tylko publiczne,
oficjalne adresy RU i nie omija żadnych zabezpieczeń. Skrypt jest narzędziem operatora; testy i CI czytają zamrożone pliki.
Pobrane pliki są niezaufane — skrypt ich nie parsuje.

Użycie (z kontenera ``backend-test``, który ma zaufany łańcuch certyfikatów RU)::

    python scripts/capture_ru_resolution_lookup.py --out /out [--cases czarny_bor,pisz,legnica] [--max-acts 200]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

BASE = "https://rejestr-urbanistyczny.gov.pl/api/public/published"
INTERVAL_SECONDS = 1.5
PLAN_TYPE = "LOCAL_SPATIAL_DEVELOPMENT_PLAN"

# (slug, kod TERC gminy, numer uchwały wskazany przez KIMPZP, identyfikator działki z korpusu)
CASES: tuple[tuple[str, str, str, str], ...] = (
    ("czarny_bor", "022104", "XXVIII/139/2026", "022104_2.0002.352"),
    ("pisz", "281603", "XXI/232/20", "281603_4.0001.358"),
    ("legnica", "026201", "XLI/366/09", "026201_1.0010.410/1"),
)


def _query_body(number: int, *, terc: str | None, parcel: str | None) -> dict[str, object]:
    return {
        "page": {"number": number, "size": 100, "sort": {"sortBy": "publishDate", "direction": "asc"}},
        "criteria": {
            "query": None,
            "parcelIdentifier": parcel,
            "statusList": [],
            "publishedActVersions": "CURRENT",
            "tercCodeList": [terc] if terc else [],
            "publishDateFrom": None,
            "publishDateTo": None,
            "planValidFrom": None,
            "planValidTo": None,
            "planTypeList": [PLAN_TYPE],
            "plansGroup": PLAN_TYPE,
        },
    }


def _request(client: httpx.Client, method: str, url: str, **kwargs: object) -> httpx.Response:
    for attempt in range(5):
        response = client.request(method, url, **kwargs)  # type: ignore[arg-type]
        if response.status_code != 429:
            return response
        time.sleep(5.0 * (attempt + 1))
    raise SystemExit(f"RU odpowiada 429 mimo odczekań: {url}")


def _entry(name: str, url: str, method: str, response: httpx.Response, **extra: object) -> dict[str, object]:
    return {
        "file": name,
        "url": url,
        "method": method,
        "status": response.status_code,
        "bytes": len(response.content),
        "sha256": hashlib.sha256(response.content).hexdigest(),
        "content_type": response.headers.get("content-type"),
        "content_disposition": response.headers.get("content-disposition"),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **extra,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--cases", default=",".join(case[0] for case in CASES))
    parser.add_argument("--max-acts", type=int, default=200, help="Najwięcej plików GML aktów na gminę.")
    args = parser.parse_args()
    wanted = {item.strip() for item in args.cases.split(",") if item.strip()}
    args.out.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {
        "source": "Rejestr Urbanistyczny — publiczne API (frontend), zasób ru_published katalogu mpzp_ru",
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cases": [],
    }
    cases_out: list[dict[str, object]] = manifest["cases"]  # type: ignore[assignment]
    with httpx.Client(timeout=httpx.Timeout(30.0, read=180.0), follow_redirects=False) as client:
        for slug, terc, number, parcel in CASES:
            if slug not in wanted:
                continue
            directory = args.out / slug
            directory.mkdir(parents=True, exist_ok=True)
            files: list[dict[str, object]] = []
            act_ids: list[int] = []
            page, total_pages = 1, 1
            while page <= total_pages:
                response = _request(client, "POST", f"{BASE}/query", json=_query_body(page, terc=terc, parcel=None))
                response.raise_for_status()
                payload = response.json()
                total_pages = int(payload["pageInfo"]["totalPages"])
                act_ids.extend(int(row["publishedActId"]) for row in payload["publishedActs"])
                name = f"listing_page_{page}.json"
                (directory / name).write_bytes(response.content)
                files.append(_entry(name, f"{BASE}/query", "POST", response, terc=terc, page=page,
                                    total_elements=payload["pageInfo"]["totalElements"], total_pages=total_pages))
                print(f"{slug}: strona wykazu {page}/{total_pages}", file=sys.stderr)
                page += 1
                time.sleep(INTERVAL_SECONDS)
            response = _request(client, "POST", f"{BASE}/query", json=_query_body(1, terc=None, parcel=parcel))
            (directory / "parcel_listing.json").write_bytes(response.content)
            files.append(_entry("parcel_listing.json", f"{BASE}/query", "POST", response, parcel_identifier=parcel))
            time.sleep(INTERVAL_SECONDS)
            for act_id in act_ids[: args.max_acts]:
                url = f"{BASE}/{act_id}/download"
                response = _request(client, "GET", url)
                response.raise_for_status()
                name = f"act_{act_id}.gml"
                (directory / name).write_bytes(response.content)
                files.append(_entry(name, url, "GET", response, published_act_id=act_id))
                print(f"{slug}: akt {act_id} ({len(response.content)} B)", file=sys.stderr)
                time.sleep(INTERVAL_SECONDS)
            cases_out.append(
                {"case": slug, "terc": terc, "kimpzp_resolution_number": number, "parcel_identifier": parcel, "files": files}
            )
    (args.out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
