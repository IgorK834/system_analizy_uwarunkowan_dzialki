"""Dalsze części sekcji strefy w trybie ``legacy`` (mpzp-parser/3.8-det).

Tryb dotychczasowy bierze tylko segmenty, które wymieniają symbol strefy, więc gubił kolejne strony tego samego
paragrafu (``§ 22. Dla terenów 1U – 32U ustala się:`` i punkty na następnych stronach). Moduł dołącza dalsze
segmenty, gdy spełnione są jednocześnie:

* tryb ``legacy`` sam wybrał segment z początkiem sekcji strefy (blok ``zone_section`` z ``zone_scope``);
* kolejny segment nie zaczyna nowego paragrafu (``§``), czyli jest dalszym ciągiem poprzedniego;
* dołączany jest wyłącznie tekst leżący w tym bloku;
* dołączany tekst leży za własnym adresem strefy i przed adresem czegokolwiek innego (``domain/continuation_scope``).

Przy niepewnym zakresie (ostrzeżenie dopasowania symbolu, niska pewność, symbole różniące się tylko wielkością
liter) nic nie jest dołączane: wartość innej strefy
jest gorsza niż brak wartości.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Final

from app.modules.documents.domain.document_tree import DocumentTree
from app.modules.planning.domain.continuation_scope import own_continuation
from app.modules.planning.domain.zone_blocks import ZoneBlock
from app.modules.planning.domain.zone_scope import ScopeResolution, resolve_zone_scope
from app.services.mpzp_parser_extract import TextExtractionResult
from app.services.mpzp_parser_segment import DocumentSegment, ZoneSectionResult
from app.services.mpzp_parser_structure import build_tree_from_extraction, structure_view
from app.shared.zone_symbol import ZoneSymbolDictionary

_STARTS_PARAGRAPH: Final[re.Pattern[str]] = re.compile(r"§\s*\d")
_MIN_SCOPE_CONFIDENCE: Final[float] = 0.6

_Span = tuple[int, int, int]  # (strona, początek, koniec) w surowym tekście strony


def _segment_spans(pages: list[str], segments: list[DocumentSegment]) -> dict[str, _Span]:
    """Położenie każdego segmentu akapitowego w surowym tekście jego strony (segmenty idą w kolejności)."""
    spans: dict[str, _Span] = {}
    cursor: dict[int, int] = {}
    for segment in segments:
        if segment.source != "paragraph" or segment.page_number is None:
            continue
        start = pages[segment.page_number - 1].find(segment.text, cursor.get(segment.page_number, 0))
        if start < 0:
            continue
        cursor[segment.page_number] = start + len(segment.text)
        spans[segment.segment_id] = (segment.page_number, start, start + len(segment.text))
    return spans


def _anchor_block(resolution: ScopeResolution, symbol: str) -> ZoneBlock | None:
    """Pierwszy pewny blok sekcji strefy; ``None`` przy każdej wątpliwości."""
    if resolution.warnings_for(symbol):
        return None
    blocks = [block for block in resolution.blocks_for(symbol) if block.scope_kind == "zone_section"]
    if not blocks:
        return None
    block = blocks[0]
    if block.warnings or block.scope_confidence < _MIN_SCOPE_CONFIDENCE:
        return None
    return block


def _clipped(span: _Span, block_spans: list[_Span], pages: list[str]) -> str:
    """Część segmentu leżąca w bloku (bez nagłówków stron i tekstu za końcem sekcji)."""
    page, start, end = span
    parts = [
        pages[page - 1][max(start, low) : min(end, high)]
        for block_page, low, high in block_spans
        if block_page == page and low < end and high > start
    ]
    return "\n".join(part.strip() for part in parts if part.strip())


def _continuation(
    symbol: str,
    known: frozenset[str],
    block: ZoneBlock,
    tree: DocumentTree,
    pages: list[str],
    paragraphs: list[DocumentSegment],
    spans: dict[str, _Span],
    selected: set[str],
) -> tuple[str | None, list[DocumentSegment]]:
    """``(segment z początkiem sekcji, jego dalsze części)`` w kolejności dokumentu."""
    block_spans = [span for low, high in block.segments for span in tree.document.raw_spans(low, high)]
    if not block_spans:
        return None, []
    first_page, first_start, _ = block_spans[0]
    for index, segment in enumerate(paragraphs):
        span = spans.get(segment.segment_id)
        if span is None or segment.segment_id not in selected:
            continue
        if span[0] == first_page and span[1] <= first_start < span[2]:
            break
    else:
        return None, []
    before = pages[first_page - 1][first_start : spans[segment.segment_id][2]]
    chain: list[DocumentSegment] = []
    for following in paragraphs[index + 1 :]:
        span = spans.get(following.segment_id)
        if span is None or _STARTS_PARAGRAPH.match(following.text):
            break
        text = _clipped(span, block_spans, pages)
        if not text:
            break
        if following.segment_id in selected:
            chain.append(following)  # segment już wybrany zostaje cały, jak dotąd
        else:
            own = own_continuation(before, text, symbol, known)
            if own:
                chain.append(replace(following, text=own))
            if own != text:
                break
        before = f"{before}\n{text}"
    return segment.segment_id, chain


def _case_ambiguous(symbol: str, known: frozenset[str]) -> bool:
    """Czy plan ma osobne strefy różniące się tylko wielkością liter (``1MNu`` i ``1MNU``).

    Wybór segmentów nie rozróżnia wielkości liter, więc dalsza część mogłaby należeć do tej drugiej strefy.
    """
    letters = re.sub(r"[\d.]", "", symbol)
    return any(
        other != letters and other.casefold() == letters.casefold()
        for other in (re.sub(r"[\d.]", "", item) for item in known)
    )


def add_continuations(
    extraction: TextExtractionResult,
    segments: list[DocumentSegment],
    results: list[ZoneSectionResult],
) -> list[tuple[ZoneSectionResult, list[DocumentSegment]]]:
    """Dla każdej strefy: kandydaci razem z dalszymi częściami sekcji i segmenty, z których czytać ich tekst."""
    unchanged = [(result, segments) for result in results]
    if not any(result.candidates for result in results):
        return unchanged
    tree = build_tree_from_extraction(extraction)
    resolution = resolve_zone_scope(
        structure_view(tree),
        [result.zone_symbol for result in results],
        ocr_confusions=extraction.extraction_method == "ocr" or extraction.ocr_used,
    )
    paragraphs = [segment for segment in segments if segment.source == "paragraph"]
    spans = _segment_spans(extraction.pages, segments)
    known = frozenset(ZoneSymbolDictionary.from_text("\n".join(segment.text for segment in segments)).zone_symbols)
    extended: list[tuple[ZoneSectionResult, list[DocumentSegment]]] = []
    for result in results:
        block = None if _case_ambiguous(result.zone_symbol, known) else _anchor_block(resolution, result.zone_symbol)
        selected = {candidate.segment_id for candidate in result.candidates}
        anchor_id, chain = (
            _continuation(result.zone_symbol, known, block, tree, extraction.pages, paragraphs, spans, selected)
            if block is not None
            else (None, [])
        )
        if all(segment.segment_id in selected for segment in chain):
            extended.append((result, segments))
            continue
        anchor = next(c for c in result.candidates if c.segment_id == anchor_id)
        by_id = {candidate.segment_id: candidate for candidate in result.candidates}
        # Dalsze części stoją zaraz za początkiem sekcji, żeby punkty zachowały nagłówek (i jego listę stref).
        continued = [
            by_id.get(segment.segment_id)
            or replace(anchor, segment_id=segment.segment_id, page_number=segment.page_number)
            for segment in chain
        ]
        moved = {segment.segment_id for segment in chain}
        candidates = []
        for candidate in result.candidates:
            if candidate.segment_id in moved:
                continue
            candidates.append(candidate)
            if candidate.segment_id == anchor_id:
                candidates.extend(continued)
        replaced = {segment.segment_id: segment for segment in chain}
        extended.append(
            (
                replace(result, candidates=candidates),
                [replaced.get(segment.segment_id, segment) for segment in segments],
            )
        )
    return extended
