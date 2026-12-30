"""Segmentacja dokumentu MPZP i lokalizacja sekcji stref planistycznych.

Moduł implementuje stub ``segment_document`` z ``mpzp_parser.py`` i stanowi
etap 3 pipeline'u: ``classify_document → extract_text → segment_document →
extract_parameters → validate_result``. Reguły zostały zweryfikowane na realnej
uchwale MPZP z Bielska-Białej zapisanej w ``tests/fixtures/mpzp_documents/``.

Wzorce regex mają jawne poziomy confidence i są sprawdzane od najbardziej
wiarygodnego. Kandydaci są następnie deterministycznie rankingowani, nigdy
wybierani losowo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Final, Literal

from app.modules.planning.domain.reference_mentions import mention_role
from app.services.mpzp_parser_extract import TextExtractionResult
from app.shared.zone_symbol import (
    ZoneSymbolDictionary,
    find_zone_symbol_range_mentions,
    case_matters,
    is_one_letter_symbol,
    is_tail_of_spaced_symbol,
    one_letter_role,
    same_case_if_required,
    zone_symbol_text_pattern,
)

_MULTI_CANDIDATE_CONFIDENCE_PENALTY: Final[float] = 0.7

# Pierwszy wzorzec pochodzi z realnej uchwały Bielska-Białej. Pozostałe
# zabezpieczają warianty językowe spotykane w polskich dokumentach planistycznych.
_ZONE_REFERENCE_PATTERNS: Final[tuple[tuple[str, float], ...]] = (
    (r"oznaczon\w*\s+symbolem\s+{symbol}", 0.9),
    (r"\bteren\w*\s+{symbol}", 0.75),
    (r"\bsymbol\w*\s+{symbol}", 0.7),
    (r"\bjednostka\s+planistyczna\s+{symbol}", 0.65),
    (r"\bobszar\s+oznaczon\w*\s+{symbol}", 0.6),
    (r"{symbol}", 0.5),
)
# Symbol wymieniony tylko jako element zakresu (``symbolami 1KDZ-11KDZ``): sekcja dotyczy całego zakresu,
# więc pewność jest niższa niż przy symbolu wymienionym wprost, ale wyższa niż przy dowolnej wzmiance.
_RANGE_REFERENCE_CONFIDENCE: Final[float] = 0.55
_RANGE_REFERENCE_PATTERN: Final[str] = "zakres symboli"
# Symbol strefy jest całym tokenem (``MN`` nie dopasuje ``MN.1``, ``U`` nie dopasuje
# ``MW/U``) i jest dopasowywany tolerancyjnie na odstępy (``146 MN`` = ``146MN``).
# Reguły tokenu i odstępów mieszkają w ``app.shared.zone_symbol`` (PV3-04).


def symbol_token_pattern(zone_symbol: str) -> str:
    """Wzorzec symbolu strefy: cały token, tolerancyjny na odstępy (bez podciągów).

    Ogon symbolu ze spacją (``MN`` w ``146 MN``) odfiltrowuje ``_search_reference``
    (``is_tail_of_spaced_symbol``); wzorzec sam tego nie wyraża, bo regex nie ma
    zmiennej długości lookbehind.
    """
    return zone_symbol_text_pattern(zone_symbol)


_CHAPTER_HEADING_PATTERN: Final[re.Pattern[str]] = re.compile(r"Rozdział\s+\d+\.[^\n]*")
_PARAGRAPH_MARKER_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"§\s*\d+[a-zA-Ząśźżółęćń]*\."
)
_SOURCE_EXCERPT_MAX_CHARS: Final[int] = 200
_SOURCE_EXCERPT_LEFT_CONTEXT_CHARS: Final[int] = 80


@dataclass(frozen=True)
class DocumentSegment:
    """Fragment dokumentu ze stroną i kontekstem, jeszcze bez przypisania strefy."""

    segment_id: str
    text: str
    page_number: int | None
    heading: str | None
    source: Literal["paragraph", "table"]


@dataclass(frozen=True)
class ZoneSectionCandidate:
    """Jeden dopasowany segment wraz ze śladem wzorca i poziomem pewności."""

    zone_symbol: str
    segment_id: str
    source_text: str
    page_number: int | None
    confidence: float
    match_pattern: str


@dataclass(frozen=True)
class ZoneSectionResult:
    """Ranking lokalizacji sekcji jednej żądanej strefy planistycznej.

    Brak kandydata oraz wiele kandydatów wymagają ręcznej weryfikacji. Lista
    ``candidates`` jest zawsze deterministycznym rankingiem malejącym po
    confidence.
    """

    zone_symbol: str
    candidates: list[ZoneSectionCandidate] = field(default_factory=list)
    manual_review_required: bool = False
    warnings: list[str] = field(default_factory=list)


def segment_at(segments: list[DocumentSegment], position: int | None) -> DocumentSegment | None:
    """Segment zawierający ``position`` w tekście sklejonym z ``segments`` (rozdzielonych znakiem nowej linii)."""
    if position is None:
        return None
    start = 0
    for segment in segments:
        if start <= position <= start + len(segment.text):
            return segment
        start += len(segment.text) + 1
    return None


_STARTS_PARAGRAPH: Final[re.Pattern[str]] = re.compile(r"§\s*\d")
# Nagłówek § w środku segmentu (``§ 7 1. Dla terenu …``), a nie przełamane w wierszu odwołanie (``§ 15 pkt 5``).
_SECTION_HEADING: Final[re.Pattern[str]] = re.compile(
    r"^[ \t]*§\s*\d+\w*\.?(?=\s+(?:\d+\.\s|[A-ZĄĆĘŁŃÓŚŹŻ]))", re.MULTILINE
)


def reading_segments(segments: list[DocumentSegment], selected: set[str]) -> list[DocumentSegment]:
    """Segmenty do odczytu wartości strefy, w kolejności dokumentu: wybrane i poprzedzające je części tego samego §.

    Części niewybrane są tylko kontekstem: bez nich punkty listy z następnej strony trafiałyby pod nagłówek innej
    strefy (albo pod żaden). Wartości bierze się wyłącznie z segmentów wybranych.
    """
    read: list[DocumentSegment] = []
    context: list[DocumentSegment] = []
    for segment in segments:
        if segment.source != "paragraph":
            if segment.segment_id in selected:
                read.append(segment)
            continue
        if _STARTS_PARAGRAPH.match(segment.text):
            context = []
        context.append(segment)
        if segment.segment_id in selected:
            read.extend(context)
            context = []
    return read


def without_reference_sections(
    segments: list[DocumentSegment], zone_symbol: str
) -> tuple[list[DocumentSegment], set[str]]:
    """``(segmenty bez §, które wymieniają strefę tylko jako punkt odniesienia, segmenty z § niepewnym)``.

    Rozstrzyga cały § (``domain/reference_mentions``), także ciągnący się przez kilka stron: następna strona
    paragrafu z adresem strefy zostaje jej przepisem, a dwa paragrafy z jednej strony są oceniane osobno.
    """
    offsets: dict[str, int] = {}
    parts: list[str] = []
    boundaries: set[int] = {0}
    cursor = 0
    for segment in segments:
        if segment.source != "paragraph":
            continue
        offsets[segment.segment_id] = cursor
        if _STARTS_PARAGRAPH.match(segment.text):
            boundaries.add(cursor)
        boundaries.update(cursor + match.start() for match in _SECTION_HEADING.finditer(segment.text))
        parts.append(segment.text)
        cursor += len(segment.text) + 1
    text = "\n".join(parts)
    edges = sorted(boundaries) + [len(text)]
    units = [(low, high, mention_role(text[low:high], zone_symbol)) for low, high in zip(edges, edges[1:])]

    kept: list[DocumentSegment] = []
    doubtful: set[str] = set()
    for segment in segments:
        if segment.segment_id not in offsets:
            role = mention_role(segment.text, zone_symbol)
            pieces = [segment.text] if role != "reference" else []
            roles = {role}
        else:
            start = offsets[segment.segment_id]
            end = start + len(segment.text)
            inside = [(max(low, start), min(high, end), role) for low, high, role in units if low < end and high > start]
            pieces = [text[low:high].strip() for low, high, role in inside if role != "reference"]
            roles = {role for _low, _high, role in inside}
        if "doubt" in roles:
            doubtful.add(segment.segment_id)
        if "reference" not in roles:
            kept.append(segment)
        elif joined := "\n".join(piece for piece in pieces if piece):
            kept.append(replace(segment, text=joined))
    return kept, doubtful


def segment_document(text_result: TextExtractionResult) -> list[DocumentSegment]:
    """Dzieli strony na paragrafy i wiersze tabel, zachowując nagłówki i strony.

    Markery ``§ N.`` rozpoczynają segmenty paragrafowe. Tekst przed pierwszym
    markerem na stronie również jest zachowywany. Nagłówek ``Rozdział N.``
    obowiązuje kolejne segmenty, także na następnych stronach. Każdy wiersz
    każdej ``ExtractedTable`` staje się osobnym segmentem tabelarycznym.
    """
    segments: list[DocumentSegment] = []
    current_heading: str | None = None
    running_index = 0

    def append_segment(
        text: str,
        page_number: int | None,
        heading: str | None,
        source: Literal["paragraph", "table"],
    ) -> None:
        nonlocal running_index
        stripped = text.strip()
        if not stripped and source == "paragraph":
            return
        segments.append(
            DocumentSegment(
                segment_id=f"seg-{running_index:04d}",
                text=stripped,
                page_number=page_number,
                heading=heading,
                source=source,
            )
        )
        running_index += 1

    for page_number, page_text in enumerate(text_result.pages, start=1):
        chapter_matches = list(_CHAPTER_HEADING_PATTERN.finditer(page_text))
        paragraph_matches = list(_PARAGRAPH_MARKER_PATTERN.finditer(page_text))

        if not paragraph_matches:
            page_heading = (
                chapter_matches[-1].group(0).strip()
                if chapter_matches
                else current_heading
            )
            append_segment(page_text, page_number, page_heading, "paragraph")
        else:
            first_paragraph_start = paragraph_matches[0].start()
            if first_paragraph_start > 0:
                preamble_heading = _heading_at_offset(
                    chapter_matches,
                    first_paragraph_start,
                    current_heading,
                )
                append_segment(
                    page_text[:first_paragraph_start],
                    page_number,
                    preamble_heading,
                    "paragraph",
                )

            for index, paragraph_match in enumerate(paragraph_matches):
                end = (
                    paragraph_matches[index + 1].start()
                    if index + 1 < len(paragraph_matches)
                    else len(page_text)
                )
                heading = _heading_at_offset(
                    chapter_matches,
                    paragraph_match.start(),
                    current_heading,
                )
                append_segment(
                    page_text[paragraph_match.start() : end],
                    page_number,
                    heading,
                    "paragraph",
                )

        if chapter_matches:
            current_heading = chapter_matches[-1].group(0).strip()

    for table in text_result.tables:
        for row in table.rows:
            row_text = " ".join(cell for cell in row if cell)
            append_segment(row_text, table.page_number, None, "table")

    return segments


def _heading_at_offset(
    matches: list[re.Match[str]],
    offset: int,
    fallback: str | None,
) -> str | None:
    heading = fallback
    for match in matches:
        if match.start() >= offset:
            break
        heading = match.group(0).strip()
    return heading


def find_zone_sections(
    segments: list[DocumentSegment],
    zone_symbols: list[str],
) -> list[ZoneSectionResult]:
    """Lokalizuje i rankinguje wszystkie sekcje dla każdego symbolu strefy.

    Na segment przypada najwyżej jeden kandydat: pierwszy dopasowany wzorzec,
    czyli wzorzec o najwyższym confidence. Wieloznaczność obniża confidence
    całego rankingu o 30%, a brak wyniku nigdy nie jest cichym sukcesem.
    """
    results: list[ZoneSectionResult] = []
    for zone_symbol in zone_symbols:
        candidates = _find_candidates_for_symbol(segments, zone_symbol)
        warnings: list[str] = []
        manual_review_required = False

        if not candidates:
            manual_review_required = True
            warnings.append(
                "ZONE_SECTION_NOT_FOUND: nie znaleziono sekcji dokumentu dla "
                f"strefy {zone_symbol}."
            )
            if case_matters(zone_symbol):
                warnings.append(
                    f"ZONE_SYMBOL_AMBIGUOUS: dokument ma symbole różniące się tylko wielkością liter, a strefy "
                    f"{zone_symbol} w tej postaci nie zawiera; nie wybrano żadnej z podobnych."
                )
        elif len(candidates) > 1:
            # Kara dotyczy całego rankingu, bo sama wieloznaczność osłabia każdy
            # wybór i jednocześnie nie może zepsuć kolejności kandydatów.
            candidates = [
                replace(
                    candidate,
                    confidence=(
                        candidate.confidence * _MULTI_CANDIDATE_CONFIDENCE_PENALTY
                    ),
                )
                for candidate in candidates
            ]
            manual_review_required = True
            warnings.append(
                "ZONE_SECTION_AMBIGUOUS: znaleziono wiele kandydackich sekcji "
                f"dla strefy {zone_symbol} ({len(candidates)})."
            )

        results.append(
            ZoneSectionResult(
                zone_symbol=zone_symbol,
                candidates=candidates,
                manual_review_required=manual_review_required,
                warnings=warnings,
            )
        )
    return results


def discover_zone_symbols(segments: list[DocumentSegment]) -> list[str]:
    """Odkrywa symbole stref z dokumentu przez słownik symboli aktu (MP-04), bez podpowiedzi z mapy.

    Kandydaci to symbole wymienione po „symbolem/symbolami”, „oznaczone” i „teren/terenie/terenach”
    (także z rozwiniętych zakresów ``1KDZ-11KDZ``); słowa pospolite, liczby, rzymskie numery i symbole
    obiektów (zabytki) są odrzucane, a hasło rodziny z legendy (``MN``) nie jest osobną strefą, gdy dokument
    ma symbole z numerem (``A1MN``). Wynik pozostaje kandydatem do ręcznej weryfikacji w fasadzie parsera.
    """
    text = "\n".join(segment.text for segment in segments)
    return list(ZoneSymbolDictionary.from_text(text).zone_symbols)


def _find_candidates_for_symbol(
    segments: list[DocumentSegment],
    zone_symbol: str,
) -> list[ZoneSectionCandidate]:
    if not zone_symbol:
        return []

    symbol_pattern = f"(?P<zone_symbol>{symbol_token_pattern(zone_symbol)})"
    candidates: list[ZoneSectionCandidate] = []
    for segment in segments:
        for pattern_template, confidence in _ZONE_REFERENCE_PATTERNS:
            pattern = pattern_template.replace("{symbol}", symbol_pattern)
            match = _search_reference(pattern, segment.text, zone_symbol, table_row=segment.source == "table")
            if match is None:
                continue
            candidates.append(
                ZoneSectionCandidate(
                    zone_symbol=zone_symbol,
                    segment_id=segment.segment_id,
                    source_text=_source_excerpt(segment.text, match),
                    page_number=segment.page_number,
                    confidence=confidence,
                    match_pattern=pattern_template,
                )
            )
            break
        else:
            span = next(iter(find_zone_symbol_range_mentions(segment.text, zone_symbol)), None)
            if span is not None:
                candidates.append(
                    ZoneSectionCandidate(
                        zone_symbol=zone_symbol,
                        segment_id=segment.segment_id,
                        source_text=_source_excerpt_at(segment.text, span[0]),
                        page_number=segment.page_number,
                        confidence=_RANGE_REFERENCE_CONFIDENCE,
                        match_pattern=_RANGE_REFERENCE_PATTERN,
                    )
                )

    candidates.sort(
        key=lambda candidate: (
            -candidate.confidence,
            candidate.page_number if candidate.page_number is not None else 10**9,
            candidate.segment_id,
        )
    )
    return candidates


def _search_reference(pattern: str, text: str, zone_symbol: str, *, table_row: bool = False) -> re.Match[str] | None:
    """Pierwsze dopasowanie, w którym symbol nie jest ogonem symbolu ze spacją."""
    for match in re.finditer(pattern, text, flags=re.IGNORECASE):
        start, end = match.span("zone_symbol")
        if (
            not is_tail_of_spaced_symbol(text, start)
            and same_case_if_required(match.group("zone_symbol"), zone_symbol)
            # Litera musi adresować teren; w wierszu tabeli pierwsza komórka jest kluczem wiersza.
            and (not is_one_letter_symbol(zone_symbol) or (table_row and start == 0) or one_letter_role(text, start, end))
        ):
            return match
    return None


def _source_excerpt(text: str, match: re.Match[str]) -> str:
    return _source_excerpt_at(text, match.start())


def _source_excerpt_at(text: str, position: int) -> str:
    start = max(0, position - _SOURCE_EXCERPT_LEFT_CONTEXT_CHARS)
    end = min(len(text), start + _SOURCE_EXCERPT_MAX_CHARS)
    if end == len(text):
        start = max(0, end - _SOURCE_EXCERPT_MAX_CHARS)
    return " ".join(text[start:end].split())
