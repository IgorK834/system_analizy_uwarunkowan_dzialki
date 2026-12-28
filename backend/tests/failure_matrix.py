"""Macierz failure injection całego ``POST /analyze`` (BK-604, AU-601): źródło × awaria → oczekiwany stan sekcji.

Moduł zawiera definicję macierzy (źródła, scenariusze, komórki N/A z uzasadnieniem), zamrożone odpowiedzi
„zdrowych” usług zewnętrznych, generator awarii na poziomie HTTP oraz obserwację odpowiedzi API. Testy
(``test_failure_injection_analyze.py``) uruchamiają prawdziwą aplikację FastAPI na PostGIS, a każde żądanie
wychodzące przechodzi przez ``respx`` — żaden adapter, parser ani warstwa orkiestracji nie jest zastąpiona atrapą.

Bazą „zdrowych” odpowiedzi są nieprzetworzone fixtures z ``tests/fixtures`` (kontrakty źródeł: ULDK, KIMPZP, RU,
ISOK, GDOŚ, NMT REST i WCS; pusta odpowiedź KIUT ``GetFeatureInfo`` to realna, zamrożona odpowiedź z 2026-12-16,
``fixtures/source_contracts/kiut_wms``). Wyjątki opisane w README wyników: „zdrowa” odpowiedź KIUT z pokryciem powiatu
(tabela z ``test_kiut_coverage`` — usługa nie publikowała w dniu zamrożenia żadnego pokrytego powiatu), dokument uchwały (PDF zbudowany z realnego tekstu uchwały
XII/131/11 ze zbioru ``mpzp_live``, bo PDF-ów nie ma w repozytorium) oraz treści awarii, których usługi nie
udostępniają na żądanie (ucięcie, HTML zamiast XML, przeciążenie): są wyprowadzane z realnych odpowiedzi tej samej usługi.
"""

from __future__ import annotations

import functools
import gzip
import io
import json
import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import httpx

TESTS_DIR: Final[Path] = Path(__file__).resolve().parent
CONTRACTS: Final[Path] = TESTS_DIR / "fixtures" / "source_contracts"
TERRAIN: Final[Path] = TESTS_DIR / "fixtures" / "terrain"
MPZP_LIVE: Final[Path] = TESTS_DIR / "fixtures" / "mpzp_live"

# Działka kontrolna: obrys ``GetMinMaxByPolygon`` z realnego pomiaru NMT (Warszawa, Hmin 112,3 / Hmax 115,7), a okno
# GeoTIFF WCS jest zamrożone dla tej samej geometrii. Odpowiedź ULDK ma realny format (kod ``0``, wiersz ``id|SRID;WKT|id``).
PARCEL_ID: Final[str] = "146510_8.0502.9901/1"
PARCEL_WKT: Final[str] = "POLYGON((637000 486000,637100 486000,637100 486100,637000 486100,637000 486000))"
PUBLIC_IP: Final[str] = "93.184.216.34"
PRIVATE_IP: Final[str] = "10.0.0.7"
EVIL_HOST: Final[str] = "evil.example.test"

DOCUMENT_URL_HOST: Final[str] = "www.bip.krakow.pl"
# Rozmiar „za dużej” odpowiedzi dla usług bez limitu w adapterze (limit istnieje albo nie — komórka to rozstrzyga).
UNBOUNDED_PROBE_BYTES: Final[int] = 12 * 1024 * 1024

# Źródło → klucz trasy zewnętrznej (``route``) rozpoznawany po hoście i ścieżce żądania.
ROUTES: Final[tuple[str, ...]] = (
    "uldk",
    "kimpzp",
    "ru_mpzp",
    "ru_pog",
    "isok",
    "gdos",
    "nmt_rest",
    "nmt_wcs",
    "kiut_wms",
    "document",
    "sopo",
    "pig_geology",
    "soils_wms",
    "cpk_wfs",
    "bazaazbestowa_wfs",
)


def route_of(request: httpx.Request) -> str | None:
    host, path = request.url.host, request.url.path
    if host == "uldk.gugik.gov.pl":
        return "uldk"
    if host == "mapy.geoportal.gov.pl" and "KrajowaIntegracjaMiejscowychPlanow" in path:
        return "kimpzp"
    if host == "rejestr-urbanistyczny.gov.pl" and "/app-mpzp/" in path:
        return "ru_mpzp"
    if host == "rejestr-urbanistyczny.gov.pl" and "/app-pog/" in path:
        return "ru_pog"
    if host == "wody.isok.gov.pl":
        return "isok"
    if host == "sdi.gdos.gov.pl":
        return "gdos"
    if host == "services.gugik.gov.pl" and "/nmt" in path:
        return "nmt_rest"
    if host == "mapy.geoportal.gov.pl" and "NMT/GRID1/WCS" in path:
        return "nmt_wcs"
    if host == "integracja.gugik.gov.pl":
        return "kiut_wms"
    if host == "cbdgmapa.pgi.gov.pl" and ("/sopo_obszary/" in path or "/sopo_stan/" in path):
        return "sopo"
    if host == "cbdgmapa.pgi.gov.pl" and (
        "/geoinz/pmgip300k/" in path or "/hydrogeologia/cbdh_otwory/" in path or "/cbdg_otwory/MapServer" in path
    ):
        return "pig_geology"
    if host == "mapy.geoportal.gov.pl" and "/MapaGlebowoRolnicza/" in path:
        return "soils_wms"
    if host == "mapy.geoportal.gov.pl" and "/CPK/CentralnyPortKomunikacyjny" in path:
        return "cpk_wfs"
    if host == "esip.bazaazbestowa.gov.pl":
        return "bazaazbestowa_wfs"
    if host == DOCUMENT_URL_HOST:
        return "document"
    return None


def contract_bytes(name: str) -> bytes:
    return (CONTRACTS / name).read_bytes()


def terrain_bytes(name: str) -> bytes:
    return (TERRAIN / name).read_bytes()


def ru_pog_bytes(case: str, type_name: str) -> bytes:
    manifest = json.loads((CONTRACTS / "ru_pog_features" / "manifest.json").read_text("utf-8"))
    for item in manifest["cases"][case]["requests"]:
        if item["type_name"] == type_name and item["start_index"] == 0:
            return gzip.decompress((CONTRACTS / "ru_pog_features" / item["file"]).read_bytes())
    raise KeyError(type_name)


# --- zdrowe odpowiedzi (zamrożone) ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Reply:
    """Odpowiedź HTTP usługi: status, treść i nagłówek ``Content-Type``."""

    body: bytes
    status: int = 200
    content_type: str = "text/xml; charset=utf-8"
    headers: tuple[tuple[str, str], ...] = ()

    def response(self, request: httpx.Request | None = None) -> httpx.Response:
        headers = {"content-type": self.content_type, **dict(self.headers)}
        return httpx.Response(self.status, content=self.body, headers=headers, request=request)


def _gml(name: str) -> str:
    return "application/gml+xml; version=3.2"


def healthy_uldk() -> Reply:
    body = f"0\n{PARCEL_ID}|SRID=2180;{PARCEL_WKT}|{PARCEL_ID}\n".encode()
    return Reply(body, content_type="text/plain; charset=utf-8")


def healthy_kimpzp() -> Reply:
    return Reply(contract_bytes("kimpzp/krakow_126105_9.0001.580_4.html"), content_type="text/html; charset=utf-8")


def healthy_ru_mpzp() -> Reply:
    """Realna, poprawna i pusta odpowiedź RU dla działki w Warszawie (brak aktów)."""
    return Reply(contract_bytes("ru_mpzp_acts/warszawa_146510_8.0502.1_3__acts.xml"), content_type=_gml(""))


def healthy_ru_pog(type_name: str) -> Reply:
    return Reply(ru_pog_bytes("real-001-146510-8-0502-1-3", type_name), content_type=_gml(""))


