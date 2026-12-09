"""Testy bezpieczeństwa źródeł i parserów (BK-702, AU-605): wejścia złośliwe na prawdziwych ścieżkach kodu.

Każdy wektor przechodzi przez istniejący kod produkcyjny (klient OGC/RU, pobieranie dokumentów BIP i POG, KIMPZP,
ULDK, słownik adresowy, parsery GML/XML/ZIP/HTML/PDF) i musi się skończyć kontrolowanym błędem domenowym:
nigdy surowym wyjątkiem biblioteki, nigdy wynikiem oznaczającym „brak ograniczenia” (pusty ``complete``,
``no_match``, ``available``), nigdy niedozwolonym żądaniem wychodzącym (respx zgłasza każde nieobjęte atrapą) i
nigdy zapisem poza katalogiem roboczym testu. Obok ataków są testy, że poprawne XML/GML/ZIP nadal przechodzą.

Wektory bez odpowiednika w kodzie (jawnie, żeby nie udawać pokrycia):

* SSRF/allowlista dla ULDK i KIMPZP: adresy są stałymi/ustawieniami, nie pochodzą z danych źródła; sprawdzamy
  tylko, że przekierowanie nie jest śledzone. Adres dokumentu z KIMPZP trafia dalej do ``mpzp_fetch`` (tam testowany).
* Allowlista hostów dla pobierania dokumentów BIP: z założenia brak (gminy mają dowolne domeny) — zamiast niej
  obowiązuje blokada adresów niepublicznych po rozwiązaniu DNS, na każdym skoku.
* Content-Type dla słownika adresowego i paczek BDOT10k/GUNB: typ nie jest sprawdzany, o zawartości decyduje
  struktura ZIP/XML/CSV (testowana poniżej).
* PDF ze skryptem: ścieżka PDF to wyłącznie ekstrakcja tekstu (pdfplumber/pdfminer, bez wykonywania akcji
  ``/OpenAction``/``/JS``); test dowodzi braku wykonania i kontrolowanego wyniku, a nie sandboxu skryptów.
"""

from __future__ import annotations

import asyncio
import builtins
import io
import socket
import time
import zipfile
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from shapely.geometry import Polygon

import app.services.mpzp_fetch as mpzp_fetch
from app.core.ru_contracts import RuContractError, parse_xml_root
from app.modules.imports.infrastructure.bdot10k.download import Bdot10kDownloadError, download_package
from app.modules.imports.infrastructure.gunb_files import HttpPermitFileSource
from app.modules.imports.infrastructure.ogc_client import (
    OgcClient,
    OgcClientConfig,
    OgcContractError,
    OgcLimitError,
    OgcTransportError,
)
from app.modules.imports.application.gunb_import import PermitImportError
from app.modules.imports.domain.gunb_permits import PartitionSpec
from app.modules.location.infrastructure.dictionary_import import (
    AddressDictionaryClient,
    AddressIndexImportError,
    iter_address_records_from_zip,
    parse_update_manifest,
)
from app.modules.planning.infrastructure.kimpzp_feature_info import parse_kimpzp_feature_info
from app.schemas.analyze import SourceMetadata
from app.services import kiut, kiut_coverage, pog_fetch, uldk
from app.services.gml import GmlResponseError, parse_feature_collection
from app.services.mpzp import KIMPZP_MAX_RESPONSE_BYTES, discover_mpzp
from app.services.mpzp_fetch import (
    DocumentBlob,
    MPZP_MAX_DOCUMENT_SIZE_BYTES,
    MpzpDocumentError,
    MpzpDocumentFetchError,
    MpzpDocumentNotFoundError,
    MpzpDocumentSecurityError,
    fetch_mpzp_document,
)
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_parser_extract import extract_document_text
from app.services.mpzp_parser_numeric import extract_numeric_matches
from app.shared.safe_archive import (
    ArchiveLimits,
    BadArchiveError,
    UnsafeArchiveError,
    extract_zip,
    read_zip_members,
)

ALLOWED_HOST = "ogc.example.gov.pl"
WFS_URL = f"https://{ALLOWED_HOST}/wfs"
PUBLIC_IP = "93.184.216.34"
PDF_BYTES = b"%PDF-1.4\n%mock pdf content for tests\n%%EOF"

XXE = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>'
LAUGHS = (
    '<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a0 "aaaaaaaaaa">'
    + "".join(f'<!ENTITY a{i} "{f"&a{i - 1};" * 10}">' for i in range(1, 9))
    + "]><l>&a8;</l>"
).encode()
NESTED = b"<a>" * 5000 + b"</a>" * 5000


def _utf16(document: bytes) -> bytes:
    return (
        document.decode().replace('<?xml version="1.0"?>', '<?xml version="1.0" encoding="UTF-16"?>').encode("utf-16")
    )


# --- wspólne narzędzia -------------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """DNS bez sieci: adresy IP w dowolnej notacji rozwiązują się do siebie, nazwy do adresu publicznego."""

    def getaddrinfo(host: str, port: Any, *_args: Any, **_kwargs: Any) -> list[tuple[Any, ...]]:
        if host.rstrip(".") == "localhost":
            return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 0))]
        if ":" in host:
            return [(socket.AF_INET6, socket.SOCK_STREAM, 0, "", (host.strip("[]"), 0, 0, 0))]
        try:
            return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (socket.inet_ntoa(socket.inet_aton(host)), 0))]
        except OSError:
            return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (PUBLIC_IP, 0))]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture()
def no_writes_outside(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[], list[str]]:
    """Rejestruje próby otwarcia pliku do zapisu poza ``tmp_path``; test sprawdza, że lista jest pusta."""

    real_open = builtins.open
    violations: list[str] = []

    def guarded(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if isinstance(file, (str, Path)) and any(flag in mode for flag in "wax+"):
            if not str(Path(file).resolve()).startswith(str(tmp_path.resolve())) and not str(file).startswith("/dev/"):
                violations.append(str(file))
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded)
    return lambda: violations


def _client(**overrides: Any) -> OgcClient:
    defaults: dict[str, Any] = {
        "allowed_hosts": frozenset({ALLOWED_HOST}),
        "retries": 0,
        "backoff_seconds": 0,
        "max_response_bytes": 2_000_000,
        "max_total_bytes": 5_000_000,
    }
    defaults.update(overrides)
    return OgcClient(
        source_id="pog_app",
        config=OgcClientConfig(**defaults),
        resolver=lambda _host: (PUBLIC_IP,),
        sleep=lambda _seconds: None,
    )


def _wfs_page(ids: list[int], *, matched: str = "unknown") -> bytes:
    members = "".join(f'<wfs:member><app:Feature gml:id="feature-{value}" /></wfs:member>' for value in ids)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:app="urn:test" '
        f'numberMatched="{matched}" numberReturned="{len(ids)}">{members}</wfs:FeatureCollection>'
    ).encode()


def _xml_response(content: bytes, content_type: str = "application/xml") -> httpx.Response:
    return httpx.Response(200, content=content, headers={"content-type": content_type})


def _fetch(client: OgcClient) -> Any:
    return client.fetch_wfs(WFS_URL, type_name="app:Feature", srs_name="EPSG:2180")


def _zip(members: dict[str, bytes], *, compress: bool = True) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _tree(root: Path) -> set[str]:
    return {str(path.relative_to(root)) for path in root.rglob("*")}


# =========================================================================================================
# 1. SSRF i allowlista — klient OGC/RU
# =========================================================================================================


