"""Dokument z repozytorium RU i wybór adresu tekstu (ADR-077). Odpowiedzi są syntetyczne; testy nie używają sieci."""

from __future__ import annotations

import socket
from typing import Any

import httpx
import pytest
import respx

from app.core.settings import settings
from app.modules.planning.domain.mpzp_acts import pick_text_link
from app.modules.planning.domain.resolution_lookup import LOOKUP_LINK_NOT_A_DOCUMENT, classify_link
from app.services.mpzp_fetch import MpzpDocumentNotFoundError, MpzpRuRepositoryError, fetch_mpzp_document

DOC = "11111111-2222-3333-4444-555555555555"
ATT = "66666666-7777-8888-9999-000000000000"
PAGE = f"https://rejestr-urbanistyczny.gov.pl/repository/{DOC}"
META = f"https://rejestr-urbanistyczny.gov.pl/api/public/repo/document/{DOC}"
FILE = f"{META}/attachment/{ATT}/download"
PDF = b"%PDF-1.5 synthetic"
SHELL = httpx.Response(200, content=b"<!doctype html><html><app-root></app-root></html>", headers={"content-type": "text/html"})


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0))])
    monkeypatch.setattr(settings, "ru_published_min_interval_seconds", 0.0)
    monkeypatch.setattr(settings, "ru_repository_download_enabled", True)


def _metadata(number: str = "XI/1/09", names: tuple[str, ...] = ("XI_1_09.pdf",)) -> httpx.Response:
    attachments: list[dict[str, Any]] = [{"fileType": "PUBLIC", "id": ATT, "name": name} for name in names]
    return httpx.Response(200, json={"identificationNumber": number, "attachments": attachments})


def _file(content: bytes = PDF) -> httpx.Response:
    return httpx.Response(200, content=content, headers={"content-type": "application/octet-stream"})


@respx.mock
async def test_repository_page_address_yields_the_public_pdf_attachment() -> None:
    respx.get(META).mock(return_value=_metadata())
    respx.get(FILE).mock(return_value=_file())

    blob = await fetch_mpzp_document(PAGE, expected_number="XI/1/2009")

    assert (blob.content, blob.media_type, blob.filename) == (PDF, "application/pdf", "XI_1_09.pdf")
    assert str(blob.source_metadata.source_url) == FILE
    assert [str(call.request.url) for call in respx.calls] == [META, FILE]


@respx.mock
async def test_document_with_another_resolution_number_is_not_downloaded() -> None:
    respx.get(META).mock(return_value=_metadata(number="XI/2/09"))

    with pytest.raises(MpzpRuRepositoryError, match="XI/2/09.*otworzyć ręcznie"):
        await fetch_mpzp_document(PAGE, expected_number="XI/1/09")

    assert len(respx.calls) == 1


@pytest.mark.parametrize(
    ("metadata", "file"),
    [
        (httpx.Response(401, json={}), None),
        (SHELL, None),
        (_metadata(names=("a.pdf", "b.pdf")), None),
        (_metadata(), SHELL),
        (_metadata(), _file(b"not a pdf")),
    ],
    ids=["refused", "shell-metadata", "two-pdfs", "shell-file", "not-pdf"],
)
@respx.mock
async def test_unusable_repository_answer_fails_with_a_reason(metadata: httpx.Response, file: httpx.Response | None) -> None:
    respx.get(META).mock(return_value=metadata)
    if file is not None:
        respx.get(FILE).mock(return_value=file)

    with pytest.raises(MpzpRuRepositoryError, match="otworzyć ręcznie"):
        await fetch_mpzp_document(PAGE)


@respx.mock
async def test_ru_app_page_is_never_returned_as_document_text() -> None:
    respx.get("https://rejestr-urbanistyczny.gov.pl/published/1").mock(return_value=SHELL)

    with pytest.raises(MpzpDocumentNotFoundError, match="strony aplikacji"):
        await fetch_mpzp_document("https://rejestr-urbanistyczny.gov.pl/published/1")


def test_direct_pdf_wins_over_repository_page_and_unreadable_formats_come_last() -> None:
    pdf, rtf = "https://mapy.example.pl/u.pdf", "https://bip.example.pl/download/1/u.rtf"
    html = "https://bip.example.pl/uchwala.html"
    assert pick_text_link([PAGE, rtf, pdf], True) == pdf
    assert pick_text_link([rtf, PAGE, html], True) == PAGE
    assert pick_text_link([PAGE, rtf, pdf]) == pdf
    assert pick_text_link([rtf, PAGE, html]) == html
    assert classify_link(PAGE, repository_downloads=True) == (PAGE, None)
    assert classify_link(PAGE) == (None, LOOKUP_LINK_NOT_A_DOCUMENT)


@respx.mock
async def test_disabled_download_makes_no_request_and_names_the_page(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ru_repository_download_enabled", False)

    with pytest.raises(MpzpRuRepositoryError, match=f"wyłączone.*{PAGE}"):
        await fetch_mpzp_document(PAGE)

    assert len(respx.calls) == 0
