"""Wartości ze skanów: jakość strony i obszar dowodu na obrazie (MP-08; ``documents/domain/scan_evidence.py``).

Działa w obu trybach parsera, tylko dla ``extraction_method == "ocr"``. Nie zmienia wartości ani ich liczby:
dopisuje ``evidence_region`` (gdy słowa wartości da się wskazać jednoznacznie) i flagę jakości strony
(``ocr_page_weak`` / ``ocr_page_unreadable``), a każda wartość ze skanu ma ``manual_review_required`` (decyzja pkt 1).
"""

from __future__ import annotations

from typing import Final

from app.modules.documents.domain.scan_evidence import PageQuality, assess_page, region_for
from app.schemas.mpzp import EvidenceRegion, MpzpParameter, MpzpZoneResult
from app.services.mpzp_parser_extract import TextExtractionResult

FLAG_PAGE_WEAK: Final[str] = "ocr_page_weak"
FLAG_PAGE_UNREADABLE: Final[str] = "ocr_page_unreadable"


def page_qualities(extraction: TextExtractionResult) -> list[PageQuality]:
    if extraction.extraction_method != "ocr":
        return []
    return [
        assess_page(text, extraction.page_qualities[index] if index < len(extraction.page_qualities) else None)
        for index, text in enumerate(extraction.pages)
    ]


def _annotate(parameter: MpzpParameter, extraction: TextExtractionResult, qualities: list[PageQuality]) -> MpzpParameter:
    page = parameter.page_number
    if page is None or not 1 <= page <= len(extraction.pages):
        return parameter.model_copy(update={"manual_review_required": True})
    update: dict[str, object] = {"manual_review_required": True}
    label = qualities[page - 1].label if page - 1 < len(qualities) else None
    flag = {"weak": FLAG_PAGE_WEAK, "unreadable": FLAG_PAGE_UNREADABLE}.get(label or "")
    if flag and flag not in parameter.normalization_flags:
        update["normalization_flags"] = [*parameter.normalization_flags, flag]
    if extraction.ocr_dpi and page - 1 < len(extraction.blocks):
        region = region_for(
            page,
            extraction.pages[page - 1],
            extraction.blocks[page - 1],
            dpi=extraction.ocr_dpi,
            char_start=parameter.char_start,
            char_end=parameter.char_end,
            raw_value=parameter.raw_value,
        )
        if region is not None:
            update["evidence_region"] = EvidenceRegion(**region.as_dict())
    return parameter.model_copy(update=update)


def annotate_scan_evidence(
    zones: list[MpzpZoneResult], extraction: TextExtractionResult
) -> tuple[list[MpzpZoneResult], list[int]]:
    """Strefy z dopisanym obszarem dowodu i flagami jakości; zwraca też numery stron słabych i nieczytelnych."""
    qualities = page_qualities(extraction)
    if not qualities:
        return zones, []
    weak_pages = [index for index, quality in enumerate(qualities, start=1) if quality.label != "good"]
    annotated = [
        zone.model_copy(update={"parameters": [_annotate(p, extraction, qualities) for p in zone.parameters]})
        for zone in zones
    ]
    return annotated, weak_pages
