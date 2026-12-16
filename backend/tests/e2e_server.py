"""Backend dla E2E w przeglądarce (BK-701, AU-310): prawdziwa aplikacja FastAPI na PostGIS, a wszystkie usługi zewnętrzne
obsługuje ten moduł z zamrożonych odpowiedzi — bez dostępu do internetu.

Uruchomienie (obraz ``dzialki-backend-e2e``, usługa ``backend`` w ``docker-compose.e2e.yml``)::

    python -m tests.e2e_server

Proces uruchamia dwa serwery HTTP (uvicorn):

* ``:8000`` — niezmieniona aplikacja ``app.main:app``; to z nią rozmawia przeglądarka;
* ``:9000`` (``E2E_CONTROL_PORT``) — API sterujące testami: ``/__e2e/reset`` (czysta baza i cache, bez awarii),
  ``/__e2e/faults`` (awaria jednego źródła z macierzy ``tests/failure_matrix.py``), ``/__e2e/violations``
  (żądania spoza zamrożonego zbioru), ``/__e2e/probe`` (próba żądania do adresu spoza zbioru — dowód blokady) i
  ``/__e2e/db/...`` (odczyt zapisanych wierszy wprost z PostGIS, niezależnie od API).

Egress jest zamknięty dwoma warstwami: (1) każde żądanie ``httpx`` wychodzące z procesu przechodzi przez ``respx``
(``FrozenUpstream``); host albo ścieżka spoza zamrożonego katalogu dostaje odpowiedź 599, trafia na listę naruszeń i
test E2E kończy się porażką; (2) usługa działa w sieci Compose ``internal: true``, więc nawet pominięcie warstwy (1)
nie wyprowadzi ruchu do internetu. Zamrożone odpowiedzi to nieprzetworzone fixtures z ``tests/fixtures`` (te same, na
których stoi macierz failure injection ``tests/failure_matrix.py``); wyjątki i dopasowania opisuje
``docs/operations/e2e.md``.
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import re
import struct
import types
import zlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any, Final

import httpx
import respx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from shapely import wkt as shapely_wkt
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from sqlalchemy import text

from tests import failure_matrix as fm

TESTS_DIR: Final[Path] = Path(__file__).resolve().parent
FIXTURES: Final[Path] = TESTS_DIR / "fixtures"
LONG_GEOMETRY: Final[Path] = FIXTURES / "parcels" / "long_geometry"
UUG_FIXTURES: Final[Path] = FIXTURES / "uug" / "au113"

#: Odpowiedź dla niezamrożonego żądania: kod spoza zakresu odpowiedzi usług, żeby żaden adapter nie uznał jej za wynik.
VIOLATION_STATUS: Final[int] = 599

# --- katalog działek --------------------------------------------------------------------------------------------

#: Działka z pełnym wynikiem: Kraków, Stare Miasto (realna odpowiedź ULDK, KIMPZP i NMT REST z fixtures).
KRAKOW_PARCEL_ID: Final[str] = "126105_9.0001.580/4"
#: Działka bez planu miejscowego i bez aktów w RU: Warszawa, Śródmieście (realne ULDK, KIMPZP, RU).
WARSZAWA_PARCEL_ID: Final[str] = "146510_8.0502.1/3"
#: Działka z aktem MPZP bez symbolu strefy w KIMPZP (dwa akty, jeden bez mocy): wymaga ręcznego symbolu (``/analyze/resume``).
GORA_KALWARIA_PARCEL_ID: Final[str] = "141801_4.0701.23/8"
#: Działka, dla której KIMPZP zwraca plan rastrowy (bez wektorów): analiza czeka na ręczny symbol strefy.
MANUAL_ZONE_PARCEL_ID: Final[str] = "141801_4.0701.23/7"
#: Identyfikator, dla którego ULDK odpowiada „brak wyników” (realna odpowiedź usługi) — HTTP 404 z API.
MISSING_PARCEL_ID: Final[str] = "141801_4.0701.9999/9"
#: Identyfikator, dla którego ULDK odpowiada HTTP 503 (awaria wstrzyknięta jak w macierzy failure injection).
UNAVAILABLE_PARCEL_ID: Final[str] = "246101_1.0056.503/1"


@dataclass(frozen=True)
class ParcelCase:
    """Działka z zamrożonym zestawem odpowiedzi: ULDK (ID i punkt), KIMPZP, NMT REST."""

    parcel_id: str
    uldk: bytes
    kimpzp: bytes | None
    nmt_rest: bytes | None
    #: Obszar w EPSG:2180: ``GetParcelByXY`` oraz zapytania KIMPZP/NMT o punkt lub obrys w tym obszarze dotyczą tej działki
    #: (klik na mapie, adres, discovery); poza obszarami ULDK odpowiada realnym „brak wyników”.
    region: BaseGeometry | None = None


def _read(path: Path) -> bytes:
    return path.read_bytes()


#: Jedyna odpowiedź zbudowana ręcznie: kontrakt JSON KIMPZP „gmina bez wektora stref” (jak ``EMPTY_RASTER_ONLY`` w
#: ``tests/test_mpzp.py``). Nagrane odpowiedzi HTML nie uruchamiają trybu ręcznego (raster z aktem daje status
#: „ustalono akt”, dokument bez symbolu — ``MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL``), a ścieżka ``/analyze/resume`` wymaga
#: ``brak_wektorow``. Szczegóły: ``docs/operations/e2e.md``.
KIMPZP_RASTER_ONLY: Final[bytes] = json.dumps({"features": [], "vector_available": False}).encode()


def _uldk_geometry(uldk: bytes) -> BaseGeometry:
    row = next(line for line in uldk.decode().splitlines() if "SRID=2180;" in line)
    return shapely_wkt.loads(row.split("|")[1].removeprefix("SRID=2180;"))


def _build_cases() -> dict[str, ParcelCase]:
    krakow_uldk = _read(LONG_GEOMETRY / "real-005-126105-9-0001-580-4.uldk.txt")
    warszawa_uldk = _read(LONG_GEOMETRY / "real-001-146510-8-0502-1-3.uldk.txt")
    gora_dir = FIXTURES / "parcels" / "responses" / "gora_kalwaria_23"
    gora_8, gora_7 = _read(gora_dir / "uldk_23_8.txt"), _read(gora_dir / "uldk_23_7.txt")
    return {
        KRAKOW_PARCEL_ID: ParcelCase(
            KRAKOW_PARCEL_ID,
            krakow_uldk,
            fm.contract_bytes("kimpzp/krakow_126105_9.0001.580_4.html"),
            _read(LONG_GEOMETRY / "real-005-126105-9-0001-580-4.nmt.txt"),
            # Obszar 600 m wokół obrysu obejmuje środek obwiedni (klik po dopasowaniu mapy) i punkt adresu „Floriańska 3”.
            _uldk_geometry(krakow_uldk).buffer(600.0),
        ),
        WARSZAWA_PARCEL_ID: ParcelCase(
            WARSZAWA_PARCEL_ID,
            warszawa_uldk,
            fm.contract_bytes("kimpzp/regression/warszawa_146510_8.0502.1_3_oms_error.html"),
            _read(LONG_GEOMETRY / "real-001-146510-8-0502-1-3.nmt.txt"),
            _uldk_geometry(warszawa_uldk).buffer(2.0),
        ),
        GORA_KALWARIA_PARCEL_ID: ParcelCase(
            GORA_KALWARIA_PARCEL_ID,
            gora_8,
            fm.contract_bytes("kimpzp/gora_kalwaria_141801_4.0701.23_8.html"),
            None,
            _uldk_geometry(gora_8).buffer(2.0),
        ),
        MANUAL_ZONE_PARCEL_ID: ParcelCase(
            MANUAL_ZONE_PARCEL_ID,
            gora_7,
            KIMPZP_RASTER_ONLY,
            None,
            _uldk_geometry(gora_7).buffer(2.0),
        ),
    }


CASES: Final[dict[str, ParcelCase]] = _build_cases()

#: Awaria usługi ULDK dla jednego identyfikatora (nie zmienia odpowiedzi dla pozostałych działek).
_ULDK_UNAVAILABLE: Final[fm.Reply] = fm.Reply(b"Service Unavailable", status=503, content_type="text/plain")


def _case_at(x: float, y: float) -> ParcelCase | None:
    point = Point(x, y)
    for case in CASES.values():
        if case.region is not None and case.region.contains(point):
            return case
    return None


def _uug_index() -> dict[str, bytes]:
    """Zapytanie ``address`` → nieprzetworzona odpowiedź UUG z nagrań AU-113 (``manifest.json``)."""
    manifest = json.loads((UUG_FIXTURES / "manifest.json").read_text("utf-8"))
    index: dict[str, bytes] = {}
    for case in manifest["cases"]:
        for attempt in case["attempts"]:
            index[attempt["params"]["address"]] = _read(UUG_FIXTURES / attempt["file"])
    return index


UUG_RESPONSES: Final[dict[str, bytes]] = _uug_index()


# --- router zamrożonych odpowiedzi --------------------------------------------------------------------------------


#: Host dokumentu uchwały → slug zamrożonej uchwały ze zbioru ``mpzp_live`` (tekst realnych stron, zapisany jako PDF).
DOCUMENT_HOSTS: Final[dict[str, str]] = {
    fm.DOCUMENT_URL_HOST: "krakow_stare_miasto_xii_131_11",
    "bip.gorakalwaria.pl": "gora_kalwaria_iv_30_2024",
    "bip-v1-files.idcom-jst.pl": "gora_kalwaria_iv_30_2024",
    "mpzp.gorakalwaria.pl": "gora_kalwaria_iv_30_2024",
    # Adres uchwały z realnej odpowiedzi KIMPZP (Pisz); treść: tekst uchwały ze zbioru ``mpzp_live`` (symbole 1MNW, 1U…).
}


@functools.lru_cache(maxsize=None)
def document_pdf(slug: str) -> bytes:
    """Tekstowy PDF z realnych stron uchwały (``mpzp_live/<slug>/pages.json``); długie strony dzielone na bloki."""
    if slug == "krakow_stare_miasto_xii_131_11":
        return fm.healthy_document_pdf()  # sześć stron z sekcjami stref, jak w macierzy failure injection
    from tests.mpzp_fixtures import text_pdf

    pages = json.loads((FIXTURES / "mpzp_live" / slug / "pages.json").read_text("utf-8"))["pages"]
    blocks: list[str] = []
    for page in pages:
        chunk: list[str] = []
        size = 0
        for line in page.splitlines():
            if size + len(line) > 1700 and chunk:
                blocks.append("\n".join(chunk))
                chunk, size = [], 0
            chunk.append(line)
            size += len(line) + 1
        if chunk:
            blocks.append("\n".join(chunk))
    return text_pdf(tuple(blocks))


def transparent_png(size: int = 256) -> bytes:
    """Przezroczysty kafel PNG (RGBA) — zamrożona odpowiedź ``GetMap`` dla podglądów WMS (MPZP, POG, uzbrojenie)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    rows = (b"\x00" + b"\x00" * (size * 4)) * size
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


