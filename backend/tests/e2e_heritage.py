"""Zamrożone odpowiedzi usług NID (zabytki) dla E2E w przeglądarce (#314, ADR-063).

Odpowiedzi to bajty zapisane skryptem ``scripts/capture_nid_heritage_fixtures.py`` w ``fixtures/source_contracts/nid_heritage``:
warstwy WFS (Pomniki Historii, UNESCO; przycięte do obiektów wokół działek korpusu) i odpowiedzi WMS GetFeatureInfo dla okien
punktów próbkowania czterech działek korpusu (Kraków, Warszawa i dwie pozostałe). Okno GetFeatureInfo dopasowuje się po dokładnym
BBOX. Okno spoza zbioru dostaje HTTP 503: sekcja ma wtedy status „niedostępne”, nigdy „brak zabytków”.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Final

import httpx

from tests import failure_matrix as fm

NID_DIR: Final[Path] = Path(__file__).resolve().parent / "fixtures" / "source_contracts" / "nid_heritage"
NID_HOST: Final[str] = "usluga.zabytek.gov.pl"
#: Trasa sieciowa NID (klucze awarii ``/__e2e/faults`` i liczników ``/__e2e/calls``).
NID_ROUTES: Final[tuple[str, ...]] = ("nid",)

_WFS_FILES: Final[dict[str, str]] = {
    "INSPIRE_WFS_MHD": "monuments_of_history_getfeature_trimmed.xml",
    "INSPIRE_WFS_WHD": "world_heritage_getfeature_trimmed.xml",
}
_WMS_REGISTERS: Final[dict[str, str]] = {"INSPIRE_IMD": "immovable_register", "INSPIRE_AMD": "archaeological_register"}


def route_of(request: httpx.Request) -> str | None:
    return "nid" if request.url.host == NID_HOST else None


@lru_cache(maxsize=1)
def _probe_files() -> dict[tuple[str, str], str]:
    manifest = json.loads((NID_DIR / "manifest.json").read_text("utf-8"))
    return {(item["register"], item["bbox"]): item["file"] for probe in manifest["probes"] for item in probe["responses"]}


def reply(request: httpx.Request) -> fm.Reply:
    service = request.url.path.strip("/").split("/")[0]
    params = {key.upper(): value for key, value in request.url.params.multi_items()}
    if service in _WFS_FILES:
        return fm.Reply((NID_DIR / _WFS_FILES[service]).read_bytes(), content_type="text/xml; charset=utf-8")
    register = _WMS_REGISTERS.get(service)
    if register is None:
        raise LookupError(f"nid: usługa {service!r} nie jest zamrożona")
    name = _probe_files().get((register, params.get("BBOX", "")))
    if name is None:
        return fm.Reply(b"Service Unavailable", status=503, content_type="text/plain")
    return fm.Reply((NID_DIR / name).read_bytes(), content_type="text/xml; charset=utf-8")
