"""Zamrożone źródło dokumentów dla testów indeksu aktów MPZP (MP-06): fetcher bez sieci i ekstrakcja z ``mpzp_live``.

``FrozenSource`` zastępuje ``fetch_mpzp_document`` (bajty dokumentu = zserializowane strony, więc skrót SHA-256 jest
prawdziwy i zmienia się z tekstem) oraz ``extract_document_text`` parsera (strony odczytywane z bajtów dokumentu).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import patch

from app.schemas.source import SourceMetadata
from app.services.mpzp_fetch import DocumentBlob, MpzpDocumentFetchError
from app.services.mpzp_parser_extract import ExtractedTable, TextExtractionResult

LIVE_DIR = Path(__file__).resolve().parent / "fixtures" / "mpzp_live"


def load_pages(slug: str) -> list[str]:
    return json.loads((LIVE_DIR / slug / "pages.json").read_text("utf-8"))["pages"]


def load_source(slug: str) -> dict[str, Any]:
    return json.loads((LIVE_DIR / slug / "source.json").read_text("utf-8"))


def blob_for(slug: str, pages: list[str]) -> DocumentBlob:
    source = load_source(slug)
    return DocumentBlob(
        content=json.dumps({"slug": slug, "pages": pages}, ensure_ascii=False).encode("utf-8"),
        media_type=source["media_type"],
        filename=source["filename"],
        source_metadata=SourceMetadata(
            source_name="MPZP_BIP",
            source_url=source["url"],
            confidence=0.9,
            manual_review_required=bool(source["needs_ocr"]),
        ),
    )


async def extract_from_blob(document: DocumentBlob, *_args: object, **_kwargs: object) -> TextExtractionResult:
    payload = json.loads(document.content)
    slug, pages = payload["slug"], payload["pages"]
    source = load_source(slug)
    tables_path = LIVE_DIR / slug / "tables.json"
    tables = [ExtractedTable(**item) for item in json.loads(tables_path.read_text("utf-8"))] if tables_path.exists() else []
    needs_ocr = bool(source["needs_ocr"])
    return TextExtractionResult(
        pages=pages,
        tables=tables,
        page_qualities=[float(source["quality_score"])] * len(pages),
        blocks=[[] for _ in pages],
        quality_score=float(source["quality_score"]),
        needs_ocr=needs_ocr,
        ocr_used=bool(source.get("ocr_used", False)),
        extraction_method=source.get("extraction_method", "pdf_text"),
        ocr_engine_version=source.get("ocr_engine_version"),
        manual_review_required=bool(source.get("manual_review_required", needs_ocr)),
        warnings=["Dokument wymaga OCR, ale OCR nie został użyty; tekst stron jest pusty."] if needs_ocr else [],
    )


class FrozenSource:
    """Adres → (slug, strony); ``edit`` symuluje zmianę dokumentu źródłowego (nowy skrót)."""

    def __init__(self) -> None:
        self._documents: dict[str, tuple[str, list[str]]] = {}
        self.fetches: list[str] = []

    def register(self, url: str, slug: str, *, edit: Callable[[list[str]], list[str]] | None = None) -> None:
        pages = load_pages(slug)
        self._documents[url] = (slug, edit(pages) if edit else pages)

    async def fetch(self, url: str) -> DocumentBlob:
        self.fetches.append(url)
        if url not in self._documents:
            raise MpzpDocumentFetchError("brak dokumentu w zamrożonym źródle")
        slug, pages = self._documents[url]
        return blob_for(slug, pages)


@contextmanager
def frozen_extraction() -> Iterator[None]:
    # Teksty uchwał zmieniających (MP-18) czyta ``mpzp_index_amendments`` tą samą funkcją.
    with patch("app.services.mpzp_parser.extract_document_text", new=extract_from_blob), patch(
        "app.services.mpzp_index_amendments.extract_document_text", new=extract_from_blob
    ):
        yield
