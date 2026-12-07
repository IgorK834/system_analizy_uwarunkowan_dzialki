"""Wycinek obrazu strony skanu dla recenzenta (MP-08): okno, kontrola skrótu dokumentu, kody błędów."""

from __future__ import annotations

import asyncio
import hashlib
from types import SimpleNamespace

import pytest

from app.services.mpzp_scan_crop import (
    CONTEXT_MARGIN_PT,
    MAX_CROP_HEIGHT_PT,
    CropError,
    _CropPayload,
    _render_crop,
    crop_window,
    evidence_crop_png,
)
from tests.test_mpzp_scan_evidence import _minimal_pdf

PDF = _minimal_pdf()
REGION = {"page_number": 1, "left": 50.0, "top": 300.0, "width": 80.0, "height": 14.0, "unit": "pt", "method": "char_span"}


def _source(**overrides: object) -> dict:
    base = {
        "payload": {"evidence_region": REGION},
        "document_url": "https://bip.example.gov.pl/uchwala.pdf",
        "document_sha256": hashlib.sha256(PDF).hexdigest(),
        "extraction_method": "ocr",
        "version_status": "active",
    }
    base.update(overrides)
    return base


async def _fetch(_url: str) -> SimpleNamespace:
    return SimpleNamespace(content=PDF)


class FakeWorker:
    def __init__(self) -> None:
        self.payloads: list[_CropPayload] = []

    async def run(self, function, payload):  # noqa: ANN001, ANN201
        self.payloads.append(payload)
        return b"\x89PNG-fake"


def test_window_is_a_full_width_band_around_the_value() -> None:
    assert crop_window(REGION) == (1, 300.0 - CONTEXT_MARGIN_PT, 14.0 + 2 * CONTEXT_MARGIN_PT)
    assert crop_window({**REGION, "top": 5.0})[1] == 0.0
    assert crop_window({**REGION, "height": 5000.0})[2] == MAX_CROP_HEIGHT_PT
    with pytest.raises(CropError) as error:
        crop_window({"page_number": 0, "top": 1, "height": 1})
    assert error.value.status == 422


def test_crop_is_rendered_from_the_document_with_the_version_hash() -> None:
    worker = FakeWorker()
    image = asyncio.run(evidence_crop_png(_source(), fetch=_fetch, worker=worker))  # type: ignore[arg-type]
    assert image.startswith(b"\x89PNG")
    assert worker.payloads[0].page_number == 1 and worker.payloads[0].dpi == 150


@pytest.mark.parametrize(
    ("source", "status"),
    [
        (None, 404),
        (_source(extraction_method="pdf_text"), 404),
        (_source(payload={}), 404),
        (_source(document_sha256="0" * 64), 409),
    ],
)
def test_crop_errors_map_to_http_statuses(source: dict | None, status: int) -> None:
    with pytest.raises(CropError) as error:
        asyncio.run(evidence_crop_png(source, fetch=_fetch, worker=FakeWorker()))  # type: ignore[arg-type]
    assert error.value.status == status


def test_fetch_failure_is_a_bad_gateway() -> None:
    async def failing(_url: str) -> None:
        raise OSError("down")

    with pytest.raises(CropError) as error:
        asyncio.run(evidence_crop_png(_source(), fetch=failing, worker=FakeWorker()))  # type: ignore[arg-type]
    assert error.value.status == 502


def test_render_returns_a_png_band() -> None:
    pytest.importorskip("fitz")
    image = _render_crop(_CropPayload(PDF, 1, 264.0, 86.0, 72))
    assert image.startswith(b"\x89PNG")
    with pytest.raises(ValueError):
        _render_crop(_CropPayload(PDF, 2, 0.0, 10.0, 72))