def healthy_isok() -> Reply:
    # Nagranie przycięto z 3 obiektów do 1, a nagłówek został (numberMatched=3, numberReturned=1). Adapter uznaje taką
    # odpowiedź za uciętą i dopytuje stronami, więc atrapa podaje liczbę zgodną z treścią.
    body = contract_bytes("isok_getfeature.xml")
    assert body.count(b'numberMatched="3"') == 1
    body = body.replace(b'numberMatched="3"', b'numberMatched="1"')
    return Reply(body, content_type="text/xml; subtype=gml/3.2.1")


def healthy_gdos() -> Reply:
    """Realna, poprawna i pusta kolekcja GDOŚ (``numberReturned=0``)."""
    return Reply(
        contract_bytes("gdos_proximity/gora-kalwaria-monuments-surface-empty.xml"),
        content_type="text/xml; subtype=gml/3.2",
    )


def healthy_nmt_rest() -> Reply:
    return Reply(contract_bytes("nmt_getminmaxbypolygon.txt"), content_type="text/plain; charset=utf-8")


def healthy_wcs_describe() -> Reply:
    return Reply(terrain_bytes("wcs_describecoverage.xml"), content_type="text/xml")


def healthy_wcs_coverage() -> Reply:
    return Reply(terrain_bytes("wcs_getcoverage_warszawa_parcel_window.tif"), content_type="image/tiff")


KIUT_COVERED_HTML: Final[str] = (
    '<html><body><table class="featureInfo"><tr><th>id</th><th>Nazwa powiatu</th></tr>'
    "<tr><td>1</td><td>powiat m. st. Warszawa</td></tr></table></body></html>"
)


def healthy_kiut_wms() -> Reply:
    return Reply(KIUT_COVERED_HTML.encode(), content_type="text/html; charset=utf-8")


_DOC_PAGES: Final[tuple[int, ...]] = (0, 1, 2, 3, 10, 11)


@functools.lru_cache(maxsize=1)
def healthy_document_pdf() -> bytes:
    """Tekst uchwały XII/131/11 (Kraków, Stare Miasto) z realnych stron zbioru ``mpzp_live`` jako tekstowy PDF.

    Strony dzielone są na bloki mieszczące się w ramce strony, bo dłuższy tekst znikałby z PDF.
    """
    from tests.mpzp_fixtures import text_pdf

    pages = json.loads((MPZP_LIVE / "krakow_stare_miasto_xii_131_11" / "pages.json").read_text("utf-8"))["pages"]
    blocks: list[str] = []
    for index in _DOC_PAGES:
        lines = pages[index].splitlines()
        chunk: list[str] = []
        size = 0
        for line in lines:
            if size + len(line) > 1700 and chunk:
                blocks.append("\n".join(chunk))
                chunk, size = [], 0
            chunk.append(line)
            size += len(line) + 1
        if chunk:
            blocks.append("\n".join(chunk))
    return text_pdf(tuple(blocks))


def healthy_document() -> Reply:
    return Reply(healthy_document_pdf(), content_type="application/pdf")


def healthy_sopo(request: httpx.Request) -> Reply:
    """SOPO10k (#315): syntetyczna, poprawna odpowiedź „gmina poza wykazem opracowań” (pusta warstwa stanu i brak stref).

    Działki macierzy (Kraków) nie mają zamrożonych odpowiedzi SOPO; prawdziwe zamrożone odpowiedzi są w
    ``fixtures/source_contracts/sopo`` (kontrakt). Status sekcji to ``no_coverage`` (poza zakresem), nigdy „brak osuwisk”.
    """
    if "sopo_stan" in request.url.path:
        return Reply(b'{"features": []}', content_type="application/json")
    return Reply(b'{"results": []}', content_type="application/json")


def healthy_pig_geology(request: httpx.Request) -> Reply:
    """Geologia PIG-PIB (#320): syntetyczna, poprawna odpowiedź „brak wydzieleń i obiektów” (pusta lista cech).

    Działki macierzy nie mają zamrożonych odpowiedzi geologii; prawdziwe są w ``fixtures/source_contracts/pig_geology``
    (kontrakt). Status sekcji to ``no_coverage`` (brak poligonu mapy), nigdy „dobre warunki” ani „brak wody”.
    """
    return Reply(b'{"features": []}', content_type="application/json")


def healthy_soils_wms(_request: httpx.Request) -> Reply:
    """Mapa glebowo-rolnicza (#321): syntetyczna, poprawna odpowiedź „punkt poza zasięgiem opracowania” (pusta ``FeatureInfoResponse``).

    Działki macierzy nie mają zamrożonych odpowiedzi gleb; prawdziwe są w ``fixtures/source_contracts/soil_agri_wms`` (kontrakt).
    Status sekcji to ``no_coverage``, nigdy „brak gleb”.
    """
    return Reply(b'<?xml version="1.0" encoding="UTF-8"?><FeatureInfoResponse xmlns="http://www.esri.com/wms"></FeatureInfoResponse>')


def healthy_cpk_wfs(_request: httpx.Request) -> Reply:
    """Port Polska (#322): poprawna, pusta kolekcja WFS 2.0 (``numberMatched=0``) — status podwarstwy ``no_match`` (sprawdzono, brak obszaru).

    Prawdziwe odpowiedzi usługi są zamrożone w ``fixtures/source_contracts/cpk_wfs`` (kontrakt).
    """
    body = (
        b'<?xml version="1.0" encoding="UTF-8"?><wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        b'numberMatched="0" numberReturned="0" timeStamp="2026-12-22T00:00:00"/>'
    )
    return Reply(body, content_type="text/xml; subtype=gml/3.2")


def healthy_bazaazbestowa_wfs(request: httpx.Request) -> Reply:
    """Baza Azbestowa (#319): zapytanie o pokrycie gminy (``cql_filter``) zwraca ``numberMatched=500`` (gmina prowadzi inwentaryzację), zapytanie
    o obszar — poprawną pustą kolekcję (``no_match``: sprawdzono, brak wpisu w promieniu). Rzeczywiste odpowiedzi są zamrożone w
    ``fixtures/source_contracts/bazaazbestowa_wfs`` (kontrakt)."""
    commune = any(key.lower() == "cql_filter" for key in request.url.params)
    matched, returned = ("500", "0") if commune else ("0", "0")
    body = (
        '<?xml version="1.0" encoding="UTF-8"?><wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        f'numberMatched="{matched}" numberReturned="{returned}" timeStamp="2026-12-22T00:00:00Z"/>'
    ).encode()
    return Reply(body, content_type="text/xml; subtype=gml/3.2")


HEALTHY: Final[dict[str, Callable[[httpx.Request], Reply]]] = {
    "uldk": lambda _r: healthy_uldk(),
    "kimpzp": lambda _r: healthy_kimpzp(),
    "ru_mpzp": lambda _r: healthy_ru_mpzp(),
    "ru_pog": lambda r: healthy_ru_pog(r.url.params["typeNames"].removeprefix("app-pog:")),
    "isok": lambda _r: healthy_isok(),
    "gdos": lambda _r: healthy_gdos(),
    "nmt_rest": lambda _r: healthy_nmt_rest(),
    "nmt_wcs": lambda r: (
        healthy_wcs_describe() if r.url.params.get("request", "").lower() == "describecoverage" else healthy_wcs_coverage()
    ),
    "kiut_wms": lambda _r: healthy_kiut_wms(),
    "document": lambda _r: healthy_document(),
    "sopo": healthy_sopo,
    "pig_geology": healthy_pig_geology,
    "soils_wms": healthy_soils_wms,
    "cpk_wfs": healthy_cpk_wfs,
    "bazaazbestowa_wfs": healthy_bazaazbestowa_wfs,
}


# --- generatory awarii ------------------------------------------------------------------------------------------