def _wms_preview_paths() -> frozenset[tuple[str, str]]:
    """(host, ścieżka) usług podglądu WMS z katalogu ``wms_preview_sources.json`` — ich ``GetMap`` obsługuje kafel zamrożony."""
    sources = json.loads((Path(__file__).resolve().parents[1] / "app" / "core" / "wms_preview_sources.json").read_text("utf-8"))
    items = sources.values() if isinstance(sources, dict) else sources
    found: set[tuple[str, str]] = set()
    for item in items:
        if isinstance(item, dict) and item.get("base_url"):
            url = httpx.URL(item["base_url"])
            found.add((url.host, url.path))
    return frozenset(found)


WMS_PREVIEW_PATHS: Final[frozenset[tuple[str, str]]] = _wms_preview_paths()


def route_of(request: httpx.Request) -> str | None:
    """Trasa zamrożonego źródła dla żądania; ``None`` oznacza adres spoza katalogu (naruszenie)."""
    if request.url.host == "services.gugik.gov.pl" and request.url.path.startswith("/uug"):
        return "uug"
    if request.url.host in DOCUMENT_HOSTS:
        return "document"
    operation = next((value for key, value in request.url.params.multi_items() if key.lower() == "request"), "").lower()
    if (request.url.host, request.url.path) in WMS_PREVIEW_PATHS:
        if operation == "getmap":
            return "wms_tile"
        if operation == "gettile":
            return "orto_tile"
    return fm.route_of(request)


