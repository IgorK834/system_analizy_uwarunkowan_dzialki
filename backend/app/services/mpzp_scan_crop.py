"""Wycinek obrazu strony skanu z dowodem wartości dla recenzenta kolejki przeglądu (MP-08, decyzja pkt 28).

Wartość z indeksu niesie w ładunku ``evidence_region`` (strona i prostokąt w punktach PDF). Wycinek powstaje na
żądanie: dokument jest pobierany ponownie spod adresu wersji (ten sam bezpieczny klient co parser — allowlista
schematów, publiczne IP, limity), jego SHA-256 musi się zgadzać ze skrótem wersji (inny dokument = wersja nieaktualna,
HTTP 409), a rasteryzacja fragmentu strony działa w osobnym procesie z limitami (jak OCR). Obraz nie jest zapisywany.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Final

from app.modules.documents.infrastructure.worker import ProcessDocumentWorker, WorkerLimits

CROP_DPI: Final[int] = 150
CONTEXT_MARGIN_PT: Final[float] = 36.0  # pół cala kontekstu nad i pod wartością, pełna szerokość strony
MAX_CROP_HEIGHT_PT: Final[float] = 400.0


class CropError(RuntimeError):
    """Wycinka nie da się zbudować; ``status`` to kod HTTP dla API przeglądu."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class _CropPayload:
    pdf_bytes: bytes
    page_number: int
    top: float
    height: float
    dpi: int


def _render_crop(payload: _CropPayload) -> bytes:
    import fitz

    with fitz.open(stream=payload.pdf_bytes, filetype="pdf") as document:
        if not 1 <= payload.page_number <= document.page_count:
            raise ValueError("page_out_of_range")
        page = document[payload.page_number - 1]
        rect = page.rect
        top = max(rect.y0, payload.top)
        bottom = min(rect.y1, payload.top + payload.height)
        clip = fitz.Rect(rect.x0, top, rect.x1, bottom)
        scale = payload.dpi / 72.0
        return page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False).tobytes("png")


def crop_window(region: dict[str, Any]) -> tuple[int, float, float]:
    """Strona, górna krawędź i wysokość wycinka: pas pełnej szerokości wokół prostokąta wartości z marginesem."""
    try:
        page = int(region["page_number"])
        top = float(region["top"])
        height = float(region["height"])
    except (KeyError, TypeError, ValueError) as exc:
        raise CropError(422, "Wartość nie ma poprawnego obszaru dowodu (evidence_region).") from exc
    if page < 1 or height <= 0:
        raise CropError(422, "Obszar dowodu ma niepoprawną stronę albo wysokość.")
    start = max(0.0, top - CONTEXT_MARGIN_PT)
    return page, start, min(height + 2 * CONTEXT_MARGIN_PT, MAX_CROP_HEIGHT_PT)


async def evidence_crop_png(source: dict[str, Any] | None, *, fetch: Any = None, worker: ProcessDocumentWorker | None = None) -> bytes:
    """PNG pasa strony z wartością; ``source`` — wynik ``value_evidence_source`` repozytorium indeksu."""
    if source is None:
        raise CropError(404, "Nie ma takiej wartości w indeksie.")
    region = source["payload"].get("evidence_region")
    if source.get("extraction_method") != "ocr" or not region:
        raise CropError(404, "Wartość nie pochodzi ze skanu albo nie ma obszaru dowodu.")
    page, top, height = crop_window(region)
    if fetch is None:
        from app.services.mpzp_fetch import fetch_mpzp_document

        fetch = fetch_mpzp_document
    try:
        document = await fetch(source["document_url"])
    except Exception as exc:  # noqa: BLE001 - błąd pobrania dokumentu to odpowiedź 502, nie wyjątek API
        raise CropError(502, f"Nie udało się pobrać dokumentu wersji: {type(exc).__name__}.") from exc
    if hashlib.sha256(document.content).hexdigest() != source.get("document_sha256"):
        raise CropError(409, "Dokument pod adresem wersji zmienił się — wersja wymaga ponownego odczytu (recheck).")
    runner = worker or ProcessDocumentWorker(WorkerLimits())
    try:
        return await runner.run(_render_crop, _CropPayload(document.content, page, top, height, CROP_DPI))
    except ValueError as exc:
        raise CropError(422, "Strona obszaru dowodu nie istnieje w dokumencie.") from exc
