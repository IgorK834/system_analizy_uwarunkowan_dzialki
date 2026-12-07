"""Skany (MP-08 po decyzji pkt 28): jakość strony, obszar dowodu na obrazie, przepływ w parserze."""

from __future__ import annotations

import asyncio

import pytest

from app.modules.documents.domain.scan_evidence import assess_page, region_for
from app.schemas.source import SourceMetadata
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_parser_extract import OcrExtractionResult, OcrPageResult

DPI = 144  # skala 2: piksele / 2 = punkty PDF


def _blocks(words: list[str], *, top: int = 100, confidence: float = 0.95) -> list[dict]:
    blocks, left = [], 50
    for word in words:
        width = 12 * len(word)
        blocks.append({"text": word, "left": left, "top": top, "width": width, "height": 20, "confidence": confidence})
        left += width + 10
    return blocks


def _minimal_pdf() -> bytes:
    """Jedna pusta strona bez warstwy tekstu — parser uzna ją za skan i wywoła OCR."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def test_page_quality_labels() -> None:
    good = " ".join(["ustala", "się", "maksymalną", "wysokość", "zabudowy", "12", "m"] * 4)
    assert assess_page(good, 0.93).label == "good"
    garbled = " ".join(["ustlw", "s1ę", "mksymlną", "w0s0k", "zbdwy", "l2", "rn", "~~~"] * 4)
    weak = assess_page(garbled, 0.9)
    assert weak.label in {"weak", "unreadable"} and weak.garbage_token_share >= 0.25
    assert assess_page("krótko", 0.99).label == "unreadable"  # za mało tokenów
    assert assess_page("", None).tokens == 0


def test_region_from_the_character_span_maps_to_ocr_words() -> None:
    words = ["wysokość", "zabudowy", "12", "m", "dach", "płaski"]
    text = " ".join(words)
    start = text.index("12")
    region = region_for(3, text, _blocks(words), dpi=DPI, char_start=start, char_end=start + 4, raw_value="12 m")
    assert region is not None and region.method == "char_span" and region.page_number == 3
    # słowa „12” i „m”: lewy brzeg 12. pikseli dalej niż po dwóch pierwszych słowach, w punktach = piksele / 2
    first_left = 50 + 12 * 8 + 10 + 12 * 8 + 10
    assert region.left == pytest.approx(first_left / 2 - 4)
    assert region.top == pytest.approx(100 / 2 - 4) and region.height == pytest.approx(20 / 2 + 8)


def test_region_by_tokens_only_when_unambiguous() -> None:
    words = ["12", "m", "oraz", "12", "m"]
    assert region_for(1, "inny tekst", _blocks(words), dpi=DPI, char_start=None, char_end=None, raw_value="12 m") is None
    words = ["wysokość", "9,5", "m"]
    region = region_for(1, "inny tekst", _blocks(words), dpi=DPI, char_start=None, char_end=None, raw_value="9,5 m")
    assert region is not None and region.method == "token_match"
    assert region_for(1, "x", [], dpi=DPI, char_start=0, char_end=1, raw_value="x") is None


class FakeOcr:
    def __init__(self, words: list[str], confidence: float) -> None:
        self.words, self.confidence = words, confidence

    async def extract_text_from_scan(self, pdf_bytes: bytes) -> OcrExtractionResult:
        page = OcrPageResult(1, " ".join(self.words), self.confidence, _blocks(self.words, confidence=self.confidence))
        return OcrExtractionResult(pages=[page], engine_version="fake", quality_score=self.confidence, dpi=DPI)


SCAN_WORDS = (
    "§ 5. Dla terenu oznaczonego symbolem 1MN ustala się: 1) maksymalna wysokość zabudowy: 12 m; "
    "2) maksymalna powierzchnia zabudowy: 30%; 3) minimalna powierzchnia biologicznie czynna: 50%; "
    "4) dachy strome o kącie nachylenia od 30° do 45°."
).split()


@pytest.mark.parametrize("mode", ["legacy", "v3"])
def test_scan_values_get_an_image_region_and_always_need_review(mode: str) -> None:
    blob = DocumentBlob(_minimal_pdf(), "application/pdf", "scan.pdf", SourceMetadata.model_construct(source_id="t", name="t"))
    result = asyncio.run(parse_mpzp_document(blob, ["1MN"], ocr_provider=FakeOcr(SCAN_WORDS, 0.95), mode=mode))
    assert result.document_audit is not None and result.document_audit.extraction_method == "ocr"
    assert result.document_audit.pages[0].quality_label == "good"
    numeric = [p for p in result.zones[0].parameters if not isinstance(p.normalized_value, str)]
    height = next(p for p in numeric if p.name == "max_building_height_m")
    assert height.normalized_value == 12.0 and height.manual_review_required
    assert height.evidence_region is not None and height.evidence_region.page_number == 1
    assert all(p.manual_review_required for p in numeric)
    assert "evidence_region" in height.model_dump()


def test_weak_scan_page_flags_values_and_warns() -> None:
    blob = DocumentBlob(_minimal_pdf(), "application/pdf", "scan.pdf", SourceMetadata.model_construct(source_id="t", name="t"))
    result = asyncio.run(parse_mpzp_document(blob, ["1MN"], ocr_provider=FakeOcr(SCAN_WORDS, 0.55), mode="v3"))
    assert result.document_audit.pages[0].quality_label == "weak"
    assert any(w.code == "OCR_PAGE_WEAK" for w in result.warnings)
    numeric = [p for p in result.zones[0].parameters if not isinstance(p.normalized_value, str)]
    assert numeric and all("ocr_page_weak" in p.normalization_flags for p in numeric)


def test_text_pdf_values_have_no_region_field_in_json() -> None:
    from pathlib import Path

    content = (Path(__file__).parent / "fixtures" / "mpzp_tables" / "zone_columns.pdf").read_bytes()
    blob = DocumentBlob(content, "application/pdf", "t.pdf", SourceMetadata.model_construct(source_id="t", name="t"))
    result = asyncio.run(parse_mpzp_document(blob, ["1MW"], mode="v3"))
    assert all("evidence_region" not in p.model_dump() for zone in result.zones for p in zone.parameters)