class FrozenUpstream:
    """Odpowiada na żądania wychodzące z backendu zamrożonymi danymi; spoza zbioru → naruszenie (HTTP 599)."""

    def __init__(self) -> None:
        self._lock = Lock()
        self.faults: dict[str, fm.Fault] = {}
        self.calls: Counter[str] = Counter()
        self.violations: list[str] = []

    # stan ---------------------------------------------------------------------------------------------------

    def reset(self) -> None:
        with self._lock:
            self.faults.clear()
            self.calls.clear()

    def violation(self, request: httpx.Request, why: str) -> httpx.Response:
        with self._lock:
            self.violations.append(f"{request.method} {str(request.url)[:240]} — {why}")
        return httpx.Response(
            VIOLATION_STATUS, text="E2E: żądanie spoza zamrożonego zbioru odpowiedzi", request=request
        )

    # obsługa --------------------------------------------------------------------------------------------------

    def __call__(self, request: httpx.Request) -> httpx.Response:
        route = route_of(request)
        if route is None:
            return self.violation(request, "host lub ścieżka spoza katalogu zamrożonych źródeł")
        with self._lock:
            self.calls[route] += 1
            fault = self.faults.get(route)
        if fault is not None and fault.matches(request):
            return fault.apply(request)
        try:
            reply = self._healthy(route, request)
        except LookupError as exc:
            return self.violation(request, str(exc))
        return reply.response(request)

    def _healthy(self, route: str, request: httpx.Request) -> fm.Reply:
        if route == "uldk":
            return self._uldk(request)
        if route == "uug":
            return self._uug(request)
        if route == "kimpzp":
            return self._kimpzp(request)
        if route == "nmt_rest":
            return self._nmt_rest(request)
        if route == "wms_tile":
            return fm.Reply(transparent_png(), content_type="image/png")
        if route == "orto_tile":
            return self._orto_tile(request)
        if route == "document":
            return fm.Reply(document_pdf(DOCUMENT_HOSTS[request.url.host]), content_type="application/pdf")
        return fm.HEALTHY[route](request)

    @staticmethod
    def _orto_tile(request: httpx.Request) -> fm.Reply:
        """Podkład ortofotomapy (AU-305): realne kafle JPEG z GetTile Geoportalu (z14 i z19, Kraków) — niski zoom dostaje kafel z14."""
        matrix = next((value for key, value in request.url.params.multi_items() if key.upper() == "TILEMATRIX"), "")
        zoom = int(matrix.rsplit(":", 1)[-1]) if matrix.rsplit(":", 1)[-1].isdigit() else 0
        name = "orto_wmts_tile_krakow_z19.jpg" if zoom >= 18 else "orto_wmts_tile_krakow_z14.jpg"
        return fm.Reply((FIXTURES / "source_contracts" / name).read_bytes(), content_type="image/jpeg")

    def _uldk(self, request: httpx.Request) -> fm.Reply:
        params = request.url.params
        operation = params.get("request", "")
        if operation == "GetParcelById":
            identifier = params.get("id", "")
            if identifier == UNAVAILABLE_PARCEL_ID:
                return _ULDK_UNAVAILABLE
            case = CASES.get(identifier)
            if case is not None:
                return fm.Reply(case.uldk, content_type="text/plain; charset=utf-8")
            if identifier == MISSING_PARCEL_ID:
                return fm.Reply(
                    fm.contract_bytes("uldk/brak_wynikow_nieistniejaca_dzialka.txt"),
                    content_type="text/plain; charset=utf-8",
                )
            raise LookupError(f"ULDK GetParcelById: identyfikator {identifier!r} nie jest zamrożony")
        if operation == "GetParcelByXY":
            match = re.fullmatch(r"(-?[\d.]+),(-?[\d.]+),2180", params.get("xy", ""))
            if match is None:
                raise LookupError(f"ULDK GetParcelByXY: nieoczekiwany parametr xy {params.get('xy')!r}")
            x, y = float(match.group(1)), float(match.group(2))
            case = _case_at(x, y)
            if case is not None:
                return fm.Reply(case.uldk, content_type="text/plain; charset=utf-8")
            # Punkt poza zamrożonymi komórkami: realna odpowiedź „brak wyników” (punkt na Bałtyku).
            return fm.Reply(
                fm.contract_bytes("uldk/brak_wynikow_baltyk.txt"), content_type="text/plain; charset=utf-8"
            )
        raise LookupError(f"ULDK: operacja {operation!r} nie jest zamrożona")

    def _uug(self, request: httpx.Request) -> fm.Reply:
        address = request.url.params.get("address", "")
        body = UUG_RESPONSES.get(address)
        if body is None:
            raise LookupError(f"UUG GetAddress: zapytanie {address!r} nie jest zamrożone")
        return fm.Reply(body, content_type="application/json; charset=utf-8")

    def _case_for_point(self, request: httpx.Request) -> ParcelCase | None:
        """Działka, której dotyczy zapytanie KIMPZP/NMT: wyznaczona po punkcie albo obrysie w żądaniu."""
        params = request.url.params
        values: list[float] = []
        bbox = params.get("bbox") or params.get("BBOX")
        if bbox:
            parts = [float(p) for p in bbox.split(",")]
            values = [(parts[0] + parts[2]) / 2, (parts[1] + parts[3]) / 2]
        polygon = params.get("polygon") or params.get("Polygon")
        if polygon:
            geometry = shapely_wkt.loads(polygon if polygon.upper().startswith("POLYGON") else f"POLYGON(({polygon}))")
            values = [geometry.centroid.x, geometry.centroid.y]
        if not values:
            return None
        return _case_at(values[0], values[1])

    def _kimpzp(self, request: httpx.Request) -> fm.Reply:
        case = self._case_for_point(request)
        if case is not None and case.kimpzp is not None:
            kind = "application/json" if case.kimpzp.startswith(b"{") else "text/html; charset=utf-8"
            return fm.Reply(case.kimpzp, content_type=kind)
        return fm.healthy_kimpzp()

    def _nmt_rest(self, request: httpx.Request) -> fm.Reply:
        case = self._case_for_point(request)
        if case is not None and case.nmt_rest is not None:
            return fm.Reply(case.nmt_rest, content_type="text/plain; charset=utf-8")
        return fm.healthy_nmt_rest()


