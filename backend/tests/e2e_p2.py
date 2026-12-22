"""Zamrożone odpowiedzi źródeł sieciowych kontekstów P2 dla E2E w przeglądarce (#388, decyzja D-18).

Źródła: rynek (RCN, WFS GUGiK), hydrogeologia (GZWP, WFS PGI), hałas (mapy akustyczne 2017, WFS Ekoportal), geologia
(atlas geologiczno-inżynierski PIG-PIB, REST) i jakość powietrza (API GIOŚ). Odpowiedzi to nieprzetworzone odpowiedzi
usług dla działki Kraków, Stare Miasto (``126105_9.0001.580/4``) zapisane skryptem ``scripts/capture_e2e_p2_fixtures.py``
(czas, adres i SHA-256 odpowiedzi: ``fixtures/e2e_p2/<działka>/manifest.json``). Jedyna modyfikacja: z odpowiedzi RCN
usunięto atrybuty osobowe i adresowe (jak w ``scripts/capture_rcn_fixtures.py``); SHA-256 w manifeście dotyczy odpowiedzi
sprzed czyszczenia.

Dopasowanie żądania do odpowiedzi nie zależy od obwiedni: klucz to warstwa (``typeNames``, numer warstwy atlasu, ścieżka GIOŚ),
a działkę wskazuje obszar ``region`` z ``e2e_server.CASES``. Działki bez własnego zestawu dostają HTTP 503 (jawny brak
zamrożonych danych — sekcja ma wtedy status „niedostępne”, nigdy „brak ograniczeń”).
"""

from __future__ import annotations

import gzip
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import httpx

P2_DIR: Final[Path] = Path(__file__).resolve().parent / "fixtures" / "e2e_p2"

#: Trasy sieciowe kontekstów P2 (klucze awarii ``/__e2e/faults`` i liczników ``/__e2e/calls``).
P2_ROUTES: Final[tuple[str, ...]] = ("rcn", "gzwp", "noise", "geology", "air")

_GEOLOGY_LAYER = re.compile(r"/geoinz/geoinz_wfs/MapServer/(\d+)/query$")


def route_of(request: httpx.Request) -> str | None:
    """Trasa P2 dla żądania albo ``None`` (adres spoza źródeł P2)."""
    host, path = request.url.host, request.url.path
    if host == "mapy.geoportal.gov.pl" and path.startswith("/wss/service/rcn"):
        return "rcn"
    if host == "cbdgmapa.pgi.gov.pl" and "/hydrogeologia/gzwp/" in path:
        return "gzwp"
    if host == "cbdgmapa.pgi.gov.pl" and "/geoinz/geoinz_wfs/" in path:
        return "geology"
    if host == "iip.ekoportal.gov.pl":
        return "noise"
    if host == "api.gios.gov.pl":
        return "air"
    return None


def key_of(route: str, request: httpx.Request) -> str:
    """Klucz odpowiedzi w obrębie trasy (warstwa, a nie obwiednia); ``LookupError`` dla niezamrożonego żądania."""
    params = {key.lower(): value for key, value in request.url.params.multi_items()}
    path = request.url.path
    if route == "rcn":
        return "hits" if params.get("resulttype") == "hits" else "features"
    if route in ("gzwp", "noise"):
        type_name = params.get("typenames")
        if not type_name or params.get("request", "").lower() != "getfeature":
            raise LookupError(f"{route}: operacja {params.get('request')!r} nie jest zamrożona")
        return type_name
    if route == "geology":
        match = _GEOLOGY_LAYER.search(path)
        if match is None:
            raise LookupError(f"geologia: ścieżka {path!r} nie jest zamrożona")
        return f"layer_{match.group(1)}"
    return path.split("/rest/", 1)[-1].strip("/")


@dataclass(frozen=True)
class Frozen:
    body: bytes
    status: int
    content_type: str


@dataclass(frozen=True)
class P2Pack:
    """Zestaw odpowiedzi P2 jednej działki: ``(trasa, klucz)`` → odpowiedź."""

    name: str
    responses: dict[tuple[str, str], Frozen]
    #: dzień pobrania: ``reference_date`` rynku w E2E (okno 24 miesięcy nie przesuwa się z czasem)
    reference_date: str

    def lookup(self, route: str, request: httpx.Request) -> Frozen:
        key = key_of(route, request)
        try:
            return self.responses[(route, key)]
        except KeyError:
            raise LookupError(f"P2 {self.name}: żądanie {route}/{key} nie jest zamrożone") from None


def load_pack(name: str) -> P2Pack:
    directory = P2_DIR / name
    manifest = json.loads((directory / "manifest.json").read_text("utf-8"))
    responses: dict[tuple[str, str], Frozen] = {}
    for item in manifest["responses"]:
        body = (directory / item["file"]).read_bytes()
        if item["file"].endswith(".gz"):
            body = gzip.decompress(body)
        responses[(item["route"], item["key"])] = Frozen(body, item["status"], item["content_type"])
    return P2Pack(name, responses, manifest["reference_date"])
