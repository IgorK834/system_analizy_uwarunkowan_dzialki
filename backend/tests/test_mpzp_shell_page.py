"""Strona bez treści dokumentu (powłoka aplikacji, pusta strona) nie jest tekstem uchwały (ADR-077 pkt 4, uogólnione).

Wszystkie strony są syntetyczne; pobranie idzie prawdziwym torem ``fetch_mpzp_document`` z atrapą transportu HTTP.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx

from app.db.session import SessionLocal
from app.schemas.analyze import ParcelIdAnalyzeRequest
from app.services import analysis_orchestrator, mpzp_fetch
from app.services.mpzp_fetch import MpzpDocumentNotFoundError, fetch_mpzp_document
from app.services.report import _build_report_context, _render_report_html
from tests.test_analysis_orchestrator import _PREFIX, _cleanup, _empty_context, _found_discovery, _lookup

URL = "https://akty.example.test/Urzad/document/1/"
HTML = {"content-type": "text/html; charset=utf-8"}

SHELL = (
    b'<!DOCTYPE html><html lang="pl"><head><title>Baza Akt\xc3\xb3w</title><style>body{margin:0}</style></head>'
    b'<body><h1 class="sr-only">Baza Akt\xc3\xb3w</h1><app-root></app-root>'
    b'<script src="main.js" type="module"></script></body></html>'
)
NOSCRIPT_ONLY = (
    "<html><head><script src='app.js'></script></head><body><div id='root'></div>"
    "<noscript>" + "Aby zobaczyć dokument, włącz obsługę JavaScript w przeglądarce. " * 8 + "</noscript></body></html>"
).encode()
EMPTY = b"<html><body>   </body></html>"
SHORT_GENUINE = (
    "<html><head><script src='menu.js'></script></head><body>"
    "<p>§ 1. Dla terenu 1MN maksymalna wysokość zabudowy wynosi 9 m.</p></body></html>"
).encode()
SHORT_WITHOUT_SCRIPT = "<html><body><p>Treść uchwały na stronie.</p></body></html>".encode()
LONG_GENUINE = (
    "<html><head><script src='menu.js'></script></head><body><table><tr><td>"
    + "Przeznaczenie terenu: zabudowa mieszkaniowa jednorodzinna. " * 10
    + "</td></tr></table></body></html>"
).encode()
LINKED_FILE = (
    b"<html><head><script src='app.js'></script></head><body><a href='/pliki/uchwala.pdf'>PDF</a></body></html>"
)


def _page(content: bytes) -> httpx.Response:
    return httpx.Response(200, headers=HTML, content=content)


@pytest.fixture(autouse=True)
def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    async def allow(_hostname: str) -> None:
        return None

    monkeypatch.setattr(mpzp_fetch, "_ensure_host_is_public", allow)


@pytest.mark.parametrize("content", [SHELL, NOSCRIPT_ONLY, EMPTY, b""], ids=["shell", "noscript", "blank", "empty"])
@respx.mock
async def test_page_without_document_text_is_unavailable_with_address(content: bytes) -> None:
    respx.get(URL).mock(return_value=_page(content))

    with pytest.raises(MpzpDocumentNotFoundError) as error:
        await fetch_mpzp_document(URL)

    assert "nie zawiera treści dokumentu" in str(error.value)
    assert URL in str(error.value)


@pytest.mark.parametrize("content", [SHORT_GENUINE, SHORT_WITHOUT_SCRIPT, LONG_GENUINE], ids=["short", "no-script", "long"])
@respx.mock
async def test_page_with_text_is_still_returned_for_manual_review(content: bytes) -> None:
    respx.get(URL).mock(return_value=_page(content))

    blob = await fetch_mpzp_document(URL)

    assert blob.media_type == "text/html" and blob.content == content
    assert blob.source_metadata.manual_review_required is True


@respx.mock
async def test_shell_with_file_link_still_follows_the_link() -> None:
    respx.get(URL).mock(return_value=_page(LINKED_FILE))
    respx.get("https://akty.example.test/pliki/uchwala.pdf").mock(
        return_value=httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.4 test")
    )

    blob = await fetch_mpzp_document(URL)

    assert blob.media_type == "application/pdf"


@respx.mock
async def test_redirect_to_a_shell_is_unavailable_with_the_original_address() -> None:
    respx.get(URL).mock(return_value=httpx.Response(302, headers={"location": "https://app.example.test/?s=abc"}))
    respx.get("https://app.example.test/?s=abc").mock(return_value=_page(SHELL))

    with pytest.raises(MpzpDocumentNotFoundError) as error:
        await fetch_mpzp_document(URL)

    assert URL in str(error.value) and "s=abc" not in str(error.value)


@respx.mock
async def test_analysis_does_not_parse_a_shell_and_reports_reason_and_address(monkeypatch: pytest.MonkeyPatch) -> None:
    parsed: list[object] = []

    async def parser(*args: object, **kwargs: object) -> None:
        parsed.append(args)

    monkeypatch.setattr(analysis_orchestrator, "parse_mpzp_document", parser)
    respx.get(URL).mock(return_value=_page(SHELL))

    result, source, _evidence, warnings = await analysis_orchestrator._parse_document_with_audit(
        URL,
        ["1MN"],
        planning_act_identifier="akt-testowy",
        act_version=None,
        parcel_identifier="000000_0.0000.1",
        db=None,
    )

    assert parsed == [] and result is None and source is None
    assert [warning.code for warning in warnings] == ["MPZP_DOCUMENT_UNAVAILABLE"]
    assert "nie zawiera treści dokumentu" in warnings[0].message and URL in warnings[0].message


@pytest.mark.parametrize(("content", "kept"), [(SHELL, False), (LONG_GENUINE, True)], ids=["shell", "text"])
def test_resume_ignores_a_shell_pinned_before_the_rule(content: bytes, kept: bool) -> None:
    from app.services.analysis_resume import _readable_pinned_document

    blob = SimpleNamespace(media_type="text/html", content=content)

    assert (_readable_pinned_document(blob) is blob) is kept


@respx.mock
async def test_full_analysis_counts_mpzp_as_missing_and_report_gives_the_address() -> None:
    """Przed regułą parser zwracał z powłoki pustą strefę, a kompletność liczyła MPZP jako sprawdzone."""
    identifier = f"{_PREFIX}SHELL"
    discovery = _found_discovery()
    act = dataclasses.replace(discovery.acts[0], text_url=URL)
    discovery = dataclasses.replace(discovery, uchwala_url=URL, acts=[act])
    respx.get(URL).mock(return_value=_page(SHELL))
    try:
        with (
            patch("app.services.analysis_orchestrator.resolve_parcel", new=AsyncMock(return_value=_lookup(identifier))),
            patch("app.services.analysis_orchestrator.analyze_context", new=AsyncMock(return_value=_empty_context())),
            patch("app.services.analysis_orchestrator.discover_mpzp", new=AsyncMock(return_value=discovery)),
            SessionLocal() as db,
        ):
            response = await analysis_orchestrator.run_analysis(
                ParcelIdAnalyzeRequest(method="parcel_id", parcel_identifier=identifier), db
            )
    finally:
        _cleanup()

    assert response.mpzp_zones == []
    assert response.completeness is not None
    mpzp = next(item for item in response.completeness.sections if item.section == "mpzp")
    assert mpzp.state == "missing"
    html = _render_report_html(_build_report_context(response))
    assert "nie zawiera treści dokumentu" in html and URL in html