# --- środowisko procesu (jak w macierzy failure injection) --------------------------------------------------------


def _fake_addrinfo(host: str, _port: Any = None, *_a: Any, **_k: Any) -> list[tuple[Any, ...]]:
    return [(2, 1, 6, "", (fm.PUBLIC_IP, 0))]


def install(upstream: FrozenUpstream) -> respx.MockRouter:
    """Podmienia warstwę HTTP procesu na ``upstream`` i wyłącza rozstrzyganie DNS (guardy SSRF nie odpytują DNS-u)."""
    from app.core.settings import settings
    from app.modules.imports.infrastructure.ogc_client import OgcClient
    from app.services import mpzp_fetch, uldk

    OgcClient._system_resolver = staticmethod(lambda host: (fm.PUBLIC_IP,))  # type: ignore[method-assign]
    OgcClient.__init__.__kwdefaults__["sleep"] = lambda _s: None  # type: ignore[index]
    uldk.ULDK_BACKOFF_S = 0.0
    uldk.ULDK_NO_RESULTS_RETRY_DELAY_S = 0.0
    mpzp_fetch.socket = types.SimpleNamespace(getaddrinfo=_fake_addrinfo, gaierror=OSError)  # type: ignore[assignment]
    settings.ru_mpzp_acts_enabled = True
    settings.ru_pog_discovery_enabled = True
    settings.terrain_relief_enabled = True
    router = respx.mock(assert_all_called=False, assert_all_mocked=False)
    router.start()
    router.route().mock(side_effect=upstream)
    return router


