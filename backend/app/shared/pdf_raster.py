"""Rasteryzacja stron PDF za jednym adapterem z wymiennym silnikiem (AU-407, ADR-046).

Aplikacja rasteryzuje PDF w trzech miejscach (OCR skanów MPZP, wycinek dowodu dla recenzenta, render
strony przed georeferencją). Do tej pory robił to wyłącznie PyMuPDF (AGPL-3.0). Ten moduł zamyka
cały dostęp do biblioteki za interfejsem ``PdfRaster``; silnik wybiera zmienna ``PDF_RENDER_BACKEND``:

* ``pymupdf`` (domyślny) — PyMuPDF/``fitz``, licencja AGPL-3.0 albo komercyjna (Artifex);
* ``pdfium`` — ``pypdfium2`` (Apache-2.0 lub BSD-3-Clause; PDFium: BSD-3-Clause/Apache-2.0), zależność
  ``pdfplumber`` już obecna w ``requirements.lock``, więc bez nowej zależności.

Wybór silnika jest odczytywany w procesie potomnym z środowiska (workery dziedziczą je od rodzica), dlatego
nie wymaga przekazywania konfiguracji przez ładunek zadania. Wynik pomiarów obu silników i decyzja o
domyślnym silniku: ``docs/adr/ADR-046-licencja-pymupdf-agpl.md``.
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from typing import Any, Final, Protocol

BACKEND_ENV: Final[str] = "PDF_RENDER_BACKEND"
BACKENDS: Final[tuple[str, ...]] = ("pymupdf", "pdfium")
DEFAULT_BACKEND: Final[str] = "pymupdf"


class UnknownPdfBackendError(ValueError):
    """Nieznana wartość ``PDF_RENDER_BACKEND`` — błąd konfiguracji, nigdy ciche wycofanie."""


@dataclass(frozen=True)
class RenderedPage:
    png: bytes
    width_px: int
    height_px: int


class PdfRaster(Protocol):
    """Otwarty dokument PDF gotowy do rasteryzacji (menedżer kontekstu)."""

    page_count: int

    def page_size(self, index: int) -> tuple[float, float]:
        """Szerokość i wysokość strony (punkty PDF) po uwzględnieniu rotacji."""
        ...

    def render(
        self,
        index: int,
        scale: float,
        clip: tuple[float, float, float, float] | None = None,
    ) -> RenderedPage:
        """PNG strony (RGB, bez alfa); ``clip`` = (x0, y0, x1, y1) w punktach, y liczone od góry."""
        ...

    def __enter__(self) -> PdfRaster: ...

    def __exit__(self, *exc: object) -> None: ...


def selected_backend() -> str:
    name = (os.environ.get(BACKEND_ENV) or DEFAULT_BACKEND).strip().lower()
    if name not in BACKENDS:
        raise UnknownPdfBackendError(f"{BACKEND_ENV}={name!r}; dozwolone: {', '.join(BACKENDS)}.")
    return name


class _PyMuPdfRaster:
    def __init__(self, pdf_bytes: bytes) -> None:
        import fitz

        self._fitz = fitz
        self._doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        self.page_count = int(self._doc.page_count)

    def page_size(self, index: int) -> tuple[float, float]:
        rect = self._doc[index].rect
        return float(rect.width), float(rect.height)

    def render(self, index: int, scale: float, clip: tuple[float, float, float, float] | None = None) -> RenderedPage:
        fitz = self._fitz
        kwargs: dict[str, Any] = {"matrix": fitz.Matrix(scale, scale), "alpha": False}
        if clip is not None:
            kwargs["clip"] = fitz.Rect(*clip)
        pixmap = self._doc[index].get_pixmap(**kwargs)
        return RenderedPage(pixmap.tobytes("png"), int(pixmap.width), int(pixmap.height))

    def __enter__(self) -> _PyMuPdfRaster:
        return self

    def __exit__(self, *exc: object) -> None:
        self._doc.close()


class _PdfiumRaster:
    def __init__(self, pdf_bytes: bytes) -> None:
        import pypdfium2 as pdfium

        self._doc = pdfium.PdfDocument(pdf_bytes)
        self.page_count = len(self._doc)

    def page_size(self, index: int) -> tuple[float, float]:
        page = self._doc[index]
        try:
            width, height = page.get_size()  # po rotacji, w punktach
        finally:
            page.close()
        return float(width), float(height)

    def render(self, index: int, scale: float, clip: tuple[float, float, float, float] | None = None) -> RenderedPage:
        page = self._doc[index]
        try:
            width, height = page.get_size()
            crop = (0.0, 0.0, 0.0, 0.0)
            if clip is not None:
                x0, y0, x1, y1 = clip
                # pypdfium2: (lewo, dół, prawo, góra) = ILE odciąć z każdej strony, w punktach.
                crop = (max(0.0, x0), max(0.0, height - y1), max(0.0, width - x1), max(0.0, y0))
            image = page.render(scale=scale, crop=crop, may_draw_forms=False).to_pil().convert("RGB")
        finally:
            page.close()
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return RenderedPage(buffer.getvalue(), image.width, image.height)

    def __enter__(self) -> _PdfiumRaster:
        return self

    def __exit__(self, *exc: object) -> None:
        self._doc.close()


def open_pdf(pdf_bytes: bytes, backend: str | None = None) -> PdfRaster:
    """Otwiera dokument wybranym silnikiem (domyślnie z ``PDF_RENDER_BACKEND``)."""
    name = backend or selected_backend()
    if name == "pymupdf":
        return _PyMuPdfRaster(pdf_bytes)
    if name == "pdfium":
        return _PdfiumRaster(pdf_bytes)
    raise UnknownPdfBackendError(f"Nieznany silnik PDF {name!r}.")
