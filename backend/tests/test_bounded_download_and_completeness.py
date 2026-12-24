"""Ucięte odpowiedzi GDOŚ i limit rozmiaru egzekwowany w trakcie pobierania (#359). Dane syntetyczne."""

import gzip
from collections.abc import AsyncIterator

import httpx
import pytest
import respx

from app.core.settings import settings
from app.services import gdos, kiut_coverage
from app.services.bounded_get import get_bounded
from app.services.wms_tiles import wms_tile_registry
from tests.risk_fixtures import Zone, gdos_collection

LAYER = "GDOS:Rezerwaty"
ONE = gdos_collection("Rezerwaty", Zone("Rezerwaty.1", (500000, 200000, 500050, 200050), name="Testowy"))


def _with_counts(attributes: str, body: str = ONE) -> str:
    return body.replace("<wfs:FeatureCollection ", f"<wfs:FeatureCollection {attributes} ", 1)


async def _fetch_layer(text: str):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: httpx.Response(200, text=text))) as client:
        return await gdos._fetch_layer(client, LAYER, "0,0,1,1,EPSG:2180")


@pytest.mark.parametrize(
    "attributes",
    [
        'numberMatched="3" numberReturned="1"',  # serwer obciął liczbę cech
        'numberMatched="2" numberReturned="2"',  # w treści jest mniej cech, niż deklaruje nagłówek
        'numberMatched="unknown" numberReturned="2"',
        'numberMatched="unknown" numberReturned="1" next="https://sdi.gdos.gov.pl/wfs?startIndex=1"',
        'next="https://sdi.gdos.gov.pl/wfs?startIndex=1"',
    ],
)
async def test_detectably_truncated_response_is_unavailable(attributes: str) -> None:
    with pytest.raises(gdos.GdosServiceUnavailableError) as error:
        await _fetch_layer(_with_counts(attributes))

    assert error.value.reason_code == gdos.REASON_INCOMPLETE_RESPONSE
    assert LAYER in str(error.value)
    assert error.value.source_metadata is not None and error.value.source_metadata.manual_review_required


@pytest.mark.parametrize(
    "attributes",
    [
        "",
        'numberMatched="1" numberReturned="1"',
        'numberMatched="unknown" numberReturned="1"',
        'numberMatched="unknown"',
    ],
)
async def test_complete_or_uncountable_response_is_accepted(attributes: str) -> None:
    features, *_rest = await _fetch_layer(_with_counts(attributes))

    assert [feature.feature_id for feature in features] == ["Rezerwaty.1"]


class _Chunks(httpx.AsyncByteStream):
    """Strumień 64 fragmentów po 1 KiB, który liczy, ile z nich faktycznie pobrano."""

    def __init__(self, chunks: list[bytes] | None = None) -> None:
        self.chunks = chunks or [b"x" * 1024] * 64
        self.sent = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.chunks:
            self.sent += 1
            yield chunk


async def _bounded(response: httpx.Response, max_bytes: int):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: response)) as client:
        return await get_bounded(client, "https://example.test", params={}, timeout=5.0, max_bytes=max_bytes)


async def test_download_stops_as_soon_as_the_limit_is_exceeded() -> None:
    stream = _Chunks()

    response, too_large = await _bounded(httpx.Response(200, stream=stream), 4096)

    assert too_large and response.content == b""
    assert stream.sent == 5


async def test_limit_counts_decompressed_bytes() -> None:
    compressed = gzip.compress(b"0" * 100_000)
    assert len(compressed) < 1000

    response, too_large = await _bounded(
        httpx.Response(200, stream=_Chunks([compressed]), headers={"content-encoding": "gzip"}), 1000
    )

    assert too_large and response.content == b""


async def test_body_up_to_the_limit_is_returned_with_dataset_date_header() -> None:
    headers = {"content-type": "text/xml", "last-modified": "Wed, 14 Oct 2026 12:00:00 GMT", "content-encoding": "gzip"}

    response, too_large = await _bounded(
        httpx.Response(200, stream=_Chunks([gzip.compress(b"a" * 1000)]), headers=headers), 1000
    )

    assert not too_large and response.text == "a" * 1000
    assert response.headers["last-modified"] == headers["last-modified"]
    assert "content-encoding" not in response.headers


@respx.mock
async def test_gdos_oversized_body_without_content_length_is_not_downloaded_whole(monkeypatch) -> None:
    monkeypatch.setattr(gdos, "GDOS_MAX_RESPONSE_BYTES", 4096)
    stream = _Chunks()
    respx.get(settings.gdos_wfs_base_url).mock(return_value=httpx.Response(200, stream=stream))

    async with httpx.AsyncClient() as client:
        with pytest.raises(gdos.GdosServiceUnavailableError) as error:
            await gdos._fetch_layer(client, LAYER, "0,0,1,1,EPSG:2180")

    assert error.value.reason_code == gdos.REASON_INVALID_RESPONSE
    assert stream.sent == 5


async def test_kiut_oversized_body_is_cut_off_and_coverage_stays_unknown(monkeypatch) -> None:
    monkeypatch.setattr(kiut_coverage, "KIUT_COVERAGE_MAX_RESPONSE_BYTES", 4096)
    stream = _Chunks()
    source = wms_tile_registry.get("kiut").source
    transport = httpx.MockTransport(lambda _r: httpx.Response(200, stream=stream))

    async with httpx.AsyncClient(transport=transport) as client:
        result = await kiut_coverage.check_kiut_coverage_projected(500000, 200000, client=client, source=source)

    assert result.coverage_status == "unknown"
    assert stream.sent == 5