# --- API sterujące ------------------------------------------------------------------------------------------------


class FaultRequest(BaseModel):
    source: str
    scenario: str


class ProbeRequest(BaseModel):
    url: str


def reset_database() -> None:
    """Czyści dane analiz (działki, analizy i zależne wiersze) i zeruje sekwencje: analiza w każdym teście ma ``id`` 1."""
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        db.execute(text("TRUNCATE TABLE parcels, analyses RESTART IDENTITY CASCADE"))
        db.commit()


def make_control_app(upstream: FrozenUpstream) -> FastAPI:
    control = FastAPI(title="E2E control", docs_url=None, redoc_url=None, openapi_url=None)

    @control.get("/__e2e/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @control.post("/__e2e/reset")
    async def reset() -> dict[str, Any]:
        """Czysta baza, brak awarii, puste liczniki; lista naruszeń zostaje (czyta ją i czyści test)."""
        await asyncio.to_thread(reset_database)
        from app.modules.planning.composition import clear_ru_pog_query_cache
        from app.services.kiut_coverage import clear_kiut_coverage_cache

        await clear_kiut_coverage_cache()
        clear_ru_pog_query_cache()
        upstream.reset()
        return {"status": "reset"}

    @control.post("/__e2e/faults")
    def set_fault(body: FaultRequest) -> dict[str, Any]:
        if body.source not in fm.SOURCES:
            raise HTTPException(404, f"nieznane źródło {body.source!r}")
        fault = fm.fault_for(body.source, body.scenario)
        if fault is None or isinstance(fault, fm.NotApplicable):
            raise HTTPException(422, "komórka macierzy bez wstrzykiwania awarii HTTP")
        sd = fm.SOURCES[body.source]
        assert sd.route is not None
        with upstream._lock:
            upstream.faults[sd.route] = fault
        return {"route": sd.route, "scenario": body.scenario}

    @control.get("/__e2e/calls")
    def calls() -> dict[str, int]:
        return dict(upstream.calls)

    @control.get("/__e2e/violations")
    def violations() -> dict[str, list[str]]:
        return {"violations": list(upstream.violations)}

    @control.delete("/__e2e/violations")
    def clear_violations() -> dict[str, int]:
        with upstream._lock:
            cleared = len(upstream.violations)
            upstream.violations.clear()
        return {"cleared": cleared}

    @control.post("/__e2e/probe")
    async def probe(body: ProbeRequest) -> dict[str, Any]:
        """Wysyła żądanie z procesu backendu przez tę samą warstwę HTTP co adaptery — dowód blokady adresów spoza zbioru."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(body.url)
            return {"status": response.status_code, "reached_network": False}
        except httpx.HTTPError as exc:  # pragma: no cover - zależne od sieci
            return {"status": None, "error": type(exc).__name__}

    @control.post("/__e2e/pdf-text")
    async def pdf_text(request: Request) -> dict[str, Any]:
        """Tekst PDF (PyMuPDF) — test przeglądarkowy sprawdza treść pobranego raportu bez własnego parsera PDF."""
        import pymupdf

        body = await request.body()
        try:
            with pymupdf.open(stream=body, filetype="pdf") as document:
                pages = [page.get_text() for page in document]
        except Exception as exc:  # noqa: BLE001 - dowolna wada pliku to niepoprawny PDF
            raise HTTPException(422, f"to nie jest poprawny PDF: {type(exc).__name__}") from exc
        return {"pages": len(pages), "text": fm.squash(" ".join(pages))}

    @control.get("/__e2e/db/analysis/{analysis_id}")
    def db_analysis(analysis_id: int) -> dict[str, Any]:
        """Zapisane wiersze analizy czytane wprost z PostGIS (niezależnie od odpowiedzi API)."""
        from app.db.session import SessionLocal

        with SessionLocal() as db:
            row = db.execute(
                text(
                    "SELECT a.id, a.status, p.parcel_identifier, p.teryt, p.area_sqm "
                    "FROM analyses a JOIN parcels p ON p.id = a.parcel_id WHERE a.id = :id"
                ),
                {"id": analysis_id},
            ).mappings().first()
            if row is None:
                raise HTTPException(404, "brak analizy")
            zones = db.execute(
                text("SELECT zone_symbol FROM mpzp_zones WHERE analysis_id = :id ORDER BY id"), {"id": analysis_id}
            ).scalars().all()
            sources = db.execute(
                text("SELECT DISTINCT source_id FROM source_records WHERE analysis_id = :id ORDER BY source_id"),
                {"id": analysis_id},
            ).scalars().all()
        return {**dict(row), "zone_symbols": list(zones), "source_ids": list(sources)}

    return control


def seed_multizone_plan(artifact_dir: Path) -> None:
    """Lokalne wydanie wektora MPZP dla działki z Warszawy: dwie strefy (``1MN`` ok. 40%, ``2U`` ok. 60% obrysu).

    Strefy to granice wyprowadzone z realnego obrysu działki (ULDK), importowane produkcyjnym przypadkiem użycia
    ``run_mpzp_import`` do PostGIS — to dane lokalne (nie odpowiedź usługi), więc nie mają odpowiednika w żądaniach sieciowych.
    Obszar aktu obejmuje wyłącznie okolicę tej działki, więc pozostałe analizy E2E nie widzą stref.
    """
    from datetime import date, datetime, timezone

    from app.db.session import SessionLocal
    from app.modules.imports.application.common import ImportRelease
    from app.modules.imports.application.mpzp_import import run_mpzp_import
    from app.modules.imports.domain.mpzp import PlanningActRecord
    from app.modules.imports.infrastructure.artifacts import LocalArtifactStore
    from app.modules.imports.infrastructure.repository import SqlAlchemyImportRepository
    from app.shared.geometry import GeometryPayload
    from shapely.geometry import box
    from tests.mpzp_fixtures import StaticReader, zone
    from tests.test_imports_mpzp import _source

    teryt = "1465011"
    minx, miny, maxx, maxy = CASES[WARSZAWA_PARCEL_ID].region.bounds  # type: ignore[union-attr]
    minx, miny, maxx, maxy = minx + 2, miny + 2, maxx - 2, maxy - 2  # obwiednia działki (region ma bufor 2 m)
    cut = minx + 0.4 * (maxx - minx)
    pad = 50.0
    west = box(minx - pad, miny - pad, cut, maxy + pad)
    east = box(cut, miny - pad, maxx + pad, maxy + pad)
    plan = PlanningActRecord(
        act_identifier="e2e-mpzp-srodmiescie",
        resolution_number="E2E/1/2026",
        resolution_date=date(2026, 3, 1),
        teryt=teryt,
        name="Plan lokalny E2E (strefy wyprowadzone z obrysu działki)",
        boundary=GeometryPayload(box(minx - pad, miny - pad, maxx + pad, maxy + pad).wkt),
        zones=(
            zone("1MN", west.wkt, "single_family_housing"),
            zone("2U", east.wkt, "services"),
        ),
        document_url=None,
    )
    source_id = "mpzp_e2e_srodmiescie"
    with SessionLocal() as session:
        repository = SqlAlchemyImportRepository(session, _source(source_id), LocalArtifactStore(artifact_dir))
        result = run_mpzp_import(
            StaticReader(plan, content=b"e2e-mpzp-srodmiescie"),
            source_id,
            repository,
            release=ImportRelease(
                source_id,
                "e2e-1",
                datetime.now(timezone.utc),
                publication_allowed=True,
                dry_run=False,
                teryt_scope=(teryt,),
            ),
        )
        session.commit()
    if result.status != "succeeded":  # pragma: no cover - błąd środowiska
        raise RuntimeError(f"import lokalnego wektora MPZP nie powiódł się: {result.status}")


async def serve(app: Any, port: int) -> None:
    import uvicorn

    config = uvicorn.Config(app, host="0.0.0.0", port=port, log_level="warning", access_log=False)
    await uvicorn.Server(config).serve()


async def main() -> None:
    from app.main import app as api

    upstream = FrozenUpstream()
    install(upstream)
    seed_multizone_plan(Path(os.environ.get("IMPORT_ARTIFACT_STORAGE_DIR", "/tmp/e2e-import-artifacts")))
    control_port = int(os.environ.get("E2E_CONTROL_PORT", "9000"))
    await asyncio.gather(serve(api, 8000), serve(make_control_app(upstream), control_port))


if __name__ == "__main__":  # pragma: no cover - punkt wejścia kontenera
    asyncio.run(main())