@dataclass
class Fault:
    """Awaria jednej usługi: odpowiedź podstawiona w miejsce zdrowej albo wyjątek transportu.

    ``only`` zawęża awarię do żądań spełniających warunek (np. jedna warstwa GDOŚ albo operacja ``GetCoverage``).
    """

    reply: Reply | None = None
    raises: Callable[[httpx.Request], Exception] | None = None
    only: Callable[[httpx.Request], bool] | None = None
    note: str = ""

    def matches(self, request: httpx.Request) -> bool:
        return self.only is None or self.only(request)

    def apply(self, request: httpx.Request) -> httpx.Response:
        if self.raises is not None:
            raise self.raises(request)
        assert self.reply is not None
        return self.reply.response(request)


@dataclass(frozen=True)
class DbFault:
    """Awaria bazy dla źródła lokalnego: prawdziwy błąd PostgreSQL wywołany przez przepisanie instrukcji SQL.

    Zdarzenie ``before_cursor_execute`` silnika podmienia każdą instrukcję odwołującą się do tabel źródła (i spełniającą
    ``statement_filter``), więc błąd powstaje w serwerze bazy i przechodzi przez sterownik oraz SQLAlchemy tak jak w
    produkcji: ``connection_lost`` kończy backend (``pg_terminate_backend``), ``table_missing`` odwołuje się do
    nieistniejącej relacji (SQLSTATE 42P01), ``timeout`` ustawia ``statement_timeout`` 100 ms i uruchamia ``pg_sleep``
    (SQLSTATE 57014).
    """

    kind: str  # connection_lost | table_missing | timeout
    tables: tuple[str, ...]
    statement_filter: str | None = None


_SQL_CONTROL = re.compile(r"^\s*(SET|RESET|SHOW|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE|SELECT\s+set_config)\b", re.I)


