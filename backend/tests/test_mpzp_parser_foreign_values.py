"""Cudze wartości w trybie ``legacy`` (mpzp-parser/3.10-det). Zdania i symbole napisane na potrzeby testu.

Przyczyna: znacznika tiretu ``᠆`` silnik ilości nie uznawał za pozycję listy, więc trzy pozycje z różnymi
listami stref były jednym zapisem; przedział przełamany po łączniku (``1PU-`` / ``6PU``) nie był przedziałem.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.source import SourceMetadata
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_parser_extract import TextExtractionResult

_PLOT_SIZES = [
    """§ 12. Parametry działek uzyskiwanych w wyniku scalenia i podziału:
a) minimalna szerokość frontu działki: 10 m,
b) minimalna powierzchnia działki:
᠆ 15 m2 dla terenów oznaczonych symbolami 1KS-5KS, 1E-8E,
᠆ 400 m2 dla terenów oznaczonych symbolami 1MN-30MN, 1U-32U,
᠆ 1000 m2 dla terenów oznaczonych symbolami 1MW-9MW, 1PU-
6PU.
""",
]


def _extraction(pages: list[str]) -> TextExtractionResult:
    return TextExtractionResult(
        pages=pages, tables=[], page_qualities=[1.0] * len(pages), blocks=[[] for _ in pages], quality_score=1.0,
        needs_ocr=False, ocr_used=False, extraction_method="pdf_text", ocr_engine_version=None,
        manual_review_required=False, warnings=[],
    )


def _values(pages: list[str], symbol: str, name: str, mode: str) -> set[float]:
    blob = DocumentBlob(
        content=b"%PDF-fixture", media_type="application/pdf", filename="x.pdf",
        source_metadata=SourceMetadata(
            source_name="MPZP_BIP", source_url="https://bip.example.test/x.pdf", confidence=0.9,
            manual_review_required=False,
        ),
    )
    with patch("app.services.mpzp_parser.extract_document_text", AsyncMock(return_value=_extraction(pages))):
        result = asyncio.run(parse_mpzp_document(blob, [symbol], scope_mode=mode))
    return {p.normalized_value for zone in result.zones for p in zone.parameters if p.name == name}


@pytest.mark.parametrize(
    ("symbol", "value"), [("2KS", 15.0), ("7E", 15.0), ("12MN", 400.0), ("2MW", 1000.0), ("3PU", 1000.0)]
)
def test_each_zone_gets_only_its_own_plot_size(symbol: str, value: float) -> None:
    assert _values(_PLOT_SIZES, symbol, "min_plot_area_m2", "legacy") == {value}