@pytest.mark.parametrize(
    "url",
    [
        f"http://{ALLOWED_HOST}/wfs",  # schemat bez TLS
        "https://127.0.0.1/wfs",
        "https://10.0.0.5/wfs",
        "https://192.168.1.1/wfs",
        "https://169.254.169.254/latest/meta-data/",
        "https://100.100.100.200/latest/meta-data/",
        "https://[::1]/wfs",
        "https://[::ffff:127.0.0.1]/wfs",
        "https://evil.example.test/wfs",
        f"https://{ALLOWED_HOST}.evil.example.test/wfs",
        f"https://{ALLOWED_HOST}@evil.example.test/wfs",
        f"https://user:pass@{ALLOWED_HOST}/wfs",
        "ftp://ogc.example.gov.pl/wfs",
        "file:///etc/passwd",
    ],
)
@respx.mock
def test_ogc_client_rejects_ssrf_targets_before_any_request(url: str) -> None:
    with _client() as client, pytest.raises(OgcTransportError):
        client.fetch_wfs(url, type_name="app:Feature", srs_name="EPSG:2180")
    with _client() as client, pytest.raises(OgcTransportError):
        client.fetch_resource(url)

    assert len(respx.calls) == 0  # licznik niedozwolonych (i jakichkolwiek) żądań


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.9",
        "192.168.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "::1",
        "fd00::1",
        "fe80::1",
        "::ffff:10.0.0.1",
        "224.0.0.1",
    ],
)
@respx.mock
def test_ogc_client_blocks_allowed_host_resolving_to_non_public_address(address: str) -> None:
    client = OgcClient(
        source_id="pog_app",
        config=OgcClientConfig(allowed_hosts=frozenset({ALLOWED_HOST}), retries=0),
        resolver=lambda _host: (address,),
    )
    with client, pytest.raises(OgcTransportError, match="IP"):
        _fetch(client)

    assert len(respx.calls) == 0


@respx.mock
def test_ogc_client_redirect_outside_allowlist_is_not_followed() -> None:
    initial = respx.get(WFS_URL).mock(
        return_value=httpx.Response(302, headers={"location": "https://evil.example.test/x"})
    )
    foreign = respx.get("https://evil.example.test/x").mock(return_value=_xml_response(_wfs_page([])))
    private = respx.get("https://10.0.0.5/x").mock(return_value=_xml_response(_wfs_page([])))

    with _client() as client, pytest.raises(OgcTransportError, match="allowli"):
        _fetch(client)
    respx.get(WFS_URL).mock(return_value=httpx.Response(302, headers={"location": "https://10.0.0.5/x"}))
    with _client() as client, pytest.raises(OgcTransportError):
        _fetch(client)

    assert foreign.call_count == 0 and private.call_count == 0
    assert initial.call_count == 1 or respx.calls.call_count == 2


@respx.mock
def test_ogc_client_redirect_loop_and_redirect_to_allowed_host_resolving_privately_are_bounded() -> None:
    respx.get(WFS_URL).mock(return_value=httpx.Response(302, headers={"location": WFS_URL}))
    with _client(max_redirects=2) as client, pytest.raises(OgcTransportError, match="przekierowa"):
        _fetch(client)

    assert respx.calls.call_count == 3  # pierwsze żądanie + 2 przekierowania, potem odmowa


# =========================================================================================================
# 2. SSRF — pobieranie dokumentów BIP/POG (blokada adresów niepublicznych na każdym skoku)
# =========================================================================================================


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/plan.pdf",
        "http://localhost./plan.pdf",
        "http://0.0.0.0/plan.pdf",
        "http://10.0.0.1/plan.pdf",
        "http://172.16.5.5/plan.pdf",
        "http://192.168.1.10/plan.pdf",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.100.100.200/latest/meta-data/",
        "http://2130706433/plan.pdf",  # 127.0.0.1 jako liczba dziesiętna
        "http://0x7f000001/plan.pdf",  # i szesnastkowo
        "http://017700000001/plan.pdf",  # i ósemkowo
        "http://127.1/plan.pdf",
        "http://[::1]/plan.pdf",
        "http://[::ffff:127.0.0.1]/plan.pdf",
        "http://[fd00::1]/plan.pdf",
        "ftp://example.test/plan.pdf",
        "file:///etc/passwd",
        "gopher://example.test/",
        "javascript:alert(1)",
        "data:application/pdf;base64,AAAA",
        "https:///plan.pdf",
    ],
)
@respx.mock
async def test_document_fetch_blocks_non_public_and_non_http_targets(url: str) -> None:
    with pytest.raises(MpzpDocumentSecurityError):
        await fetch_mpzp_document(url)

    assert len(respx.calls) == 0


@respx.mock
async def test_document_fetch_redirect_chain_to_metadata_address_is_blocked_after_first_hop() -> None:
    first = respx.get("https://bip.example.test/a").mock(
        return_value=httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
    )
    metadata = respx.get("http://169.254.169.254/latest/meta-data/").mock(
        return_value=httpx.Response(200, content=b"x")
    )

    with pytest.raises(MpzpDocumentSecurityError):
        await fetch_mpzp_document("https://bip.example.test/a")

    assert first.call_count == 1 and metadata.call_count == 0


@respx.mock
async def test_document_fetch_unbounded_redirect_loop_is_blocked() -> None:
    respx.get("https://bip.example.test/loop").mock(
        return_value=httpx.Response(302, headers={"location": "https://bip.example.test/loop"})
    )

    with pytest.raises(MpzpDocumentSecurityError):
        await fetch_mpzp_document("https://bip.example.test/loop")

    assert respx.calls.call_count == mpzp_fetch.MPZP_MAX_REDIRECTS + 1


@pytest.mark.parametrize(
    "href",
    ["javascript:alert(1).pdf", "file:///etc/passwd.pdf", "data:application/pdf,x.pdf", "http://127.0.0.1/secret.pdf"],
)
@respx.mock
async def test_html_page_linking_to_dangerous_pdf_url_never_triggers_a_request(href: str) -> None:
    page = (
        f'<html><body><script>fetch("http://127.0.0.1/")</script><a href="{href}">Pobierz uchwałę pdf</a></body></html>'
    )
    respx.get("https://bip.example.test/page").mock(
        return_value=httpx.Response(200, content=page.encode(), headers={"content-type": "text/html"})
    )

    with pytest.raises(MpzpDocumentSecurityError):
        await fetch_mpzp_document("https://bip.example.test/page")

    assert respx.calls.call_count == 1  # tylko strona; cel linku zablokowany przed żądaniem


@respx.mock
async def test_html_with_javascript_is_returned_as_inert_page_for_manual_review() -> None:
    page = "<html><head><script>document.location='http://127.0.0.1/'</script></head><body onload='x()'><p>Treść</p></body></html>".encode()
    respx.get("https://bip.example.test/page").mock(
        return_value=httpx.Response(200, content=page, headers={"content-type": "text/html"})
    )

    blob = await fetch_mpzp_document("https://bip.example.test/page")

    assert blob.media_type == "text/html" and blob.source_metadata.manual_review_required is True
    assert respx.calls.call_count == 1
    extraction = await extract_document_text(blob)
    assert "document.location" not in "\n".join(extraction.pages) and "Treść" in "\n".join(extraction.pages)


