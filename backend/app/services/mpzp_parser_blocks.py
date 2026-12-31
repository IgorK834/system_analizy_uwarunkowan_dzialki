"""Ekstrakcja parametrów strefy z bloków zakresu (PV3-06).

Tryb blokowy zastępuje sklejanie tekstu kandydackich segmentów: każdy blok strefy
(``ZoneBlock``) jest przeszukiwany osobno, a KAŻDA wartość niesie stronę i zakres znaków
z własnego dopasowania — w tekście SUROWYM strony, więc dowód da się sprawdzić względem
zapisanego tekstu stron. Wartości z klauzuli ogólnej, resztowej i z zakresu
nierozstrzygniętego mają własny ``scope_kind``, nie są mieszane z sekcją strefy i
zawsze wymagają ręcznej weryfikacji.

Dopasowania wartości pochodzą z tego samego silnika leksykonu co tryb dotychczasowy
(``quantity_engine`` przez ``mpzp_parser_numeric``, PV3-07); ten moduł odpowiada za przypisanie
do strefy i źródło wartości. Symbol strefy trafia do silnika, więc wartości przypisane w tekście
innym strefom (``w terenie 6.6.MW/U – maksimum 55%``) nie trafiają do wyniku strefy ``6.8.MW/U``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from app.modules.documents.domain.document_tree import DocumentTree
from app.modules.planning.domain.general_provisions import extract_general_provisions
from app.modules.planning.domain.zone_blocks import DocumentStructureView, ZoneBlock
from app.modules.planning.domain.zone_scope import (
    GROUP_PARAGRAPH_REASON,
    VALUE_ROW_REASON,
    NEAR_CONFIDENCE_FACTOR,
    ZONE_LIST_ROW_UNRESOLVED,
    ZONE_SCOPE_MULTIPLE_SECTIONS,
    ZONE_SECTION_NOT_FOUND,
    ZONE_SYMBOL_AMBIGUOUS,
    ZONE_SYMBOL_NEAR_MATCH,
    ZONE_SYMBOL_OCR_MATCH,
    ScopeResolution,
)
from app.modules.planning.domain.zone_blocks import ZONE_SCOPE_AMBIGUOUS
from app.modules.planning.domain.value_conditions import (
    VALUE_KIND_CONDITIONAL,
    VALUE_KIND_CONFLICT,
    VALUE_KIND_UNCONDITIONAL,
    KIND_BUILDING_TYPE,
    ValueCondition,
    condition_key,
)
from app.schemas.mpzp import (
    ExtractedEvidence,
    MpzpGeneralProvision,
    MpzpParameter,
    MpzpParserWarning,
    MpzpZoneResult,
)
from app.services.mpzp_parser_descriptive import describe_text
from app.modules.planning.domain.quantity_engine import PARKING_BASE_FLAG, ROOF_EXCEPTION_FLAG, ZONE_ROW_UNVERIFIED_FLAG
from app.services.mpzp_parser_numeric import _condition_models, extract_numeric_matches
from app.services.mpzp_parser_references import Annotation, ZoneReferences, has_zone_section
from app.modules.planning.domain.value_context import roof_scope_condition, value_context

MPZP_PARSER_VERSION_BLOCKS: Final[str] = "mpzp-parser/3.21-det+scope.12"
_BASE_CONFIDENCE: Final[float] = 0.85
_DEDICATED_SCOPE_CONFIDENCE: Final[float] = 0.9
_CONFLICT_PENALTY: Final[float] = 0.6
_MANUAL_SCOPE_THRESHOLD: Final[float] = 0.6
_EXCERPT_PAD: Final[int] = 40
_CONDITION_PAD: Final[int] = 20
_EVIDENCE_MAX: Final[int] = 480

_WARNING_MESSAGES: Final[dict[str, str]] = {
    ZONE_SECTION_NOT_FOUND: "nie znaleziono sekcji dokumentu dla strefy {symbol}.",
    ZONE_SCOPE_AMBIGUOUS: (
        "Zakres strefy {symbol} nie został rozstrzygnięty: wartości pochodzą z szerszego fragmentu "
        "dokumentu i wymagają ręcznej weryfikacji."
    ),
    ZONE_SYMBOL_OCR_MATCH: (
        "Symbol strefy {symbol} dopasowano przy założeniu pomyłek OCR (I/1/l, O/0, S/5, B/8) do jedynego "
        "pasującego symbolu dokumentu; pewność obniżono."
    ),
    ZONE_SYMBOL_AMBIGUOUS: (
        "Symbol strefy {symbol} pasuje do kilku symboli dokumentu (po pominięciu kropek albo przy pomyłkach OCR) "
        "i nie można go jednoznacznie rozstrzygnąć; strefy nie przypisano do żadnej sekcji."
    ),
    ZONE_SCOPE_MULTIPLE_SECTIONS: "Znaleziono kilka osobnych sekcji dla strefy {symbol}; wymagają porównania.",
    ZONE_LIST_ROW_UNRESOLVED: (
        "W liście „w terenie … – …” dla strefy {symbol} nie da się ze słownika symboli aktu rozstrzygnąć, czy wiersz "
        "albo klauzula „w pozostałych terenach” jej dotyczy; wartości z tych pozycji wymagają ręcznej weryfikacji."
    ),
    ZONE_SYMBOL_NEAR_MATCH: (
        "W dokumencie symbol strefy {symbol} występuje z drobną różnicą zapisu (np. brak kropki); "
        "pozycję listy dołączono, ale wymaga ręcznej weryfikacji."
    ),
}


def general_provision_results(tree: DocumentTree, view: DocumentStructureView) -> list[MpzpGeneralProvision]:
    """Przepisy ogólne planu ze stroną i zakresem w surowym tekście strony (jak wartości stref)."""
    provisions, _skipped = extract_general_provisions(view)
    results: list[MpzpGeneralProvision] = []
    for item in provisions:
        spans = tree.document.raw_spans(item.start, item.end)
        page, raw_start, raw_end = spans[0] if spans else (view.page_at(item.start), None, None)
        results.append(
            MpzpGeneralProvision(
                kind=item.kind, value=item.value, upper_value=item.upper_value, bound=item.bound, unit=item.unit,
                applies_to=item.applies_to, basis=item.basis, context=list(item.context), quote=item.quote,
                section_ref=item.section_ref, page_number=page, char_start=raw_start, char_end=raw_end,
                parking_for=item.parking_for, share_of=item.share_of, alternative_group=item.alternative_group,
            )
        )
    return results


def scope_warnings(resolution: ScopeResolution, symbols: list[str]) -> list[MpzpParserWarning]:
    """Ostrzeżenia rozstrzygania zakresu: per symbol i per blok (np. pozycje „w strefie …”)."""
    warnings: list[MpzpParserWarning] = []
    for symbol in symbols:
        codes = list(resolution.warnings_for(symbol))
        for block in resolution.blocks_for(symbol):
            codes.extend(code for code in block.warnings if code not in codes)
        for code in dict.fromkeys(codes):
            template = _WARNING_MESSAGES.get(code)
            if template is None:
                continue
            warnings.append(
                MpzpParserWarning(
                    stage="segment_document",
                    code=code,
                    message=template.format(symbol=symbol),
                    zone_symbol=symbol,
                    parameter_name=None,
                    page_number=None,
                    severity="warning",
                )
            )
    return warnings


def _segment_bounds(block: ZoneBlock, offset: int) -> tuple[int, int]:
    """Segment bloku (zakres w dokumencie), w którym leży ``offset``; cały zakres bloku, gdy żaden nie pasuje."""
    for low, high in block.segments:
        if low <= offset < high:
            return low, high
    return block.char_span


def _excerpt(view: DocumentStructureView, block: ZoneBlock, start: int, end: int) -> str:
    """Cytat wartości z marginesem, przycięty do segmentu bloku, w którym leży wartość (MP-10).

    Margines nie wychodzi poza segment: w liście „w terenie X – …” sąsiednie pozycje innych stref są poza
    segmentami bloku, więc ich tekst nie trafia do cytatu wartości tej strefy.
    """
    low, high = _segment_bounds(block, start)
    return " ".join(view.text[max(low, start - _EXCERPT_PAD) : min(high, end + _EXCERPT_PAD)].split())


def _evidence_text(view: DocumentStructureView, block: ZoneBlock, match, doc_start: int, doc_end: int) -> str:
    """Fragment dowodowy wartości; dla wartości warunkowej obejmuje też cytat warunku z tej samej klauzuli."""
    inline = [c for c in match.conditions if c.role != "header"]
    if inline:
        left = min([match.start, *(c.start for c in inline)])
        right = max([match.end, *(c.end for c in inline)])
        located = block.locate(left, right)
        if len(located) == 1 and located[0][1] - located[0][0] <= _EVIDENCE_MAX:
            low, high = _segment_bounds(block, located[0][0])
            return " ".join(view.text[max(low, located[0][0] - _CONDITION_PAD) : min(high, located[0][1] + _CONDITION_PAD)].split())
    return _excerpt(view, block, doc_start, doc_end)


def _with_context_quote(
    block: ZoneBlock, view: DocumentStructureView, added: tuple[ValueCondition, ...], start: int, end: int
) -> str | None:
    """Cytat obejmujący wartość i warunek z kontekstu, gdy leżą w jednym segmencie i mieszczą się w limicie dowodu."""
    if not added:
        return None
    left = min([start, *(c.start for c in added)])
    right = max([end, *(c.end for c in added)])
    located = block.locate(left, right)
    if len(located) != 1 or located[0][1] - located[0][0] > _EVIDENCE_MAX:
        return None
    low, high = _segment_bounds(block, located[0][0])
    return " ".join(view.text[max(low, located[0][0] - _CONDITION_PAD) : min(high, located[0][1] + _CONDITION_PAD)].split())


def extract_block_parameters(
    block: ZoneBlock,
    tree: DocumentTree,
    view: DocumentStructureView,
    zone_symbol: str | None = None,
    annotate: Callable[[int, int], Annotation | None] | None = None,
    row_remarks: tuple[tuple[int, int, int, int], ...] = (),
) -> list[MpzpParameter]:
    """Parametry liczbowe jednego bloku; strona i zakres z miejsca dopasowania.

    ``annotate`` (MP-11) dopisuje do wartości z sekcji strefy warunek i ślad ``via_reference``, gdy wartość jest
    zawężona odwołaniem do obiektu (``dla obiektu, o którym mowa w pkt 3``) albo leży w wyjątku (``z zastrzeżeniem``).
    """
    factor = min(1.0, block.scope_confidence / _DEDICATED_SCOPE_CONFIDENCE)
    manual = block.scope_kind != "zone_section" or block.scope_confidence < _MANUAL_SCOPE_THRESHOLD
    found: list[MpzpParameter] = []
    for name, unit, matches in extract_numeric_matches(block.text, zone_symbol):
        for match in matches:
            if match.start is None or match.end is None:
                continue
            spans = block.locate(match.start, match.end)
            if not spans:
                continue
            context = value_context(block.text, name, match.start, match.end, match.raw_value)
            if context.drop:
                continue
            doc_start, doc_end = spans[0]
            raw_spans = tree.document.raw_spans(doc_start, doc_end)
            page, raw_start, raw_end = raw_spans[0] if raw_spans else (view.page_at(doc_start), None, None)
            conditions = _condition_models(match.conditions)
            note = annotate(doc_start, doc_end) if annotate is not None else None
            source_text = _evidence_text(view, block, match, doc_start, doc_end)
            added = tuple(c for c in context.conditions if all(c.key != (e.kind, e.label) for e in conditions))
            source_text = _with_context_quote(block, view, added, match.start, match.end) or source_text
            conditions = conditions + _condition_models(added)
            # Tylko w bloku wiersza: te same znaki w bloku zapasowym albo w sekcji zostają czytane jak dotąd.
            for row_start, row_end, remark_start, remark_end in row_remarks if block.strategy_reason == VALUE_ROW_REASON else ():
                if not row_start <= doc_start < row_end:
                    continue
                # Dopisek po wartości („- dla zabudowy …”) zawęża ją, więc jest warunkiem i częścią cytatu.
                quote = " ".join(view.text[remark_start:remark_end].split())
                label = quote.removeprefix("dla ").lower()
                conditions = conditions + _condition_models(
                    (ValueCondition(KIND_BUILDING_TYPE, label, quote, remark_start, remark_end, "row"),)
                )
                source_text = " ".join(view.text[row_start:row_end].split())[:_EVIDENCE_MAX]
            if note is not None:
                conditions = conditions + [
                    c for c in note.conditions if all((c.kind, c.label) != (e.kind, e.label) for e in conditions)
                ]
            found.append(
                MpzpParameter(
                    name=name,
                    normalized_value=match.normalized_value,
                    unit=match.unit or unit,
                    raw_value=match.raw_value,
                    source_text=source_text,
                    page_number=page,
                    confidence=round(_BASE_CONFIDENCE * factor, 4),
                    manual_review_required=manual
                    or context.manual_review
                    or bool({PARKING_BASE_FLAG, ZONE_ROW_UNVERIFIED_FLAG, ROOF_EXCEPTION_FLAG} & set(match.flags)),
                    segment_id=block.block_id,
                    char_start=raw_start,
                    char_end=raw_end,
                    block_id=block.block_id,
                    scope_kind=block.scope_kind,
                    scope_confidence=block.scope_confidence,
                    scope_strategy=block.strategy,
                    extraction_strategy=match.strategy,
                    normalization_flags=list(match.flags),
                    conditions=conditions,
                    value_kind=VALUE_KIND_CONDITIONAL if conditions else VALUE_KIND_UNCONDITIONAL,  # type: ignore[arg-type]
                    via_reference=note.trace if note is not None else None,
                )
            )
    return found


def _descriptive(
    symbol: str, blocks: list[ZoneBlock], tree: DocumentTree, view: DocumentStructureView
) -> list[MpzpParameter]:
    """Opisy (przeznaczenie, zakazy, dopuszczenia…) z bloków sekcji strefy.

    Każde ustalenie niesie stronę i zakres znaków z miejsca w BLOKU, w którym je znaleziono (jak wartości
    liczbowe) — strona nie jest wyszukiwana ponownie po całym dokumencie, bo to samo zdanie (``zakaz
    zabudowy``) bywa powtórzone w innej strefie i dawało stronę cudzej sekcji (AU-102).
    """
    found: list[MpzpParameter] = []
    seen: set[tuple[str, str, frozenset]] = set()
    for block in (b for b in blocks if b.scope_kind == "zone_section"):
        for described in describe_text(block.text, symbol):
            if described.start is None or described.end is None:
                continue
            scoped = roof_scope_condition(block.text, described.start) if described.name == "roof_geometry" else ()
            conditions = _condition_models(tuple(scoped))
            key = (described.name, described.value, condition_key(conditions))
            if key in seen:
                continue
            spans = block.locate(described.start, described.end)
            if not spans:
                continue
            seen.add(key)
            doc_start, doc_end = spans[0]
            raw_spans = tree.document.raw_spans(doc_start, doc_end)
            page, raw_start, raw_end = raw_spans[0] if raw_spans else (view.page_at(doc_start), None, None)
            found.append(
                MpzpParameter(
                    name=described.name,
                    normalized_value=described.value,
                    unit=None,
                    raw_value=described.quote,
                    source_text=described.quote,
                    page_number=page,
                    confidence=described.confidence,
                    manual_review_required=described.manual_review_required or bool(conditions),
                    conditions=conditions,
                    value_kind=VALUE_KIND_CONDITIONAL if conditions else VALUE_KIND_UNCONDITIONAL,  # type: ignore[arg-type]
                    segment_id=block.block_id,
                    char_start=raw_start,
                    char_end=raw_end,
                    block_id=block.block_id,
                    scope_kind="zone_section",
                    scope_confidence=block.scope_confidence,
                    scope_strategy=block.strategy,
                )
            )
    return found


def extract_zone_from_blocks(
    symbol: str, resolution: ScopeResolution, tree: DocumentTree, view: DocumentStructureView
) -> MpzpZoneResult:
    """Wynik jednej strefy: parametry z jej bloków, bez mieszania zakresów i bez duplikatów.

    Symbol będący literówką strefy dokumentu (``resolution.aliases``) dostaje dodatkowo jej wartości, do weryfikacji.
    """
    result = _extract_zone(symbol, resolution, tree, view)
    for written, target, target_resolution in resolution.aliases:
        if written != symbol:
            continue
        other = _extract_zone(target, target_resolution, tree, view)
        known = {(p.name, p.normalized_value, p.unit, condition_key(p.conditions)) for p in result.parameters}
        added = [
            p.model_copy(
                update={
                    "manual_review_required": True,
                    "confidence": round(p.confidence * NEAR_CONFIDENCE_FACTOR, 4),
                    "scope_confidence": p.scope_confidence and round(p.scope_confidence * NEAR_CONFIDENCE_FACTOR, 4),
                }
            )
            for p in other.parameters
            if (p.name, p.normalized_value, p.unit, condition_key(p.conditions)) not in known
        ]
        result = result.model_copy(
            update={
                "parameters": [*result.parameters, *added],
                "reference_check": result.reference_check or other.reference_check,
            }
        )
    return result


def _premise(parameter: MpzpParameter) -> tuple[str, str | None, str | None, frozenset]:
    return (parameter.name, parameter.scope_kind, parameter.unit, condition_key(parameter.conditions))


def _extract_zone(
    symbol: str, resolution: ScopeResolution, tree: DocumentTree, view: DocumentStructureView
) -> MpzpZoneResult:
    blocks = list(resolution.blocks_for(symbol))
    references = ZoneReferences(symbol, blocks, tree, view) if has_zone_section(blocks) else None
    parameters: list[MpzpParameter] = []
    seen: set[tuple[str, str | None, object, str | None, frozenset]] = set()
    # Wartość dla całego „§” nie konkuruje z zapisem, który strefa ma skądinąd: czytana na końcu i tylko w jego braku.
    for block in sorted(blocks, key=lambda b: b.strategy_reason == GROUP_PARAGRAPH_REASON):
        annotate = references.annotation_for if references is not None and block.scope_kind == "zone_section" else None
        named = {p.name for p in parameters} if block.strategy_reason == GROUP_PARAGRAPH_REASON else set()
        for parameter in extract_block_parameters(block, tree, view, symbol, annotate, resolution.row_remarks):
            if parameter.name in named:
                continue
            key: tuple[str, str | None, object, str | None, frozenset] = (
                parameter.name, block.scope_kind, parameter.normalized_value, parameter.unit,
                condition_key(parameter.conditions),
            )
            if key not in seen:
                seen.add(key)
                parameters.append(parameter)
    if references is not None:
        for parameter in references.target_parameters(parameters, extract_block_parameters):
            key = (
                parameter.name, parameter.scope_kind, parameter.normalized_value, parameter.unit,
                condition_key(parameter.conditions),
            )
            if key not in seen:
                seen.add(key)
                parameters.append(parameter)
    # Konflikt (kara pewności i ręczna weryfikacja) tylko dla wartości o tej samej przesłance:
    # ta sama nazwa, ten sam zakres bloku, ta sama podstawa (jednostka) i ten sam zestaw warunków (PV3-08).
    values: dict[tuple[str, str | None, str | None, frozenset], set[object]] = {}
    for parameter in parameters:
        values.setdefault(_premise(parameter), set()).add(parameter.normalized_value)
    parameters = [
        parameter.model_copy(
            update={
                "confidence": round(parameter.confidence * _CONFLICT_PENALTY, 4),
                "manual_review_required": True,
                "value_kind": VALUE_KIND_CONFLICT,
            }
        )
        if len(values[_premise(parameter)]) > 1
        else parameter
        for parameter in parameters
    ]
    parameters.extend(_descriptive(symbol, blocks, tree, view))
    first = next((b for b in blocks if b.scope_kind == "zone_section"), blocks[0] if blocks else None)
    evidence = (
        ExtractedEvidence(raw_value=None, source_text=" ".join(first.text[:200].split()),
                          page_number=first.pages[0] if first.pages else None)
        if first is not None
        else None
    )
    return MpzpZoneResult(
        zone_symbol=symbol,
        zone_evidence=evidence,
        parameters=parameters,
        reference_check=references.reference_check() if references is not None else None,
    )
