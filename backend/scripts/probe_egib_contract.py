"""Kontrola kontraktu powiatowych usług WFS z EGiB (AU-212, SW1) — czy publikują wartości, a nie tylko kolumny.

Dla każdego kandydata (powiat, adres, typ) skrypt: pobiera schemat (``DescribeFeatureType``), sprawdza, czy w schemacie są
atrybuty z listy dozwolonej i które atrybuty osobowe usługa wystawia (SAMA NAZWA, nigdy wartość), oraz próbkuje rekordy
żądając WYŁĄCZNIE atrybutów z listy dozwolonej i liczy, w ilu z nich ``POLE_EWIDENCYJNE`` i ``KLASOUZYTKI_EGIB`` mają
wartość. Źródło może dostać ``contract_confirmed`` w katalogu dopiero, gdy wartości są publikowane, a jednostkę i format
potwierdzono na tych danych.

Użycie::

    python backend/scripts/probe_egib_contract.py [--sample 500] [--json wynik.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.modules.analysis.domain.egib import (  # noqa: E402
    ALLOWED_ATTRIBUTES,
    ATTR_AREA,
    ATTR_LAND_USE,
    PERSONAL_DATA_ATTRIBUTES,
)

# Powiaty korpusu zbadane w AU-212; kolejne dopisuj tutaj (powiat, adres usługi, typ warstwy działek).
CANDIDATES = (
    ("1465", "https://wms2.um.warszawa.pl/geoserver/wfs/wfs", "wfs:dzialki"),
    ("0262", "https://wms.legnica.eu/iip/ows", "ms:dzialki"),
)
_NAME = re.compile(r'name="([A-Za-z0-9_]+)"')


def _kvp(typename: str, **extra: str) -> dict[str, str]:
    return {"service": "WFS", "version": "2.0.0", "typeNames": typename, **extra}


def probe(powiat: str, url: str, typename: str, sample: int, timeout: float = 60.0) -> dict[str, object]:
    report: dict[str, object] = {"powiat": powiat, "url": url, "type_name": typename}
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        try:
            describe = client.get(url, params=_kvp(typename, request="DescribeFeatureType"))
            schema = set(_NAME.findall(describe.text))
            report["schema_http"] = describe.status_code
            report["schema_has_allowed"] = sorted(schema & set(ALLOWED_ATTRIBUTES))
            report["schema_exposes_personal_attribute_names"] = sorted(
                name for name in schema if name.upper() in PERSONAL_DATA_ATTRIBUTES
            )
            response = client.get(
                url,
                params=_kvp(
                    typename,
                    request="GetFeature",
                    count=str(sample),
                    PROPERTYNAME=",".join(ALLOWED_ATTRIBUTES),
                    sortBy="ID_DZIALKI",
                ),
            )
        except httpx.HTTPError as exc:
            return {**report, "error": type(exc).__name__}
    report["sample_http"] = response.status_code
    text = response.text
    records = re.findall(r"<[A-Za-z0-9]+:(?:dzialki|DZIALKI)[ >].*?</[A-Za-z0-9]+:(?:dzialki|DZIALKI)>", text, flags=re.S)
    filled = {
        ATTR_AREA: sum(bool(re.search(rf"<[A-Za-z0-9]+:{ATTR_AREA}>\s*[^<\s]", record)) for record in records),
        ATTR_LAND_USE: sum(bool(re.search(rf"<[A-Za-z0-9]+:{ATTR_LAND_USE}>\s*[^<\s]", record)) for record in records),
    }
    report["sampled_records"] = len(records)
    report["records_with_value"] = filled
    report["publishes_values"] = any(filled.values())
    report["verdict"] = (
        "wartości opublikowane — potwierdź jednostkę i format, potem dopisz zasób w katalogu"
        if report["publishes_values"]
        else "contract_required: kolumny są, wartości puste"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--sample", type=int, default=500, help="liczba rekordów próbki na powiat (domyślnie 500)")
    parser.add_argument("--json", type=Path, help="zapisz raport w pliku JSON")
    args = parser.parse_args()
    reports = [probe(*candidate, sample=args.sample) for candidate in CANDIDATES]
    text = json.dumps(reports, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if all(report.get("publishes_values") for report in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