@respx.mock
async def test_pog_vector_fetch_reports_security_block_for_ssrf_link_without_request() -> None:
    result = await pog_fetch.fetch_pog_vector_data(["http://127.0.0.1/pog.gml", "http://169.254.169.254/x.zip"])

    assert len(respx.calls) == 0
    assert result.status == "wms_fallback_required" and result.wms_fallback_required is True
    assert {warning.code for warning in result.warnings} >= {"POG_VECTOR_SECURITY_BLOCK", "POG_WMS_FALLBACK_REQUIRED"}
    assert result.planning_zones == [] and result.ouz_areas == []


# --- słownik adresowy, BDOT10k, GUNB: allowlisty hostów ---------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example.test/a.zip",
        "https://mapy.geoportal.gov.pl.evil.example.test/a.zip",
        "https://mapy.geoportal.gov.pl@evil.example.test/a.zip",
        "https://user:p@mapy.geoportal.gov.pl/a.zip",
        "https://mapy.geoportal.gov.pl:8443/a.zip",
        "https://mapy.geoportal.gov.pl:notaport/a.zip",
        "ftp://mapy.geoportal.gov.pl/a.zip",
        "file:///etc/passwd",
        "https://127.0.0.1/a.zip",
    ],
)
@respx.mock
def test_address_dictionary_download_allows_only_the_official_host(url: str) -> None:
    with pytest.raises(AddressIndexImportError):
        AddressDictionaryClient("https://mapy.geoportal.gov.pl/soap").download(url)

    assert len(respx.calls) == 0


@respx.mock
def test_address_dictionary_redirect_outside_allowlist_is_not_followed() -> None:
    respx.get("https://mapy.geoportal.gov.pl/a.zip").mock(
        return_value=httpx.Response(302, headers={"location": "https://evil.example.test/a.zip"})
    )
    evil = respx.get("https://evil.example.test/a.zip").mock(return_value=httpx.Response(200, content=b"x"))

    with pytest.raises(AddressIndexImportError, match="niedozwolony"):
        AddressDictionaryClient("https://mapy.geoportal.gov.pl/soap").download("https://mapy.geoportal.gov.pl/a.zip")

    assert evil.call_count == 0


@respx.mock
def test_address_dictionary_oversized_package_is_rejected_by_header_and_by_stream() -> None:
    client = AddressDictionaryClient("https://mapy.geoportal.gov.pl/soap", max_package_bytes=1000)
    respx.get("https://mapy.geoportal.gov.pl/h.zip").mock(
        return_value=httpx.Response(200, content=b"x", headers={"content-length": "999999"})
    )
    respx.get("https://mapy.geoportal.gov.pl/s.zip").mock(return_value=httpx.Response(200, content=b"x" * 5000))

    for name in ("h", "s"):
        with pytest.raises(AddressIndexImportError, match="limit"):
            client.download(f"https://mapy.geoportal.gov.pl/{name}.zip")


@respx.mock
def test_bdot10k_download_enforces_host_scheme_redirect_and_size(tmp_path: Path) -> None:
    hosts = frozenset({"opendata.geoportal.gov.pl"})
    for url in (
        "http://opendata.geoportal.gov.pl/a.zip",
        "https://evil.example.test/a.zip",
        "https://opendata.geoportal.gov.pl/a.txt",
    ):
        with pytest.raises(Bdot10kDownloadError):
            download_package(url, tmp_path, allowed_hosts=hosts, max_bytes=100, timeout_seconds=5)
    respx.get("https://opendata.geoportal.gov.pl/r.zip").mock(
        return_value=httpx.Response(302, headers={"location": "https://evil.example.test/r.zip"})
    )
    evil = respx.get("https://evil.example.test/r.zip").mock(return_value=httpx.Response(200, content=b"x"))
    respx.get("https://opendata.geoportal.gov.pl/big.zip").mock(return_value=httpx.Response(200, content=b"x" * 500))

    with pytest.raises(Bdot10kDownloadError, match="HTTP 302"):
        download_package(
            "https://opendata.geoportal.gov.pl/r.zip", tmp_path, allowed_hosts=hosts, max_bytes=100, timeout_seconds=5
        )
    with pytest.raises(Bdot10kDownloadError, match="limit"):
        download_package(
            "https://opendata.geoportal.gov.pl/big.zip", tmp_path, allowed_hosts=hosts, max_bytes=100, timeout_seconds=5
        )

    assert evil.call_count == 0
    assert (
        not (tmp_path / "big.zip").exists() and not (tmp_path / "r.zip").exists()
    )  # przerwane pobranie nie zostawia pliku


@respx.mock
def test_gunb_file_source_rejects_foreign_host_and_stops_oversized_download(tmp_path: Path) -> None:
    source = HttpPermitFileSource("https://dane.gunb.gov.pl/", max_bytes=100)
    spec = PartitionSpec("k", "big.zip", "decisions", None)
    respx.get("https://dane.gunb.gov.pl/pliki_pobranie/big.zip").mock(
        return_value=httpx.Response(200, content=b"x" * 500)
    )
    redirected = PartitionSpec("r", "r.zip", "decisions", None)
    respx.get("https://dane.gunb.gov.pl/pliki_pobranie/r.zip").mock(
        return_value=httpx.Response(302, headers={"location": "https://evil.example.test/r.zip"})
    )
    evil = respx.get("https://evil.example.test/r.zip").mock(return_value=httpx.Response(200, content=b"x"))

    with pytest.raises(PermitImportError) as too_large:
        source.download(spec, tmp_path)
    with pytest.raises(PermitImportError):
        source.download(redirected, tmp_path)

    assert too_large.value.code == "download_too_large" and evil.call_count == 0
    assert not list(tmp_path.glob("*.zip"))


# =========================================================================================================
# 3. XML: XXE, DTD, billion laughs, zagnieżdżenie, kodowanie
# =========================================================================================================


@pytest.mark.parametrize(
    "document",
    [XXE, LAUGHS, _utf16(LAUGHS), _utf16(XXE), NESTED, b"\xef\xbb\xbf" + XXE],
    ids=["xxe", "laughs", "utf16-laughs", "utf16-xxe", "nested", "bom-xxe"],
)
def test_hardened_xml_parser_ends_every_hostile_document_in_domain_error(document: bytes) -> None:
    with pytest.raises(RuContractError):
        parse_xml_root(document)


def test_hardened_xml_parser_rejects_utf16_dtd_that_would_expand_an_internal_entity() -> None:
    with pytest.raises(RuContractError, match="UTF-16"):
        parse_xml_root('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "boom">]><x>&e;</x>'.encode("utf-16"))


def test_hardened_xml_parser_node_limit_and_valid_document() -> None:
    with pytest.raises(RuContractError, match="węzłów"):
        parse_xml_root(b"<r>" + b"<c/>" * 50 + b"</r>", max_nodes=10)
    root = parse_xml_root('<?xml version="1.0" encoding="UTF-8"?><r a="1"><c>zażółć</c></r>'.encode())
    assert root.tag == "r" and root[0].text == "zażółć"
    assert parse_xml_root(b"\xef\xbb\xbf<r/>").tag == "r"  # BOM UTF-8 jest dozwolony


@pytest.mark.parametrize(
    "document",
    [XXE, LAUGHS, _utf16(XXE), b"<!DOCTYPE x [<!ENTITY e 'boom'>]><x>&e;</x>"],
    ids=["xxe", "laughs", "utf16-xxe", "entity"],
)
@respx.mock
def test_ogc_client_rejects_dtd_entities_in_responses(document: bytes) -> None:
    respx.get(WFS_URL).mock(return_value=_xml_response(document))

    with _client() as client, pytest.raises(OgcContractError):
        _fetch(client)