class DbInjector:
    """Wstrzykiwanie awarii bazy do silnika SQLAlchemy; ``hits`` liczy przepisane instrukcje."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine
        self._hook: Callable[..., Any] | None = None
        self.hits = 0

    def install(self, fault: DbFault) -> None:
        from sqlalchemy import event

        self.remove()
        tables = re.compile(r"\b(" + "|".join(re.escape(t) for t in fault.tables) + r")\b", re.I)
        extra = re.compile(fault.statement_filter) if fault.statement_filter else None

        def hook(conn, cursor, statement, parameters, context, executemany):  # type: ignore[no-untyped-def]
            if _SQL_CONTROL.match(statement) or not tables.search(statement):
                return statement, parameters
            if extra is not None and not extra.search(statement):
                return statement, parameters
            self.hits += 1
            if fault.kind == "table_missing":
                return tables.sub(lambda m: m.group(1) + "__injected_missing", statement), parameters
            if fault.kind == "timeout":
                cursor.execute("SET LOCAL statement_timeout = 100")
                return "SELECT pg_sleep(2)", {}
            return "SELECT pg_terminate_backend(pg_backend_pid())", {}

        event.listen(self._engine, "before_cursor_execute", hook, retval=True)
        self._hook = hook

    def remove(self) -> None:
        if self._hook is not None:
            from sqlalchemy import event

            event.remove(self._engine, "before_cursor_execute", self._hook)
            self._hook = None


@dataclass(frozen=True)
class NotApplicable:
    """Komórka N/A: scenariusz nie ma odpowiednika w tym źródle (uzasadnienie trafia do wyników)."""

    reason: str


SCENARIOS: Final[tuple[str, ...]] = (
    "timeout",
    "connection_reset",
    "http_5xx",
    "empty_body",
    "malformed_body",
    "html_instead_of_xml",
    "service_exception_200",
    "wrong_crs",
    "oversized_payload",
    "missing_layer",
    "corrupted_zip",
    "disallowed_source",
    "catalog_guard",
    "stale_cache",
    "no_local_data",
    "db_connection_lost",
    "db_table_missing",
    "db_query_timeout",
    "empty_partition",
)

#: Scenariusze awarii bazy (PostGIS) dla źródeł lokalnych (#387, D-17); w macierzy zastępują komórki N/A.
DB_SCENARIOS: Final[frozenset[str]] = frozenset(
    {"db_connection_lost", "db_table_missing", "db_query_timeout", "empty_partition"}
)

SCENARIO_LABELS: Final[dict[str, str]] = {
    "timeout": "przekroczenie czasu odpowiedzi",
    "connection_reset": "zerwane połączenie",
    "http_5xx": "HTTP 503",
    "empty_body": "pusta odpowiedź HTTP 200",
    "malformed_body": "uszkodzony (ucięty) XML/GML/tekst/PDF",
    "html_instead_of_xml": "strona HTML zamiast oczekiwanej treści",
    "service_exception_200": "ServiceException/ExceptionReport przy HTTP 200",
    "wrong_crs": "zły układ współrzędnych",
    "oversized_payload": "odpowiedź ponad limit rozmiaru",
    "missing_layer": "brak warstwy/typeName/pokrycia (zmiana schematu)",
    "corrupted_zip": "uszkodzone archiwum ZIP",
    "disallowed_source": "źródło niedozwolone (przekierowanie poza allowlistę, host spoza listy, SSRF)",
    "catalog_guard": "źródło zablokowane przez guard katalogu",
    "stale_cache": "przeterminowany cache i awaria źródła",
    "no_local_data": "brak lokalnych danych (brak aktywnego wydania/kontraktu)",
    "db_connection_lost": "baza niedostępna: zerwane połączenie w trakcie zapytania do źródła lokalnego",
    "db_table_missing": "brak tabeli źródła lokalnego (UndefinedTable)",
    "db_query_timeout": "przekroczony statement_timeout zapytania do źródła lokalnego",
    "empty_partition": "aktywne wydanie bez wierszy (pusta partycja importu)",
}

HTML_ERROR_PAGE: Final[bytes] = (
    "<!DOCTYPE html><html><head><title>Błąd bramy</title></head><body><h1>502 Bad Gateway</h1>"
    "<p>Usługa tymczasowo niedostępna.</p></body></html>"
).encode()


def truncated(body: bytes, ratio: float = 0.5) -> bytes:
    """Ucięcie w połowie treści: jak zerwany transfer albo przerwane generowanie odpowiedzi."""
    return body[: max(1, int(len(body) * ratio))]


def oversized_xml(limit: int) -> bytes:
    """Poprawny początek kolekcji WFS, potem wypełnienie do ``limit + 1`` bajtów."""
    prefix = b'<?xml version="1.0"?><wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0">'
    return prefix + b" " * (limit + 1 - len(prefix))


def timeout_fault(only: Callable[[httpx.Request], bool] | None = None) -> Fault:
    return Fault(raises=lambda r: httpx.ReadTimeout("injected: czas odpowiedzi przekroczony", request=r), only=only)


def reset_fault(only: Callable[[httpx.Request], bool] | None = None) -> Fault:
    return Fault(raises=lambda r: httpx.ReadError("injected: connection reset by peer", request=r), only=only)


def status_fault(status: int = 503, only: Callable[[httpx.Request], bool] | None = None) -> Fault:
    return Fault(Reply(b"Service Unavailable", status=status, content_type="text/plain"), only=only)


def redirect_fault(only: Callable[[httpx.Request], bool] | None = None) -> Fault:
    """Przekierowanie na obcy host: klient nie może podążyć za adresem poza allowlistą."""
    return Fault(
        Reply(b"", status=302, content_type="text/plain", headers=(("location", f"https://{EVIL_HOST}/steal"),)),
        only=only,
    )


def html_fault(only: Callable[[httpx.Request], bool] | None = None) -> Fault:
    return Fault(Reply(HTML_ERROR_PAGE, content_type="text/html; charset=utf-8"), only=only)


def empty_fault(content_type: str = "text/xml", only: Callable[[httpx.Request], bool] | None = None) -> Fault:
    return Fault(Reply(b"", content_type=content_type), only=only)


def ows_exception(
    code: str,
    text: str,
    *,
    status: int = 200,
    version: str = "2.0.0",
    only: Callable[[httpx.Request], bool] | None = None,
) -> Fault:
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" version="{version}">'
        f'<ows:Exception exceptionCode="{code}"><ows:ExceptionText>{text}</ows:ExceptionText></ows:Exception>'
        "</ows:ExceptionReport>"
    ).encode()
    return Fault(Reply(body, status=status, content_type="text/xml"), only=only)


def wms_exception(code: str, text: str) -> Fault:
    body = (
        '<?xml version="1.0" encoding="UTF-8"?><ServiceExceptionReport version="1.1.1">'
        f'<ServiceException code="{code}">{text}</ServiceException></ServiceExceptionReport>'
    ).encode()
    return Fault(Reply(body, content_type="application/vnd.ogc.se_xml"))


def raw_fault(
    body: bytes,
    content_type: str = "text/xml",
    status: int = 200,
    headers: tuple[tuple[str, str], ...] = (),
    only: Callable[[httpx.Request], bool] | None = None,
) -> Fault:
    return Fault(Reply(body, status=status, content_type=content_type, headers=headers), only=only)


def corrupted_zip_bytes() -> bytes:
    """Poprawny nagłówek ZIP z uszkodzoną resztą: ``zipfile`` musi odrzucić archiwum."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("uchwala.pdf", healthy_document_pdf())
    data = bytearray(buffer.getvalue())
    return bytes(data[: len(data) // 2])


def _type_is(type_name: str) -> Callable[[httpx.Request], bool]:
    return lambda request: request.url.params.get("typeNames", "").endswith(type_name)


def _wcs_op(operation: str) -> Callable[[httpx.Request], bool]:
    return lambda request: request.url.params.get("request", "").lower() == operation.lower()


# --- definicja źródeł -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceDef:
    """Źródło macierzy: trasa HTTP, rodzaj odpowiedzi i sekcje odpowiedzi API, których dotyczy awaria."""

    key: str
    label: str
    route: str | None
    body_kind: str  # xml | html | text | tiff | pdf | uldk | local
    size_limit: int | None
    #: klucze odcisku odpowiedzi (``fingerprint``), które awaria tego źródła ma prawo zmienić
    affects: frozenset[str]
    #: nazwa sekcji w ``section_quality.sections`` (albo ``None``)
    quality_section: str | None = None
    notes: str = ""
    #: tabele PostGIS źródła lokalnego (wstrzykiwanie awarii bazy); puste = źródło nie leży w PostGIS
    db_tables: tuple[str, ...] = ()
    #: dodatkowy wzorzec instrukcji SQL (np. zapytania dostępności używają ``ST_MakePoint``, kontekst BDOT — ``ST_GeomFromText``)
    db_filter: str | None = None
    #: profil zasiewu bazy dla zdrowej analizy źródła (``bdot`` | ``pog`` | ``None`` = pusta baza)
    seed: str | None = None


SOURCES: Final[dict[str, SourceDef]] = {
    s.key: s
    for s in (
        SourceDef("uldk", "ULDK (identyfikacja działki)", "uldk", "uldk", None, frozenset({"*"})),
        SourceDef(
            "kimpzp",
            "KIMPZP (discovery MPZP, WMS GetFeatureInfo)",
            "kimpzp",
            "html",
            None,
            frozenset({"kimpzp", "mpzp_channel_kimpzp", "mpzp_document", "mpzp_zones"}),
            "mpzp",
        ),
        SourceDef(
            "ru_mpzp",
            "Rejestr Urbanistyczny — akty MPZP (WFS app-mpzp)",
            "ru_mpzp",
            "xml",
            8 * 1024 * 1024,
            frozenset({"mpzp_channel_ru"}),
            "mpzp",
        ),
        SourceDef(
            "ru_pog",
            "Rejestr Urbanistyczny — discovery POG (WFS app-pog)",
            "ru_pog",
            "xml",
            16 * 1024 * 1024,
            frozenset({"pog"}),
            "pog",
        ),
        SourceDef("isok", "ISOK — strefy zagrożenia powodziowego (WFS)", "isok", "xml", 32 * 1024 * 1024,
                  frozenset({"flood"}), "flood"),
        SourceDef("gdos", "GDOŚ — formy ochrony przyrody (WFS, 14 warstw)", "gdos", "xml", 16 * 1024 * 1024,
                  frozenset({"nature"}), "nature"),
        SourceDef("nmt_rest", "NMT — REST GetMinMaxByPolygon", "nmt_rest", "text", None,
                  frozenset({"terrain_rest", "terrain_relief"}), "terrain"),
        SourceDef("nmt_wcs", "NMT — WCS GetCoverage (spadek i ekspozycja)", "nmt_wcs", "tiff", 8 * 1024 * 1024,
                  frozenset({"terrain_rest", "terrain_relief"}), "terrain"),
        SourceDef("kiut_preview", "KIUT — podgląd pokrycia (WMS GetFeatureInfo)", "kiut_wms", "html", None,
                  frozenset({"kiut_preview"}), "utilities"),
        SourceDef("mpzp_document", "Dokument uchwały MPZP (BIP: PDF/ZIP/HTML)", "document", "pdf", 50 * 1024 * 1024,
                  frozenset({"mpzp_document", "mpzp_zones"}), "mpzp"),
        SourceDef("kiut_vector", "KIUT — wektor sieci (WFS, guard katalogu)", None, "local", None,
                  frozenset(), "utilities", "Źródło zablokowane w katalogu: zapytanie sieciowe nie powstaje."),
        SourceDef("pog_local", "POG — lokalny stan krajowy PostGIS", None, "local", None, frozenset({"pog"}), "pog",
                  db_tables=("pog_registry_states", "planning_features", "plan_boundaries"), seed="pog"),
        SourceDef("bdot_road", "BDOT10k — droga (lokalne wydanie)", None, "local", None, frozenset({"road", "accessibility"}), "transport",
                  db_tables=("bdot_roads",), db_filter="ST_GeomFromText", seed="bdot"),
        SourceDef("bdot_buildings", "BDOT10k — zabudowa sąsiednia (lokalne wydanie)", None, "local", None,
                  frozenset({"buildings"}), "buildings", db_tables=("bdot_buildings",), db_filter="ST_GeomFromText",
                  seed="bdot"),
        SourceDef("land_cover", "BDOT10k — pokrycie terenu i lasy (lokalne wydanie)", None, "local", None,
                  frozenset({"land_cover"}), "land_cover", db_tables=("bdot_landcover", "bdot_releases"),
                  db_filter=r"'land_cover'|bdot_landcover", seed="bdot"),
        SourceDef("bdot_release", "BDOT10k — rejestr wydań (wspólny dla drogi, zabudowy, pokrycia i dostępności)", None,
                  "local", None, frozenset({"road", "buildings", "land_cover", "accessibility"}), "transport",
                  db_tables=("bdot_releases",), seed="bdot"),
        SourceDef("accessibility", "Dostępność — sieć dróg i punkty usług z BDOT10k (osobna sesja)", None, "local", None,
                  frozenset({"accessibility", "road"}), None, db_tables=("bdot_releases", "bdot_roads", "bdot_network_features"),
                  db_filter="ST_MakePoint", seed="bdot"),
        SourceDef("permits", "Pozwolenia GUNB (lokalne partycje, osobna sesja)", None, "local", None,
                  frozenset({"permits"}), None, db_tables=("permit_partitions", "building_permits")),
        SourceDef("mpzp_vector", "MPZP — lokalne wydzielenia wektorowe (land_use_areas)", None, "local", None,
                  frozenset(), "mpzp", db_tables=("land_use_areas",)),
        SourceDef("egib", "EGiB — dane ewidencyjne (kontrakt wymagany)", None, "local", None, frozenset(), "egib"),
    )
}

NETWORK_SOURCES: Final[tuple[str, ...]] = tuple(k for k, s in SOURCES.items() if s.route)
LOCAL_SOURCES: Final[tuple[str, ...]] = tuple(k for k, s in SOURCES.items() if not s.route)
CATALOG_GUARDED: Final[frozenset[str]] = frozenset({"ru_mpzp", "ru_pog", "nmt_wcs", "kiut_vector"})
ALLOWLIST_BY_SETTING: Final[frozenset[str]] = frozenset({"isok", "gdos"})

_HEALTHY_SAMPLE: Final[dict[str, Callable[[], bytes]]] = {
    "uldk": lambda: healthy_uldk().body,
    "kimpzp": lambda: healthy_kimpzp().body,
    "ru_mpzp": lambda: contract_bytes("ru_mpzp_acts/bielsko_biala_246101_1.0056.155_3__acts.xml"),
    "ru_pog": lambda: contract_bytes("ru_mpzp_acts/bielsko_biala_246101_1.0056.155_3__acts.xml"),
    "isok": lambda: healthy_isok().body,
    "gdos": lambda: contract_bytes("gdos_getfeature.xml"),
    "nmt_rest": lambda: healthy_nmt_rest().body,
    "nmt_wcs": lambda: healthy_wcs_coverage().body,
    "kiut_preview": lambda: healthy_kiut_wms().body,
    "mpzp_document": healthy_document_pdf,
}

CONTENT_TYPES: Final[dict[str, str]] = {
    "xml": "text/xml",
    "html": "text/html; charset=utf-8",
    "text": "text/plain; charset=utf-8",
    "tiff": "image/tiff",
    "pdf": "application/pdf",
    "uldk": "text/plain; charset=utf-8",
}


_POG_VERSIONS = (
    "SELECT pav.id FROM planning_act_versions pav JOIN planning_acts pa ON pa.id = pav.planning_act_id WHERE pa.kind = 'pog'"
)

#: Pusta partycja importu: wydanie jest aktywne i opisuje swoją zawartość, ale tabela obiektów nie ma wierszy
#: (wycięty lub niedokończony import). Instrukcje wykonuje test po policzeniu zdrowego punktu odniesienia.
EMPTY_PARTITION_SQL: Final[dict[str, tuple[str, ...]]] = {
    "bdot_road": ("DELETE FROM bdot_roads",),
    "bdot_buildings": ("DELETE FROM bdot_buildings",),
    "land_cover": (
        "UPDATE bdot_releases SET class_stats = jsonb_set(class_stats, '{land_cover}', '{\"complete\": true}'::jsonb, true)",
    ),
    "accessibility": ("DELETE FROM bdot_roads", "DELETE FROM bdot_network_features"),
    "pog_local": (
        f"DELETE FROM planning_features WHERE planning_act_version_id IN ({_POG_VERSIONS})",
        f"DELETE FROM plan_boundaries WHERE planning_act_version_id IN ({_POG_VERSIONS})",
    ),
}
EMPTY_PARTITION_NA: Final[dict[str, str]] = {
    "bdot_release": "rejestr wydań bez wiersza to brak aktywnego wydania (scenariusz ``no_local_data``)",
    "permits": "partycja GUNB bez wierszy jest poprawnym importem (``rows_stored=0``) i daje ``no_match`` z pokryciem",
    "mpzp_vector": "baza testowa nie zawiera wydzieleń wektorowych MPZP — pusta partycja jest stanem bazowym (``no_local_data``)",
}


def fault_for(source: str, scenario: str, *, tmp_path: Path | None = None) -> Fault | DbFault | NotApplicable | None:
    """Awaria dla komórki macierzy; ``None`` oznacza brak wstrzykiwania (komórki lokalne i guard katalogu)."""
    sd = SOURCES[source]
    if scenario == "stale_cache":
        scenario = "db_query_timeout" if sd.db_tables else "timeout"
    if scenario in DB_SCENARIOS:
        if not sd.db_tables:
            return NotApplicable("źródło nie leży w PostGIS (sieciowe albo zablokowane w katalogu) — brak zapytań do bazy")
        if scenario == "empty_partition":
            if source in EMPTY_PARTITION_SQL:
                return None
            return NotApplicable(EMPTY_PARTITION_NA.get(source, "brak odpowiednika pustej partycji dla tego źródła"))
        return DbFault(scenario.removeprefix("db_"), sd.db_tables, sd.db_filter)
    if sd.route is None:
        if scenario in {"no_local_data"} or (scenario == "catalog_guard" and source == "kiut_vector"):
            return None
        return NotApplicable("źródło lokalne albo zablokowane w katalogu — brak zapytania sieciowego do awarii")
    if scenario in {"no_local_data"}:
        return NotApplicable("scenariusz dotyczy wyłącznie źródeł lokalnych (PostGIS)")
    if scenario == "catalog_guard":
        if source in CATALOG_GUARDED:
            return None
        return NotApplicable("źródło nie przechodzi przez guard katalogu (adres stały w kodzie albo w ustawieniach)")
    only = _only_for(source, scenario)
    ct = CONTENT_TYPES[sd.body_kind]
    if scenario == "timeout":
        return timeout_fault()
    if scenario == "connection_reset":
        return reset_fault()
    if scenario == "http_5xx":
        return status_fault(503)
    if scenario == "empty_body" and source == "kiut_preview":
        # Realna pusta odpowiedź HTTP 200 KIUT (szkielet HTML bez obiektów) — D-15: ``unknown``, nie ``not_covered``.
        return raw_fault(contract_bytes("kiut_wms/empty_html_shell.html"), "text/html; charset=utf-8")
    if scenario == "empty_body":
        return empty_fault(ct, only=only if source in {"nmt_wcs"} else None)
    if scenario == "html_instead_of_xml":
        return html_fault()
    if scenario == "malformed_body":
        return raw_fault(truncated(_HEALTHY_SAMPLE[source]()), ct, only=only)
    if scenario == "oversized_payload":
        return _oversized(source, sd)
    if scenario == "disallowed_source":
        return _disallowed(source)
    return _specific(source, scenario, tmp_path)


def _only_for(source: str, scenario: str) -> Callable[[httpx.Request], bool] | None:
    if source == "nmt_wcs":
        return _wcs_op("GetCoverage")
    return None


def _oversized(source: str, sd: SourceDef) -> Fault | NotApplicable:
    limit = sd.size_limit or UNBOUNDED_PROBE_BYTES
    if source == "gdos":
        return raw_fault(oversized_xml(limit), "text/xml", only=_type_is("ParkiNarodowe"))
    if source == "mpzp_document":
        return raw_fault(b"%PDF-1.7 " + b"0" * 1024, "application/pdf", headers=(("content-length", str(limit + 1)),))
    if source == "nmt_wcs":
        return raw_fault(b"II*\x00" + b"\x00" * limit, "image/tiff", only=_wcs_op("GetCoverage"))
    if sd.body_kind == "html":
        return raw_fault(b"<html><body>" + b" " * limit + b"</body></html>", "text/html; charset=utf-8")
    if sd.body_kind in {"text", "uldk"}:
        return raw_fault(b"0\n" + b"9" * limit, "text/plain; charset=utf-8")
    return raw_fault(oversized_xml(limit), "text/xml")


def _disallowed(source: str) -> Fault | NotApplicable:
    if source == "isok" or source == "gdos":
        return redirect_fault()  # dodatkowo test podstawia host spoza allowlisty (patrz ``settings_overrides``)
    return redirect_fault()


def settings_overrides(source: str, scenario: str) -> dict[str, Any]:
    """Ustawienia aplikacji zmieniane dla komórki (host usługi spoza allowlisty HTTPS)."""
    if scenario == "disallowed_source" and source == "isok":
        return {"isok_wfs_base_url": f"https://{EVIL_HOST}/isok"}
    if scenario == "disallowed_source" and source == "gdos":
        return {"gdos_wfs_base_url": f"https://{EVIL_HOST}/gdos"}
    return {}


def _specific(source: str, scenario: str, tmp_path: Path | None) -> Fault | NotApplicable:
    if scenario == "service_exception_200":
        return _service_exception(source)
    if scenario == "wrong_crs":
        return _wrong_crs(source, tmp_path)
    if scenario == "missing_layer":
        return _missing_layer(source)
    if scenario == "corrupted_zip":
        if source == "mpzp_document":
            return raw_fault(corrupted_zip_bytes(), "application/zip")
        return NotApplicable("źródło nie dostarcza archiwów ZIP na ścieżce /analyze (odpowiedź to XML/HTML/tekst/GeoTIFF)")
    raise AssertionError(f"nieobsłużony scenariusz {scenario} dla {source}")


def _service_exception(source: str) -> Fault | NotApplicable:
    if source == "uldk":
        return raw_fault(contract_bytes("uldk/blad_z_komunikatem.txt"), "text/plain; charset=utf-8")
    if source == "kimpzp":
        return raw_fault(contract_bytes("kimpzp/regression/warszawa_146510_8.0502.1_3_oms_error.html"), "text/html; charset=utf-8")
    if source == "ru_mpzp" or source == "ru_pog":
        return raw_fault(contract_bytes("ru_mpzp_acts/ows_exception_unknown_type.xml"), "text/xml")
    if source == "isok":
        return raw_fault(contract_bytes("isok_proximity/upstream-npe-400.xml"), "text/xml")
    if source == "gdos":
        return raw_fault(contract_bytes("gdos_exception_report.xml"), "text/xml", only=_type_is("ParkiNarodowe"))
    if source == "nmt_rest":
        return raw_fault("error\tNiepoprawny poligon\n".encode(), "text/plain; charset=utf-8")
    if source == "nmt_wcs":
        return raw_fault(terrain_bytes("wcs_exception_extent.xml"), "text/xml", only=_wcs_op("GetCoverage"))
    if source == "kiut_preview":
        return wms_exception("InvalidFormat", "info_format text/html nie jest obsługiwany")
    return NotApplicable("dokument (PDF/HTML/ZIP) nie ma protokołu wyjątków usługi")


def _wrong_crs(source: str, tmp_path: Path | None) -> Fault | NotApplicable:
    if source == "uldk":
        wkt = "POLYGON((21.0063 52.2230,21.0078 52.2230,21.0078 52.2239,21.0063 52.2239,21.0063 52.2230))"
        return raw_fault(f"0\n{PARCEL_ID}|SRID=4326;{wkt}|{PARCEL_ID}\n".encode(), "text/plain; charset=utf-8")
    if source == "isok":
        body = healthy_isok().body.decode()
        body = body.replace("http://www.opengis.net/def/crs/EPSG/0/2180", "http://www.opengis.net/def/crs/EPSG/0/4326")
        return raw_fault(body.encode(), "text/xml")
    if source == "gdos":
        body = contract_bytes("gdos_getfeature.xml").decode()
        body = body.replace("urn:ogc:def:crs:EPSG::2180", "urn:ogc:def:crs:EPSG::4326")
        return raw_fault(body.encode(), "text/xml", only=_type_is("ParkiNarodowe"))
    if source in {"ru_mpzp", "ru_pog"}:
        body = _HEALTHY_SAMPLE["ru_mpzp"]().decode().replace("urn:ogc:def:crs:EPSG::2180", "urn:ogc:def:crs:EPSG::4326")
        return raw_fault(body.encode(), _gml(""))
    if source == "kimpzp" or source == "kiut_preview":
        return wms_exception("InvalidSRS", "Nieobsługiwany układ współrzędnych EPSG:2180")
    if source == "nmt_wcs":
        assert tmp_path is not None
        return raw_fault(_retagged_tiff(tmp_path), "image/tiff", only=_wcs_op("GetCoverage"))
    if source == "nmt_rest":
        return NotApplicable("żądanie nie ma parametru CRS (zawsze EPSG:2180); odpowiedź tekstowa nie deklaruje układu")
    return NotApplicable("odpowiedź nie niesie geometrii ani deklaracji układu współrzędnych")


def _retagged_tiff(tmp_path: Path) -> bytes:
    """Realny GeoTIFF z oknem działki, ale z przypisanym błędnie układem EPSG:4326 (``gdal_translate -a_srs``)."""
    import subprocess

    source = tmp_path / "source.tif"
    target = tmp_path / "wrong_crs.tif"
    source.write_bytes(healthy_wcs_coverage().body)
    subprocess.run(
        ["gdal_translate", "-q", "-a_srs", "EPSG:4326", str(source), str(target)], check=True, capture_output=True
    )
    return target.read_bytes()


def _missing_layer(source: str) -> Fault | NotApplicable:
    if source == "uldk":
        return NotApplicable("ULDK jest usługą REST bez warstw ani typeName (parametr ``request`` jest stały)")
    if source == "kimpzp":
        return raw_fault(contract_bytes("kimpzp/bielsko_biala_246101_1.0056.155_3.html"), "text/html; charset=utf-8")
    if source == "ru_mpzp":
        return raw_fault(contract_bytes("ru_mpzp_acts/ows_exception_unknown_type.xml"), "text/xml", status=400)
    if source == "ru_pog":
        return Fault(
            Reply(
                contract_bytes("ru_mpzp_acts/ows_exception_unknown_type.xml"), status=400, content_type="text/xml"
            ),
            only=_type_is("StrefaPlanistyczna"),
        )
    if source == "isok":
        return ows_exception("InvalidParameterValue", "Feature type nz-core:HazardArea unknown")
    if source == "gdos":
        return ows_exception("InvalidParameterValue", "Feature type GDOS:Rezerwaty unknown", only=_type_is("Rezerwaty"))
    if source == "nmt_rest":
        return raw_fault("error\tNieznane żądanie\n".encode(), "text/plain; charset=utf-8")
    if source == "nmt_wcs":
        return raw_fault(
            terrain_bytes("wcs_exception_no_such_coverage.xml"), "text/xml", status=404
        )
    if source == "kiut_preview":
        return wms_exception("LayerNotDefined", "Could not find layer gesut")
    return NotApplicable("dokument jest pojedynczym plikiem — brak warstw/typeName")


# --- obserwacja odpowiedzi ---------------------------------------------------------------------------------------


def _channel(j: dict[str, Any], name: str) -> dict[str, Any] | None:
    status = j.get("mpzp_status") or {}
    return next((c for c in status.get("channels", []) if c.get("channel") == name), None)


def _risk(j: dict[str, Any], section: str) -> dict[str, Any] | None:
    return next((r for r in j.get("risk_sections") or [] if r.get("section") == section), None)


def _zone_document_state(j: dict[str, Any]) -> str:
    zones = j.get("mpzp_zones") or []
    if not zones:
        return "no_zones"
    reasons = sorted(
        {p.get("reason_code") or p.get("status") for z in zones for p in z.get("parameter_statuses") or []}
    )
    return ",".join(str(r) for r in reasons)


def fingerprint(j: dict[str, Any]) -> dict[str, Any]:
    """Odcisk niezależnych sekcji odpowiedzi — służy do wykazania, że awaria jednego źródła nie psuje pozostałych."""
    terrain = j.get("terrain") or {}
    relief = terrain.get("relief") or {}
    quality = {s["section"]: s["status"] for s in (j.get("section_quality") or {}).get("sections", [])}
    return {
        "parcel": (j.get("parcel") or {}).get("parcel_identifier"),
        "kimpzp": (j.get("mpzp_discovery") or {}).get("status"),
        "mpzp_channel_kimpzp": (_channel(j, "kimpzp") or {}).get("status"),
        "mpzp_channel_ru": (_channel(j, "mpzp_ru") or {}).get("status"),
        "mpzp_zones": [z.get("zone_symbol") for z in j.get("mpzp_zones") or []],
        "mpzp_document": _zone_document_state(j),
        "pog": (j.get("pog") or {}).get("status"),
        "flood": (_risk(j, "flood") or {}).get("status"),
        "nature": (_risk(j, "nature") or {}).get("status"),
        "terrain_rest": [terrain.get("status"), terrain.get("min_height_m"), terrain.get("max_height_m")],
        "terrain_relief": relief.get("status"),
        "kiut_preview": (j.get("utilities_preview") or {}).get("coverage_status"),
        "road": (j.get("road_context") or {}).get("status"),
        "buildings": (j.get("neighbour_buildings") or {}).get("status"),
        "land_cover": (j.get("land_cover") or {}).get("status"),
        "egib": (j.get("egib") or {}).get("status"),
        "accessibility": (j.get("accessibility") or {}).get("status"),
        "permits": (j.get("permits") or {}).get("status"),
        "quality": quality,
    }


def section_view(source: str, j: dict[str, Any]) -> dict[str, Any]:
    """Status i kody przyczyn sekcji, której dotyczy awaria (z odpowiedzi API)."""
    quality = {s["section"]: s for s in (j.get("section_quality") or {}).get("sections", [])}
    sd = SOURCES[source]
    qs = quality.get(sd.quality_section or "", {})
    view: dict[str, Any] = {"quality_status": qs.get("status"), "quality_reason": qs.get("reason_code")}
    if source == "kimpzp":
        d = j.get("mpzp_discovery") or {}
        view.update(status=d.get("status"), reason_codes=list(d.get("reason_codes") or []))
    elif source == "ru_mpzp":
        c = _channel(j, "mpzp_ru") or {}
        view.update(status=c.get("status"), reason_codes=list(c.get("reason_codes") or []))
    elif source == "ru_pog":
        p = j.get("pog") or {}
        view.update(status=p.get("status"), reason_codes=[p.get("reason_code")] if p.get("reason_code") else [])
    elif source in {"isok", "gdos"}:
        r = _risk(j, "flood" if source == "isok" else "nature") or {}
        view.update(
            status=r.get("status"),
            reason_codes=[r["reason_code"]] if r.get("reason_code") else [],
            feature_count=r.get("feature_count"),
        )
    elif source in {"nmt_rest", "nmt_wcs"}:
        t = j.get("terrain") or {}
        relief = t.get("relief") or {}
        if source == "nmt_wcs":
            view.update(
                status=relief.get("status"),
                reason_codes=[relief["reason_code"]] if relief.get("reason_code") else [],
                terrain_status=t.get("status"),
            )
        else:
            view.update(
                status=t.get("status"),
                reason_codes=[t["reason_code"]] if t.get("reason_code") else [],
                min_height_m=t.get("min_height_m"),
                max_height_m=t.get("max_height_m"),
            )
    elif source == "kiut_preview":
        u = j.get("utilities_preview") or {}
        view.update(status=u.get("coverage_status"), reason_codes=[u["reason_code"]] if u.get("reason_code") else [])
    elif source == "mpzp_document":
        view.update(status=_zone_document_state(j), reason_codes=[])
    elif source == "kiut_vector":
        view.update(status="unavailable" if not j.get("infrastructure") else "available", reason_codes=[])
    elif source == "pog_local":
        p = j.get("pog") or {}
        view.update(status=p.get("status"), reason_codes=[p["reason_code"]] if p.get("reason_code") else [])
    elif source == "bdot_road":
        r = j.get("road_context") or {}
        view.update(status=r.get("status"), reason_codes=[r["reason_code"]] if r.get("reason_code") else [])
    elif source == "bdot_buildings":
        r = j.get("neighbour_buildings") or {}
        view.update(status=r.get("status"), reason_codes=[r["reason_code"]] if r.get("reason_code") else [])
    elif source == "land_cover":
        r = j.get("land_cover") or {}
        view.update(status=r.get("status"), reason_codes=[r["reason_code"]] if r.get("reason_code") else [])
    elif source in {"accessibility", "permits"}:
        r = j.get(source) or {}
        view.update(status=r.get("status"), reason_codes=[r["reason_code"]] if r.get("reason_code") else [])
    elif source == "bdot_release":
        r = j.get("road_context") or {}
        view.update(status=r.get("status"), reason_codes=[r["reason_code"]] if r.get("reason_code") else [])
        view["siblings"] = {
            key: (j.get(key) or {}).get("status")
            for key in ("road_context", "neighbour_buildings", "land_cover", "accessibility")
        }
    elif source == "mpzp_vector":
        view.update(status=("unknown" if "MPZP_VECTOR_QUERY_FAILED" in warning_codes(j) else "no_local_zones"), reason_codes=[])
    elif source == "egib":
        r = j.get("egib") or {}
        view.update(status=r.get("status"), reason_codes=[r["reason_code"]] if r.get("reason_code") else [])
    return view


def warning_codes(j: dict[str, Any]) -> list[str]:
    return sorted({w["code"] for w in j.get("warnings") or []})


def squash(text: str) -> str:
    """Tekst PDF odporny na łamanie wierszy i dzielenie wyrazów."""
    return re.sub("[\\s­‐ ]+", " ", text).strip()


@dataclass
class CellResult:
    """Wynik jednej komórki macierzy — wiersz pliku wyników."""

    source: str
    scenario: str
    applicable: bool
    na_reason: str = ""
    expected: str = ""
    http_status: int | None = None
    error_code: str | None = None
    analysis_status: str | None = None
    section_status: str | None = None
    reason_codes: list[str] = field(default_factory=list)
    new_warning_codes: list[str] = field(default_factory=list)
    quality_status: str | None = None
    snapshot_matches_response: bool | None = None
    cache_second_request: str | None = None
    recovery_after_refresh: str | None = None
    other_sources_intact: bool | None = None
    report_checked: bool | None = None
    unrouted_requests: int = 0
    foreign_host_requests: int = 0
    passed: bool | None = None
    failures: list[str] = field(default_factory=list)
    notes: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "scenario": self.scenario,
            "applicable": self.applicable,
            "na_reason": self.na_reason,
            "expected": self.expected,
            "http_status": self.http_status,
            "error_code": self.error_code,
            "analysis_status": self.analysis_status,
            "section_status": self.section_status,
            "reason_codes": self.reason_codes,
            "new_warning_codes": self.new_warning_codes,
            "quality_status": self.quality_status,
            "snapshot_matches_response": self.snapshot_matches_response,
            "cache_second_request": self.cache_second_request,
            "recovery_after_refresh": self.recovery_after_refresh,
            "other_sources_intact": self.other_sources_intact,
            "report_checked": self.report_checked,
            "unrouted_requests": self.unrouted_requests,
            "foreign_host_requests": self.foreign_host_requests,
            "passed": self.passed,
            "failures": self.failures,
            "notes": self.notes,
        }


RESULT_COLUMNS: Final[tuple[str, ...]] = (
    "source", "scenario", "applicable", "na_reason", "expected", "http_status", "error_code", "analysis_status",
    "section_status", "reason_codes", "new_warning_codes", "quality_status", "snapshot_matches_response",
    "cache_second_request", "recovery_after_refresh", "other_sources_intact", "report_checked",
    "unrouted_requests", "foreign_host_requests", "passed", "failures", "notes",
)


def summarize(results: list[CellResult]) -> dict[str, Any]:
    cells = [r for r in results if r.scenario != "control_valid_empty"]
    controls = [r for r in results if r.scenario == "control_valid_empty"]
    applicable = [r for r in cells if r.applicable]
    passed = [r for r in applicable if r.passed]
    return {
        "sources": len({r.source for r in cells}),
        "scenarios": len({r.scenario for r in cells}),
        "cells": len(cells),
        "not_applicable": len(cells) - len(applicable),
        "applicable": len(applicable),
        "passed": len(passed),
        "failed": len(applicable) - len(passed),
        "correct_degradation_pct": round(100 * len(passed) / len(applicable), 1) if applicable else None,
        "controls": len(controls),
        "controls_passed": sum(1 for r in controls if r.passed),
    }


def write_results(out: Path, results: list[CellResult]) -> None:
    """Zapisuje ``results.json`` i ``results.csv`` (wiersz na komórkę) oraz ``summary.json``."""
    import csv

    out.mkdir(parents=True, exist_ok=True)
    ordered = sorted(results, key=lambda r: (r.scenario == "control_valid_empty", r.source, r.scenario))
    rows = [r.as_dict() for r in ordered]
    summary = summarize(results)
    (out / "results.json").write_text(
        json.dumps({"summary": summary, "cells": rows}, ensure_ascii=False, indent=1) + "\n", "utf-8"
    )
    (out / "README.md").write_text(render_readme(results), "utf-8")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", "utf-8")
    with (out / "results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(RESULT_COLUMNS)
        for row in rows:
            writer.writerow(
                [";".join(v) if isinstance(v, list) else ("" if v is None else v) for v in (row[c] for c in RESULT_COLUMNS)]
            )


def render_readme(results: list[CellResult]) -> str:
    """Generowany ``README.md`` wyników: liczby pochodzą z przebiegu testów, nie są wpisywane ręcznie."""
    s = summarize(results)
    cells = [r for r in results if r.scenario != "control_valid_empty"]
    na: dict[str, list[str]] = {}
    for r in cells:
        if not r.applicable:
            na.setdefault(r.na_reason, []).append(f"{r.source}/{r.scenario}")
    failed = [r for r in cells if r.applicable and not r.passed]
    lines = [
        "# Wstrzykiwanie awarii w pełnej ścieżce `/analyze` (BK-604, #352, #387, #383)",
        "",
        "Plik jest **generowany** przez test; nie edytuj go ręcznie.",
        "",
        "Regeneracja (z katalogu repozytorium, w obrazie testowym backendu):",
        "",
        "```sh",
        "docker compose --profile test run --rm -e FAILURE_INJECTION_OUT=/out/results -v \"$PWD/docs/evaluation/results/failure-injection:/out/results\" \\",
        "  backend-test pytest tests/test_failure_injection_analyze.py -q",
        "```",
        "",
        "Bez zmiennej `FAILURE_INJECTION_OUT` testy niczego nie zapisują (poza `tmp_path`).",
        "",
        "## Wynik",
        "",
        f"* macierz: {s['sources']} źródeł x {s['scenarios']} scenariuszy = {s['cells']} komórek, w tym {s['not_applicable']} N/A i {s['applicable']} zastosowanych,",
        f"* poprawne degradacje: **{s['passed']} / {s['applicable']} ({s['correct_degradation_pct']}%)**, niepoprawne: {s['failed']},",
        f"* kontrole „poprawna pusta odpowiedź daje brak wyniku, nie awarię”: {s['controls_passed']} / {s['controls']}.",
        "",
        "Pliki: `results.json` (wiersz na komórkę: źródło, scenariusz, oczekiwanie, status sekcji, status analizy, HTTP, kody ostrzeżeń, pass/fail),",
        "`results.csv` (te same kolumny), `summary.json`.",
        "",
        "Kryteria komórki: HTTP 200 (dla ULDK — kontrolowany błąd `ErrorResponse` z `request_id`, bez zapisu analizy), sekcja nie jest `no_match`/`available`,",
        "analiza nie jest `complete`, kod przyczyny/ostrzeżenie obecne, niezależne źródła nietknięte, snapshot z bazy równy odpowiedzi, drugie żądanie z cache",
        "(awaria nie jest ważnym pustym wynikiem), po powrocie usługi i `force_refresh` wynik wraca do zdrowego, a raport z `/report/{id}` nie twierdzi „brak ograniczeń” (prawdziwy PDF dla jednej komórki na źródło, w pozostałych HTML, który zasila PDF).",
        "",
        "## Awarie bazy dla źródeł lokalnych (#387, D-17)",
        "",
        "Źródła lokalne (PostGIS: POG, BDOT10k — droga, zabudowa, pokrycie terenu, rejestr wydań, dostępność, pozwolenia GUNB, wektory MPZP)",
        "mają zamiast komórek N/A prawdziwe scenariusze bazy. Błąd powstaje w serwerze PostgreSQL (zdarzenie `before_cursor_execute`",
        "przepisuje instrukcje dotyczące tabel źródła): `db_connection_lost` = `pg_terminate_backend` w trakcie zapytania,",
        "`db_table_missing` = SQLSTATE 42P01, `db_query_timeout` = `statement_timeout` (SQLSTATE 57014; także jako wariant `stale_cache`),",
        "`empty_partition` = aktywne wydanie bez wierszy w tabeli obiektów, `no_local_data` = brak aktywnego wydania.",
        "Zdrowy punkt odniesienia lokalnych źródeł jest zasiany realnymi danymi: wydanie BDOT10k powiatu 1465 (zamrożona paczka) i krajowy stan POG",
        "z realnym aktem (zamrożone odpowiedzi RU Sopotu, przesunięty na działkę kontrolną). Oczekiwanie: `unavailable`/`unknown` z kodem przyczyny,",
        "nigdy `no_match`/`no_coverage`/`available`; pozostałe źródła nietknięte; po powrocie bazy `force_refresh` wraca do stanu zdrowego.",
        "Wyjątki: `pog_local/empty_partition` dostaje status `unknown` z tabeli decyzyjnej POG bez osobnego kodu przyczyny; komórki sieciowe",
        "scenariuszy protokołowych (XML/HTML/ZIP/CRS/rozmiar/przekierowania) pozostają N/A dla źródeł lokalnych — nie mają odpowiednika w bazie.",
        "Dodatkowo test `test_database_failure_of_the_analysis_store_is_a_controlled_503_not_a_raw_500` sprawdza awarię magazynu analiz (503 `DATABASE_UNAVAILABLE`).",
        "",
        "## Pusta odpowiedź KIUT i `force_refresh` a ujemny cache (#383, D-15, D-16)",
        "",
        "`kiut_preview/empty_body` używa REALNEJ odpowiedzi KIUT z 2026-12-16 (`fixtures/source_contracts/kiut_wms/empty_html_shell.html`, HTTP 200,",
        "SHA-256 w `manifest.json`): pusty szkielet HTML bez obiektów. Oczekiwanie: status `unknown` z kodem `KIUT_EMPTY_RESPONSE` (nigdy `not_covered`),",
        "a tabela KIUT w PDF mówi „brak danych z usługi” i nie zawiera sformułowań o braku sieci/ograniczeń. Wcześniej ta komórka była wyjątkiem projektowym",
        "(`not_covered`). Odzyskiwanie po awarii NIE czyści już pamięci podręcznej procesu: zapamiętana awaria (KIUT `unknown` 5 min, błąd RU POG `negative_ttl`)",
        "jest omijana wyłącznie przez `force_refresh=true`, a zwykłe żądanie w oknie TTL pozostaje chronione (testy `test_kiut_coverage`, `test_ru_pog_cache`).",
        "Jedyny wyjątek to `ru_pog/wrong_crs`: odpowiedź RU w złym układzie jest przyjmowana jako poprawna i zapamiętywana jako wpis DODATNI",
        "(`force_refresh` omija tylko wpisy ujemne), więc test czyści cache RU ręcznie. To osobna luka walidacji CRS odpowiedzi RU POG — do decyzji właściciela.",
        "",
        "## Komórki N/A",
        "",
    ]
    for reason, items in sorted(na.items()):
        lines.append(f"* {reason} — {len(items)}: {', '.join(items[:6])}{', …' if len(items) > 6 else ''}")
    lines += ["", "## Komórki niepoprawne", ""]
    lines += [f"* `{r.source}/{r.scenario}`: {'; '.join(r.failures)}" for r in failed] or ["Brak."]
    return "\n".join(lines) + "\n"
