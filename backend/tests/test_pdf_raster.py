"""Adapter rasteryzacji PDF z wymiennym silnikiem (AU-407, ADR-046): oba silniki, ten sam kontrakt."""

from __future__ import annotations

import io

import fitz
import pytest
from PIL import Image, ImageChops, ImageStat

from app.shared.pdf_raster import (
    BACKENDS,
    UnknownPdfBackendError,
    open_pdf,
    selected_backend,
)
from app.services.mpzp_scan_crop import _CropPayload, _render_crop


def _pdf(pages: int = 2) -> bytes:
    document = fitz.open()
    for index in range(pages):
        page = document.new_page(width=300, height=400)
        page.insert_text((30, 60), f"Strona {index + 1}: wysokosc 12 m", fontsize=14)
    return document.tobytes()


def _gray(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png)).convert("L")


def test_default_and_env_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PDF_RENDER_BACKEND", raising=False)
    assert selected_backend() == "pymupdf"
    monkeypatch.setenv("PDF_RENDER_BACKEND", "PDFium")
    assert selected_backend() == "pdfium"
    monkeypatch.setenv("PDF_RENDER_BACKEND", "gs")
    with pytest.raises(UnknownPdfBackendError):
        selected_backend()


@pytest.mark.parametrize("backend", BACKENDS)
def test_page_count_size_and_render(backend: str) -> None:
    with open_pdf(_pdf(), backend) as document:
        assert document.page_count == 2
        assert document.page_size(0) == pytest.approx((300.0, 400.0))
        page = document.render(0, 200 / 72.0)
    assert (page.width_px, page.height_px) == pytest.approx((834, 1112), abs=1)
    image = Image.open(io.BytesIO(page.png))
    assert image.mode == "RGB" and image.size == (page.width_px, page.height_px)


def test_backends_agree_on_geometry_and_pixels() -> None:
    pdf = _pdf(1)
    with open_pdf(pdf, "pymupdf") as a, open_pdf(pdf, "pdfium") as b:
        ra, rb = a.render(0, 2.0), b.render(0, 2.0)
        clip_a, clip_b = a.render(0, 2.0, (0, 40, 300, 140)), b.render(0, 2.0, (0, 40, 300, 140))
    assert abs(ra.width_px - rb.width_px) <= 1 and abs(ra.height_px - rb.height_px) <= 1
    assert abs(clip_a.width_px - clip_b.width_px) <= 1 and abs(clip_a.height_px - clip_b.height_px) <= 1
    assert clip_b.height_px == pytest.approx(200, abs=1)  # 100 pt * 2
    # Ta sama treść: większość pikseli biała i średnia różnica bardzo mała.
    ga, gb = _gray(ra.png), _gray(rb.png)
    width, height = min(ga.width, gb.width), min(ga.height, gb.height)
    box = (0, 0, width, height)
    assert ImageStat.Stat(ImageChops.difference(ga.crop(box), gb.crop(box))).mean[0] < 3.0


@pytest.mark.parametrize("backend", BACKENDS)
def test_crop_render_uses_selected_backend(backend: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PDF_RENDER_BACKEND", backend)
    png = _render_crop(_CropPayload(_pdf(1), 1, 40.0, 100.0, 144))
    image = Image.open(io.BytesIO(png))
    assert image.height == pytest.approx(200, abs=1) and image.width == pytest.approx(600, abs=1)
    with pytest.raises(ValueError, match="page_out_of_range"):
        _render_crop(_CropPayload(_pdf(1), 5, 0.0, 10.0, 72))


@pytest.mark.parametrize("backend", BACKENDS)
def test_invalid_pdf_raises(backend: str) -> None:
    with pytest.raises(Exception):  # noqa: B017 - typ wyjątku zależy od silnika; wywołujący łapie Exception
        with open_pdf(b"to nie jest pdf", backend) as document:
            _ = document.page_count