@respx.mock
def test_ogc_client_rejects_deeply_nested_and_oversized_node_documents() -> None:
    respx.get(WFS_URL).mock(return_value=_xml_response(NESTED))
    with _client() as client, pytest.raises(OgcContractError, match="głęboko"):
        _fetch(client)

    wide = b"<r>" + b"<c/>" * 5000 + b"</r>"
    respx.get(WFS_URL).mock(return_value=_xml_response(wide))
    with _client(max_xml_nodes=1000) as client, pytest.raises(OgcContractError, match="węzłów"):
        _fetch(client)


@pytest.mark.parametrize("document", [XXE, LAUGHS, _utf16(LAUGHS)], ids=["xxe", "laughs", "utf16-laughs"])
def test_gml_parser_turns_entity_documents_into_gml_response_error(document: bytes) -> None:
    text = document.decode("utf-16") if document[:2] in (b"\xff\xfe", b"\xfe\xff") else document.decode()
    with pytest.raises(GmlResponseError):
        parse_feature_collection(text)


def test_gml_parser_deeply_nested_feature_is_gml_response_error_not_recursion_error() -> None:
    depth = 20000
    document = (
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"><wfs:member><x:F xmlns:x="u">'
        + "<a>" * depth
        + "</a>" * depth
        + "</x:F></wfs:member></wfs:FeatureCollection>"
    )
    with pytest.raises(GmlResponseError, match="zagnieżdżenia"):
        parse_feature_collection(document)


def test_gml_parser_html_with_script_is_not_an_empty_collection() -> None:
    with pytest.raises(GmlResponseError, match="nie jest kolekcją WFS"):
        parse_feature_collection("<html><body><script>alert(1)</script></body></html>")


def test_gml_parser_still_accepts_valid_real_gml() -> None:
    text = (Path(__file__).parent / "fixtures" / "source_contracts" / "gdos_getfeature.xml").read_text(encoding="utf-8")
    features = parse_feature_collection(text)
    assert len(features) == 1 and features[0].geometry.area > 0


@pytest.mark.parametrize("document", [XXE, LAUGHS, _utf16(XXE), NESTED], ids=["xxe", "laughs", "utf16-xxe", "nested"])
def test_pog_and_kiut_and_coverage_parsers_end_in_controlled_results(document: bytes) -> None:
    with pytest.raises((pog_fetch.PogVectorParseError, pog_fetch.PogVectorError)):
        pog_fetch._parse_vector_document(document, "x.gml")  # noqa: SLF001
    text = document.decode("utf-16") if document[:2] in (b"\xff\xfe", b"\xfe\xff") else document.decode()
    with pytest.raises(kiut._MalformedKiutResponse):  # noqa: SLF001
        kiut._parse_gml_networks(text, "https://x.test/", None)  # noqa: SLF001
    parsed = kiut_coverage._parse_xml(text)  # noqa: SLF001
    assert parsed is None or parsed.status != "not_covered"  # nieczytelna odpowiedź nigdy nie jest „bez uzbrojenia”


def test_xxe_never_leaks_local_file_content_into_any_parser_output() -> None:
    marker = "root:"
    for parser in (
        lambda: parse_feature_collection(XXE.decode()),
        lambda: parse_update_manifest(XXE),
        lambda: list(iter_address_records_from_zip(_zip({"a.xml": XXE}), max_uncompressed_bytes=10**6)),
        lambda: pog_fetch._parse_vector_document(XXE, "x.gml"),  # noqa: SLF001
    ):
        try:
            outcome = parser()
        except Exception as exc:  # noqa: BLE001 - interesuje tylko brak wycieku w komunikacie
            assert marker not in str(exc)
        else:
            assert marker not in repr(outcome)


# =========================================================================================================
# 4. Słownik adresowy: manifest SOAP i paczka ZIP/XML
# =========================================================================================================

ADDRESS_XML = (
    b'<?xml version="1.0" encoding="UTF-8"?><sln:adresy xmlns:sln="urn:sln"><sln:adres>'
    b"<sln:pktPrgIIPId>1</sln:pktPrgIIPId><sln:miejscNazwa>Sopot</sln:miejscNazwa><sln:pktNumer>1</sln:pktNumer>"
    b"<sln:pktX>500000.0</sln:pktX><sln:pktY>400000.0</sln:pktY></sln:adres></sln:adresy>"
)


def test_address_dictionary_hostile_manifest_and_xml_end_in_domain_error() -> None:
    for payload in (XXE, LAUGHS, b"<broken"):
        with pytest.raises(AddressIndexImportError):
            parse_update_manifest(payload)
        with pytest.raises(AddressIndexImportError):
            list(iter_address_records_from_zip(_zip({"a.xml": payload}), max_uncompressed_bytes=10**6))


def test_address_dictionary_valid_manifest_and_zip_still_pass() -> None:
    manifest = parse_update_manifest(
        b'<e xmlns:s="http://gugik.gov.pl/schemas/slowniki-offline-service/1.0"><s:updateList verId="v1">'
        b'<s:update url="https://mapy.geoportal.gov.pl/a.zip" incr="false" sln="adr"/></s:updateList></e>'
    )
    assert manifest.version_id == "v1" and manifest.packages[0].url.endswith("a.zip")
    records = list(iter_address_records_from_zip(_zip({"adresy.xml": ADDRESS_XML}), max_uncompressed_bytes=10**6))
    assert [(r.city, r.house_number, r.active) for r in records] == [("Sopot", "1", True)]


@pytest.mark.parametrize(
    "members",
    [{"../escape.xml": ADDRESS_XML}, {"/abs/escape.xml": ADDRESS_XML}, {"a/../../escape.xml": ADDRESS_XML}],
)
def test_address_dictionary_zip_slip_and_missing_xml_are_domain_errors(members: dict[str, bytes]) -> None:
    with pytest.raises(AddressIndexImportError):
        list(iter_address_records_from_zip(_zip(members), max_uncompressed_bytes=10**6))
    with pytest.raises(AddressIndexImportError, match="nie zawiera pliku XML"):
        list(iter_address_records_from_zip(_zip({"readme.txt": b"x"}), max_uncompressed_bytes=10**6))
    with pytest.raises(AddressIndexImportError, match="ZIP"):
        list(iter_address_records_from_zip(b"to nie jest zip", max_uncompressed_bytes=10**6))


def test_address_dictionary_zip_bomb_and_corrupt_stream_are_domain_errors() -> None:
    bomb = _zip({"a.xml": b"<r>" + b"<x>0</x>" * 400_000 + b"</r>"})  # ~3 MB po rozpakowaniu, mała paczka
    with pytest.raises(AddressIndexImportError, match="limit"):
        list(iter_address_records_from_zip(bomb, max_uncompressed_bytes=1_000_000))
    good = bytearray(_zip({"a.xml": b"<r>" + bytes((i * 7919 + i // 3) % 90 + 33 for i in range(20_000)) + b"</r>"}))
    start = good.find(b"a.xml") + 5
    for index in range(start + 4, start + 20):
        good[index] ^= 0xFF
    with pytest.raises(AddressIndexImportError):
        list(iter_address_records_from_zip(bytes(good), max_uncompressed_bytes=10**6))


# =========================================================================================================
# 5. ZIP: Zip Slip i zip bomb we wspólnym module oraz w pobieraniu BIP/POG
# =========================================================================================================


@pytest.mark.parametrize(
    "name",
    [
        "../escape.gml",
        "/abs/escape.gml",
        "a/../../escape.gml",
        "..\\escape.gml",
        "a\\..\\..\\escape.gml",
        "C:/x/../../escape.gml",
    ],
)
def test_safe_archive_rejects_path_traversal_names_and_writes_nothing(tmp_path: Path, name: str) -> None:
    work = tmp_path / "work"
    before = _tree(tmp_path)

    with pytest.raises(UnsafeArchiveError):
        extract_zip(_zip({name: b"x"}), work)

    assert _tree(tmp_path) - before <= {"work"}  # co najwyżej pusty katalog roboczy
    assert not (tmp_path.parent / "escape.gml").exists() and not Path("/abs/escape.gml").exists()


def test_safe_archive_symlink_entry_is_written_as_regular_file_inside_work_dir(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo("link.gml")
        info.create_system = 3
        info.external_attr = 0o120777 << 16  # dowiązanie symboliczne
        archive.writestr(info, "/etc/passwd")
    work = tmp_path / "work"

    extracted = extract_zip(buffer.getvalue(), work)

    assert [path.is_symlink() for path in extracted] == [False]
    assert extracted[0].resolve().parent == work.resolve() and extracted[0].read_text() == "/etc/passwd"


def test_safe_archive_limits_bombs_entries_and_time(tmp_path: Path) -> None:
    started = time.monotonic()
    bomb = _zip({"bomb.gml": b"\x00" * (20 * 1024 * 1024)})
    with pytest.raises(UnsafeArchiveError, match="współczynnik kompresji"):
        extract_zip(bomb, tmp_path / "a")
    with pytest.raises(UnsafeArchiveError):
        extract_zip(
            _zip({"big.gml": b"\x00" * 3_000_000}),
            tmp_path / "b",
            limits=ArchiveLimits(max_entry_uncompressed_bytes=1_000_000),
        )
    with pytest.raises(UnsafeArchiveError, match="wpisów"):
        extract_zip(_zip({f"{i}.gml": b"x" for i in range(20)}), tmp_path / "c", limits=ArchiveLimits(max_entries=5))
    assert time.monotonic() - started < 10
    assert not (tmp_path / "a").exists() or not any((tmp_path / "a").iterdir())


@pytest.mark.parametrize("archive", [b"", b"PK\x03\x04garbage", b"%PDF-1.4", bytes(range(256))])
def test_safe_archive_bad_input_is_bad_archive_error(tmp_path: Path, archive: bytes) -> None:
    with pytest.raises(BadArchiveError):
        extract_zip(archive, tmp_path)
    with pytest.raises(BadArchiveError):
        read_zip_members(archive)


def test_safe_archive_corrupt_deflate_stream_and_encrypted_entry_are_bad_archive_error(tmp_path: Path) -> None:
    noise = bytes((index * 7919 + index // 3) % 251 for index in range(20_000))
    good = bytearray(_zip({"a.gml": noise}))
    start = good.find(b"a.gml") + 5
    for index in range(start + 4, start + 24):
        good[index] ^= 0xFF
    with pytest.raises(BadArchiveError):
        extract_zip(bytes(good), tmp_path)
    with pytest.raises(BadArchiveError):
        read_zip_members(bytes(good))

    encrypted = bytearray(_zip({"a.gml": b"<r/>"}))
    encrypted[encrypted.find(b"PK\x03\x04") + 6] |= 0x01  # flaga szyfrowania w nagłówku lokalnym
    encrypted[encrypted.find(b"PK\x01\x02") + 8] |= 0x01  # i w katalogu centralnym
    with pytest.raises(BadArchiveError):
        extract_zip(bytes(encrypted), tmp_path / "enc")


def test_safe_archive_valid_zip_still_passes(tmp_path: Path) -> None:
    content = _zip({"dir/plan.gml": b"<gml/>", "note.txt": b"x"})
    extracted = extract_zip(content, tmp_path, allowed_suffixes=(".gml",))
    assert [path.name for path in extracted] == ["plan.gml"] and (
        tmp_path / "dir" / "plan.gml"
    ).read_bytes() == b"<gml/>"
    assert read_zip_members(content, allowed_suffixes=(".gml",)) == [("dir/plan.gml", b"<gml/>")]


@respx.mock
async def test_bip_zip_with_traversal_pdf_is_not_found_and_pdf_bomb_is_blocked_by_size(
    no_writes_outside: Callable[[], list[str]],
) -> None:
    respx.get("https://bip.example.test/slip.zip").mock(
        return_value=httpx.Response(
            200, content=_zip({"../uchwala.pdf": PDF_BYTES}), headers={"content-type": "application/zip"}
        )
    )
    with pytest.raises(MpzpDocumentNotFoundError):
        await fetch_mpzp_document("https://bip.example.test/slip.zip")

    oversized = _zip({"uchwala.pdf": PDF_BYTES + b"\x00" * (MPZP_MAX_DOCUMENT_SIZE_BYTES + 1024)})
    assert len(oversized) < 1_000_000  # silnie skompresowana „bomba”
    respx.get("https://bip.example.test/bomb.zip").mock(
        return_value=httpx.Response(200, content=oversized, headers={"content-type": "application/zip"})
    )
    with pytest.raises(MpzpDocumentSecurityError, match="rozmiar"):
        await fetch_mpzp_document("https://bip.example.test/bomb.zip")

    assert no_writes_outside() == []


@respx.mock
async def test_bip_corrupt_zip_is_fetch_error_and_non_pdf_inside_zip_is_security_error() -> None:
    respx.get("https://bip.example.test/bad.zip").mock(
        return_value=httpx.Response(200, content=b"PK\x03\x04uszkodzone", headers={"content-type": "application/zip"})
    )
    with pytest.raises(MpzpDocumentFetchError):
        await fetch_mpzp_document("https://bip.example.test/bad.zip")
    respx.get("https://bip.example.test/fake.zip").mock(
        return_value=httpx.Response(
            200, content=_zip({"uchwala.pdf": b"<html>to nie pdf</html>"}), headers={"content-type": "application/zip"}
        )
    )
    with pytest.raises(MpzpDocumentSecurityError):
        await fetch_mpzp_document("https://bip.example.test/fake.zip")


@pytest.mark.parametrize(
    "members",
    [{"../escape.gml": b"<x/>"}, {"/abs/escape.gml": b"<x/>"}],
)
def test_pog_vector_zip_slip_is_security_error_and_bomb_is_size_error(members: dict[str, bytes]) -> None:
    with pytest.raises(pog_fetch.PogVectorSecurityError):
        pog_fetch._extract_vector_entries_from_zip(_zip(members))  # noqa: SLF001
    bomb = _zip({"a.gml": b"\x00" * (MPZP_MAX_DOCUMENT_SIZE_BYTES + 1024)})
    with pytest.raises(pog_fetch.PogVectorSecurityError, match="limit"):
        pog_fetch._extract_vector_entries_from_zip(bomb)  # noqa: SLF001
    with pytest.raises(pog_fetch.PogVectorParseError):
        pog_fetch._extract_vector_entries_from_zip(b"PK\x03\x04uszkodzone")  # noqa: SLF001


@respx.mock
async def test_pog_vector_fetch_zip_slip_end_to_end_is_security_block_not_available() -> None:
    respx.get("https://bip.example.test/pog.zip").mock(
        return_value=httpx.Response(
            200, content=_zip({"../x.gml": b"<x/>"}), headers={"content-type": "application/zip"}
        )
    )

    result = await pog_fetch.fetch_pog_vector_data(["https://bip.example.test/pog.zip"])

    assert result.status == "wms_fallback_required"
    assert "POG_VECTOR_SECURITY_BLOCK" in {warning.code for warning in result.warnings}


@respx.mock
async def test_pog_vector_fetch_valid_geojson_and_zip_still_pass() -> None:
    geojson = (
        b'{"type":"FeatureCollection","crs":{"type":"name","properties":{"name":"EPSG:2180"}},"features":['
        b'{"type":"Feature","properties":{"nazwa":"Strefa","symbol":"A"},'
        b'"geometry":{"type":"Polygon","coordinates":[[[0,0],[10,0],[10,10],[0,10],[0,0]]]}}]}'
    )
    respx.get("https://bip.example.test/ok.zip").mock(
        return_value=httpx.Response(
            200, content=_zip({"strefy.geojson": geojson}), headers={"content-type": "application/zip"}
        )
    )

    result = await pog_fetch.fetch_pog_vector_data(["https://bip.example.test/ok.zip"])

    assert result.status in {"available", "partial"}
    assert not any(w.code == "POG_VECTOR_SECURITY_BLOCK" for w in result.warnings)


# =========================================================================================================
# 6. Rozmiar odpowiedzi i niedozwolony content type
# =========================================================================================================


@respx.mock
def test_ogc_client_response_size_is_limited_by_header_and_by_stream() -> None:
    respx.get(WFS_URL).mock(
        return_value=httpx.Response(
            200, content=b"<a/>", headers={"content-type": "application/xml", "content-length": "99999999"}
        )
    )
    with _client(max_response_bytes=1000) as client, pytest.raises(OgcLimitError):
        _fetch(client)

    respx.get(WFS_URL).mock(return_value=_xml_response(b"<a>" + b"x" * 50_000 + b"</a>"))
    with _client(max_response_bytes=1000) as client, pytest.raises(OgcLimitError):
        _fetch(client)


@respx.mock
def test_ogc_client_total_byte_budget_stops_paging() -> None:
    def page(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params["startIndex"])
        return _xml_response(_wfs_page(list(range(start, start + 100))))

    respx.get(WFS_URL).mock(side_effect=page)
    with _client(max_total_bytes=15_000) as client, pytest.raises(OgcLimitError) as caught:
        _fetch(client)

    assert caught.value.partial is not None and caught.value.partial.complete is False


@pytest.mark.parametrize(
    "content_type",
    [
        "text/html",
        "text/html; charset=utf-8",
        "application/javascript",
        "application/pdf",
        "image/png",
        "application/octet-stream",
        "text/plain",
    ],
)
@respx.mock
def test_ogc_client_rejects_non_xml_content_types_even_with_valid_xml_body(content_type: str) -> None:
    respx.get(WFS_URL).mock(return_value=_xml_response(_wfs_page([1]), content_type))

    with _client() as client, pytest.raises(OgcContractError, match="Content-Type"):
        _fetch(client)


@respx.mock
def test_ogc_client_html_with_script_in_xml_envelope_is_contract_error_not_empty_complete_result() -> None:
    html = b"<html><body><script>fetch('http://127.0.0.1/')</script></body></html>"
    respx.get(WFS_URL).mock(return_value=_xml_response(html))

    with _client() as client, pytest.raises(OgcContractError, match="nie jest kolekcją"):
        _fetch(client)


@respx.mock
def test_ogc_client_mismatched_body_is_not_xml() -> None:
    respx.get(WFS_URL).mock(return_value=_xml_response(b"%PDF-1.4 /JS (app.alert(1))"))

    with _client() as client, pytest.raises(OgcContractError, match="nie jest XML"):
        _fetch(client)


@pytest.mark.parametrize(
    ("content_type", "body"),
    [
        ("application/x-msdownload", b"MZ\x90\x00"),
        ("text/plain", b"%PDF-1.4"),
        ("image/svg+xml", b"<svg onload='x()'/>"),
        ("application/javascript", b"alert(1)"),
        ("", b"%PDF-1.4"),
    ],
)
@respx.mock
async def test_document_fetch_rejects_disallowed_content_types(content_type: str, body: bytes) -> None:
    respx.get("https://bip.example.test/f").mock(
        return_value=httpx.Response(200, content=body, headers={"content-type": content_type})
    )

    with pytest.raises(MpzpDocumentSecurityError, match="Content-Type"):
        await fetch_mpzp_document("https://bip.example.test/f")


@respx.mock
async def test_document_fetch_pdf_signature_mismatch_and_oversized_stream_are_security_errors() -> None:
    respx.get("https://bip.example.test/fake.pdf").mock(
        return_value=httpx.Response(200, content=b"<html>x</html>", headers={"content-type": "application/pdf"})
    )
    with pytest.raises(MpzpDocumentSecurityError):
        await fetch_mpzp_document("https://bip.example.test/fake.pdf")

    class Huge(httpx.AsyncByteStream):
        async def __aiter__(self):  # type: ignore[override]
            for _ in range(3):
                yield b"%PDF" + b"\x00" * (MPZP_MAX_DOCUMENT_SIZE_BYTES // 2)

    respx.get("https://bip.example.test/huge.pdf").mock(
        return_value=httpx.Response(200, stream=Huge(), headers={"content-type": "application/pdf"})
    )
    with pytest.raises(MpzpDocumentSecurityError, match="rozmiar"):
        await fetch_mpzp_document("https://bip.example.test/huge.pdf")


@respx.mock
async def test_document_fetch_valid_pdf_and_zip_with_pdf_still_pass() -> None:
    respx.get("https://bip.example.test/ok.pdf").mock(
        return_value=httpx.Response(200, content=PDF_BYTES, headers={"content-type": "application/pdf"})
    )
    respx.get("https://bip.example.test/ok.zip").mock(
        return_value=httpx.Response(
            200, content=_zip({"uchwala.pdf": PDF_BYTES}), headers={"content-type": "application/zip"}
        )
    )

    assert (await fetch_mpzp_document("https://bip.example.test/ok.pdf")).content == PDF_BYTES
    assert (await fetch_mpzp_document("https://bip.example.test/ok.zip")).content == PDF_BYTES


# =========================================================================================================
# 7. Paginacja WFS
# =========================================================================================================


@respx.mock
def test_wfs_page_limit_feature_limit_and_repeated_pages_are_never_complete() -> None:
    def full_pages(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params["startIndex"])
        return _xml_response(_wfs_page(list(range(start, start + 100))))

    respx.get(WFS_URL).mock(side_effect=full_pages)
    with _client(max_pages=3) as client, pytest.raises(OgcLimitError) as pages:
        _fetch(client)
    assert pages.value.partial is not None and pages.value.partial.complete is False
    assert respx.calls.call_count == 3

    respx.calls.reset()
    with _client(max_features=150) as client, pytest.raises(OgcLimitError) as features:
        _fetch(client)
    assert features.value.partial is not None and features.value.partial.complete is False

    respx.get(WFS_URL).mock(return_value=_xml_response(_wfs_page(list(range(100)))))
    with _client() as client:
        repeated = _fetch(client)
    assert repeated.complete is False


@respx.mock
def test_wfs_absurd_number_matched_with_empty_pages_terminates_and_is_not_complete() -> None:
    respx.get(WFS_URL).mock(return_value=_xml_response(_wfs_page([], matched=str(10**12))))

    with _client(max_pages=50) as client:
        try:
            result = _fetch(client)
        except OgcLimitError as exc:
            assert exc.partial is None or exc.partial.complete is False
        else:
            assert result.complete is False and respx.calls.call_count <= 50


@respx.mock
def test_wfs_negative_and_garbage_counts_do_not_hang_or_report_complete_nonsense() -> None:
    for matched in ("-5", "abc", "9" * 40):
        respx.get(WFS_URL).mock(return_value=_xml_response(_wfs_page([1, 2], matched=matched)))
        with _client(max_pages=5) as client:
            try:
                result = _fetch(client)
            except (OgcContractError, OgcLimitError):
                continue
            assert len(result.features) <= 2 * 5


@respx.mock
def test_valid_paginated_wfs_still_completes() -> None:
    def page(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params["startIndex"])
        return _xml_response(_wfs_page(list(range(start, min(start + 100, 250))), matched="250"))

    respx.get(WFS_URL).mock(side_effect=page)

    with _client() as client:
        result = _fetch(client)

    assert result.complete is True and len(result.features) == 250


# =========================================================================================================
# 8. KIMPZP (GetFeatureInfo) i ULDK: HTML z JS, rozmiar, przekierowania, formaty
# =========================================================================================================

KIMPZP_URL = "https://mapy.geoportal.gov.pl/wss/ext/KIMPZP"
PARCEL = Polygon([(500000, 300000), (500030, 300000), (500030, 300030), (500000, 300030)])


@pytest.fixture()
def kimpzp(monkeypatch: pytest.MonkeyPatch) -> str:
    from app.core.settings import settings

    monkeypatch.setattr(settings, "kimpzp_wms_base_url", KIMPZP_URL)
    return KIMPZP_URL


def test_kimpzp_html_with_javascript_never_yields_an_act_or_an_executable_link() -> None:
    html = (
        "<html><head><script>alert(1)</script></head><body onload='x()'>"
        "<table><tr><th>Obowiązujące MPZP</th></tr><tr><td>Dokument uchwalający</td>"
        '<td><a href="javascript:alert(1)">Uchwała nr 1/2020</a></td></tr></table>'
        "<script>document.write('<table>')</script></body></html>"
    )

    result = parse_kimpzp_feature_info(html)

    assert result.status != "available" or all(
        not (act.document_url or "").lower().startswith(("javascript:", "data:", "file:")) for act in result.acts
    )
    assert all("<script" not in message for message in result.messages)


def test_kimpzp_nested_tables_are_rejected_fast_as_unrecognized_not_no_match() -> None:
    started = time.monotonic()
    result = parse_kimpzp_feature_info(("<table><tr><td>" * 100_000) + "x" + ("</td></tr></table>" * 100_000))

    assert time.monotonic() - started < 5
    assert result.status == "unknown" and result.acts == ()


@pytest.mark.parametrize(
    "payload",
    ["", "   ", "{", "[1,2", "<table>", "\x00\x01\x02", "{" * 100_000, "[" * 100_000, "<a>" * 100_000, "&" * 1000],
    ids=[
        "empty",
        "blank",
        "brace",
        "json-cut",
        "table-open",
        "control",
        "braces-100k",
        "brackets-100k",
        "tags-100k",
        "ampersands",
    ],
)
def test_kimpzp_parser_never_raises_and_never_reports_no_restriction_for_garbage(payload: str) -> None:
    result = parse_kimpzp_feature_info(payload)

    assert result.status in {"unknown", "unavailable"}


@respx.mock
async def test_kimpzp_oversized_response_is_a_failed_point_not_no_match(kimpzp: str) -> None:
    respx.get(KIMPZP_URL).mock(
        return_value=httpx.Response(
            200, content=b"<html>" + b"x" * (KIMPZP_MAX_RESPONSE_BYTES + 10), headers={"content-type": "text/html"}
        )
    )

    result = await discover_mpzp(PARCEL)

    assert result.status != "no_match" and result.failed_points == result.sampled_points > 0


@respx.mock
async def test_kimpzp_oversized_stream_is_cut_without_reading_everything(kimpzp: str) -> None:
    read = {"bytes": 0}

    class Endless(httpx.AsyncByteStream):
        async def __aiter__(self):  # type: ignore[override]
            for _ in range(1000):
                read["bytes"] += 1_000_000
                yield b"x" * 1_000_000

    respx.get(KIMPZP_URL).mock(
        return_value=httpx.Response(200, stream=Endless(), headers={"content-type": "text/html"})
    )

    result = await discover_mpzp(PARCEL)

    assert result.failed_points == result.sampled_points and result.status != "no_match"
    assert read["bytes"] < 100_000_000 * result.sampled_points  # nie 1000 MB na punkt


@respx.mock
async def test_kimpzp_redirect_is_not_followed_and_is_a_failed_point(kimpzp: str) -> None:
    respx.get(KIMPZP_URL).mock(return_value=httpx.Response(302, headers={"location": "https://evil.example.test/x"}))
    evil = respx.get("https://evil.example.test/x").mock(return_value=httpx.Response(200, content=b"<html></html>"))

    result = await discover_mpzp(PARCEL)

    assert evil.call_count == 0
    assert result.failed_points == result.sampled_points and result.status != "no_match"


@respx.mock
async def test_kimpzp_http_error_and_timeout_are_not_no_restriction(kimpzp: str) -> None:
    respx.get(KIMPZP_URL).mock(return_value=httpx.Response(500, content=b"awaria"))
    server_error = await discover_mpzp(PARCEL)
    respx.get(KIMPZP_URL).mock(side_effect=httpx.ReadTimeout("wolno"))
    timeout = await discover_mpzp(PARCEL)

    for result in (server_error, timeout):
        assert result.status != "no_match" and result.failed_points == result.sampled_points


@pytest.fixture()
def uldk_no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_seconds: float) -> None:
        return None

    monkeypatch.setattr(uldk.asyncio, "sleep", instant)


@pytest.mark.parametrize(
    "identifier",
    [
        "../../etc/passwd",
        "146510_8.0502.1/3&request=Evil",
        "1' OR '1'='1",
        "146510_8.0502.1/3\nfoo",
        "",
        "A" * 5000,
        "146510_8.0502.1/3;DROP",
        "%00",
    ],
)
@respx.mock
async def test_uldk_malformed_parcel_identifiers_are_rejected_before_any_request(identifier: str) -> None:
    with pytest.raises(uldk.InvalidParcelIdentifierError):
        await uldk.get_parcel_by_id(identifier)

    assert len(respx.calls) == 0


@respx.mock
async def test_uldk_redirect_is_not_followed(uldk_no_sleep: None) -> None:
    respx.get(uldk.ULDK_BASE_URL).mock(
        return_value=httpx.Response(302, headers={"location": "https://evil.example.test/"})
    )
    evil = respx.get("https://evil.example.test/").mock(return_value=httpx.Response(200, text="0\n"))

    with pytest.raises(uldk.UldkServiceUnavailableError):
        await uldk.get_parcel_by_xy(500000.0, 300000.0)

    assert evil.call_count == 0


@respx.mock
async def test_uldk_oversized_response_is_service_failure_not_parcel_not_found(uldk_no_sleep: None) -> None:
    respx.get(uldk.ULDK_BASE_URL).mock(
        return_value=httpx.Response(200, content=b"0\n" + b"x" * (uldk.ULDK_MAX_RESPONSE_BYTES + 1))
    )

    with pytest.raises(uldk.UldkServiceUnavailableError, match="limit"):
        await uldk.get_parcel_by_xy(500000.0, 300000.0)


@pytest.mark.parametrize(
    "body",
    [
        "0\n146510_8.0502.1/3|POINT(1 1)|146510",
        "0\n146510_8.0502.1/3|SRID=4326;POLYGON((0 0,1 0,1 1,0 0))|146510",
        "0\n146510_8.0502.1/3|<script>alert(1)</script>|146510",
        "0\n146510_8.0502.1/3",
        "0\n|||",
        "\x00\x00",
        "2\nbla",
        "<html>strona bledu</html>",
    ],
)
def test_uldk_hostile_bodies_end_in_domain_errors(body: str) -> None:
    with pytest.raises((uldk.InvalidUldkResponseError, uldk.ParcelNotFoundError, uldk.UldkServiceUnavailableError)):
        uldk._parse_uldk_response(body, "test")  # noqa: SLF001


def test_uldk_valid_response_still_parses() -> None:
    body = (
        Path(__file__).parent / "fixtures" / "source_contracts" / "uldk" / "poprawna_146510_8.0502.1_3.txt"
    ).read_text(encoding="utf-8")
    parsed = uldk._parse_uldk_response(body, "test")  # noqa: SLF001
    assert parsed.parcel_identifier == "146510_8.0502.1/3" and parsed.geometry_wkt.startswith("POLYGON")


# =========================================================================================================
# 9. PDF ze skryptem i PDF uszkodzony
# =========================================================================================================

PDF_WITH_SCRIPT = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R/OpenAction 4 0 R/AA<</O 4 0 R>>>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
    b"4 0 obj<</S/JavaScript/JS(app.alert\\(1\\); this.submitForm\\('http://127.0.0.1/steal'\\))>>endobj\n"
    b"trailer<</Root 1 0 R/Size 5>>\n%%EOF"
)


def _blob(content: bytes, media_type: str) -> DocumentBlob:
    return DocumentBlob(
        content=content,
        media_type=media_type,
        filename="d",
        source_metadata=SourceMetadata(
            source_name="MPZP_BIP",
            source_url="https://bip.example.test/d",
            fetched_at=datetime.now(timezone.utc),
            response_status=200,
            confidence=0.5,
            manual_review_required=True,
        ),
    )


@respx.mock
async def test_pdf_with_javascript_is_only_text_extracted_and_nothing_is_requested() -> None:
    extraction = await extract_document_text(_blob(PDF_WITH_SCRIPT, "application/pdf"))

    assert len(respx.calls) == 0
    assert (
        extraction.extraction_method == "pdf_text" and extraction.needs_ocr is True
    )  # brak tekstu => ręczna weryfikacja
    assert "alert" not in "".join(extraction.pages)


async def test_hostile_pdf_never_escapes_the_parser_facade_as_exception() -> None:
    for content in (
        b"%PDF-1.4 garbage",
        PDF_WITH_SCRIPT + b"\x00" * 10,
        b"%PDF-" + b"\xff" * 5000,
        b"%PDF-1.4\n" + b"[" * 100_000,
    ):
        result = await parse_mpzp_document(_blob(content, "application/pdf"))
        assert result.status in {"failed", "partial"} and not any(zone.parameters for zone in result.zones)


async def test_amending_document_with_hostile_pdf_is_no_text_not_an_indexing_crash() -> None:
    from datetime import date

    from app.modules.planning.domain.mpzp_index import ActIndexSpec, AmendingDocument
    from app.services.mpzp_index_amendments import read_amendments

    spec = ActIndexSpec(
        act_key="X",
        document_url="https://bip.example.test/a.pdf",
        amending_documents=(AmendingDocument("XX/1/25", date(2025, 1, 1), "https://bip.example.test/z.pdf"),),
    )

    async def fetcher(_url: str) -> DocumentBlob:
        return _blob(b"%PDF-1.4 garbage", "application/pdf")

    report = await read_amendments(spec, fetcher, "§ 1. Tekst.", ["1MN"])

    assert [read.status for read in report.reads] == ["no_text"] and report.all_read is False


def test_deeply_nested_json_is_a_domain_error_in_pog_and_kimpzp_and_gml_paths() -> None:
    deep = "[" * 100_000
    with pytest.raises(pog_fetch.PogVectorParseError):
        pog_fetch._parse_vector_document(deep.encode(), "x.geojson")  # noqa: SLF001
    with pytest.raises(GmlResponseError):
        parse_feature_collection("{" + '"a":' * 100_000)
    with pytest.raises(kiut._MalformedKiutResponse):  # noqa: SLF001
        kiut._parse_geojson_networks("[" * 100_000, "https://x.test/", None)  # noqa: SLF001
    assert parse_kimpzp_feature_info(deep).status == "unknown"


# =========================================================================================================
# 10. Nieprawidłowe jednostki i wartości parametrów planu
# =========================================================================================================


@pytest.mark.parametrize(
    "text",
    [
        "maksymalna wysokość zabudowy 15 stóp",
        "maksymalna wysokość zabudowy 12 km",
        "maksymalna wysokość zabudowy 99999999 m",
        "maksymalna wysokość zabudowy 1e999 m",
        "maksymalna wysokość zabudowy 0 m",
        "maksymalna wysokość zabudowy nan m",
        "minimalny udział powierzchni biologicznie czynnej 250%",
        "maksymalna powierzchnia zabudowy 40 ha",
        "maksymalna intensywność zabudowy nan",
        "maksymalna wysokość zabudowy " + "9" * 5000 + " m",
    ],
    ids=["feet", "km", "huge", "1e999", "zero", "nan", "bio-250pct", "hectares", "intensity-nan", "digits-5000"],
)
def test_plan_parameters_with_foreign_units_or_absurd_values_yield_no_value(text: str) -> None:
    started = time.monotonic()

    matches = extract_numeric_matches(text, "MW")

    assert [name for name, _unit, found in matches if found] == []  # brak wartości, a nie zgadnięta liczba
    assert time.monotonic() - started < 5


def test_plan_parameters_valid_values_in_correct_units_still_extract() -> None:
    found = {
        name: [m.normalized_value for m in ms]
        for name, _unit, ms in extract_numeric_matches("maksymalna wysokość zabudowy 12 m", "MW")
        if ms
    }
    assert found == {"max_building_height_m": [12.0]}


def test_plan_parameter_text_flood_is_bounded_in_time() -> None:
    started = time.monotonic()
    extract_numeric_matches("maksymalna wysokość zabudowy 15 m " * 20_000, "MW")
    assert time.monotonic() - started < 20


# =========================================================================================================
# 11. Zbiorczo: żaden z wektorów nie kończy się niekontrolowanym wyjątkiem
# =========================================================================================================


def test_domain_error_types_are_distinct_from_no_restriction_signals() -> None:
    assert issubclass(MpzpDocumentSecurityError, MpzpDocumentError) and issubclass(
        MpzpDocumentFetchError, MpzpDocumentError
    )
    assert not issubclass(MpzpDocumentSecurityError, MpzpDocumentFetchError)  # blokada bezpieczeństwa ≠ niedostępność
    assert issubclass(OgcLimitError, Exception) and asyncio.iscoroutinefunction(fetch_mpzp_document)
