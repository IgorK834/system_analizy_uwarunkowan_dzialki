"""Fasada etapowego pipeline'u parsera dokumentów MPZP.

``parse_mpzp_document`` NIGDY nie propaguje wyjątku na poziomie całej funkcji:
nieoczekiwany błąd jest logowany i zamieniany na ``MpzpParseResult`` ze statusem
``failed``. Etapy klasyfikacji i ekstrakcji tekstu delegują do realnych
implementacji w ``mpzp_parser_extract.py``. Segmentacja, ekstrakcja parametrów
i walidacja tworzą kolejne, jawnie rozdzielone etapy pipeline'u. Segmentacja
korzysta z realnej implementacji zweryfikowanej na publicznej uchwale MPZP.
Ekstrakcja parametrów (etap 4) i walidacja wyniku (etap 5) korzystają z
realnych implementacji w ``mpzp_parser_numeric.py``, ``mpzp_parser_descriptive.py``
i ``mpzp_parser_validate.py``.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import replace
from typing import Literal

from app.modules.planning.application.llm_pipeline import MpzpLlmPipeline
from app.modules.planning.domain.zone_scope import resolve_zone_scope
from app.shared.zone_symbol import case_sensitive_families, colliding_case_families
from app.schemas.mpzp import (
    ExtractedEvidence,
    MpzpParseResult,
    MpzpParserWarning,
    MpzpZoneResult,
    ParserDocumentAudit,
    ParserDocumentPage,
    ParserDocumentSegment,
)
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser_continuation import add_continuations
from app.services.mpzp_parser_descriptive import extract_descriptive_parameters
from app.services.mpzp_parser_extract import (
    TextExtractionResult,
    OcrProvider,
    extract_document_text,
)
from app.services.mpzp_parser_scan import annotate_scan_evidence, page_qualities
from app.services.mpzp_parser_tables import merge_table_values
from app.services.mpzp_parser_blocks import (
    MPZP_PARSER_VERSION_BLOCKS,
    extract_zone_from_blocks,
    general_provision_results,
    scope_warnings,
)
from app.services.mpzp_parser_numeric import extract_numeric_parameters
from app.services.mpzp_parser_segment import (
    DocumentSegment,
    ZoneSectionResult,
    discover_zone_symbols,
    find_zone_sections,
    segment_document,
)
from app.services.mpzp_parser_structure import build_tree_from_extraction, structure_view
from app.services.mpzp_parser_hybrid import (
    LLM_MODES,
    BlocksContext,
    ParserMode,
    apply_hybrid,
    close_pipeline,
    schedule_shadow,
)
from app.services.mpzp_parser_reasons import refine_missing_section_warnings
from app.services.mpzp_parser_validate import validate_mpzp_result

logger = logging.getLogger(__name__)

# Wersja reguł parsera zapisywana przy każdym parametrze (evidence BK-203). ``3.0-det`` (PV3-07):
# wartości liczbowe i słownictwo dachów pochodzą z jednego silnika opartego na leksykonie
# (``quantity_engine``) zamiast z rozproszonych wzorców; wersja wchodzi do sygnatury cache przez
# ``MPZP_RESULT_SCHEMA_VERSION`` (analizy sparsowane wersją ``2.0`` nie są serwowane z cache). ``3.1-det``
# (PV3-21): zapisy opisowe z jednego silnika domenowego (``descriptive_engine``), wspólnego z regułami
# planistycznymi — przeznaczenie z etykiety i z listy, zakazy przełamane w wierszu, liczby dziesiętne.
# ``3.2-det`` (AU-102): zakresy symboli (``1KDZ-11KDZ``, ``1-13MWU``) w obu trybach, więcej zwrotów opisowych
# (``z podstawowym przeznaczeniem na``, ``możliwość lokalizacji``, ``dopuszcza się``), jawne powody braku sekcji
# (``ZONE_NOT_IN_DOCUMENT``, ``SCANNED_NO_OCR``); strona dowodu opisowego w trybie blokowym pochodzi z bloku.
# ``3.3-det`` (MP-16, 2026-12-06): leksykon ``quantity-lexicon/1.1`` — „wysokość elewacji lub attyki budynku”,
# „wysokość kalenicy budynku” i wtrącenie „liczona do wysokości kalenicy …” przy wysokości zabudowy.
# ``3.4-det``: odległość urządzeń i sieci nie jest odsunięciem zabudowy, słowniczek nie daje przeznaczenia, przeznaczenie
# czytane przez przełamania wierszy, rozstrzygnięcie o uwagach poza tekstem ustaleń, jednostka parkingowa z podstawy
# wskaźnika, listy stref za wartością, niepewna sekcja strefy = weryfikacja wszystkich wartości.
# ``3.5-det`` (``descriptive/4``): zapis opisowy (dach, zakaz, dopuszczenie, parkowanie, środowisko, przeznaczenie, limit
# handlu) podany jednoznacznie dla innych stref nie trafia do wyniku strefy; przy wątpliwym zapisie wartość zostaje
# z ``manual_review_required``.
# ``3.6-det`` (``quantity-engine/1.2``, ``descriptive/5``): wartość liczbowa dostaje całą listę stref łączoną spójnikiem
# (``dla terenu 1MN i terenu 2MN``), tym samym kodem co zapis opisowy; przy ``odpowiednio`` lista nie jest dopinana.
# ``3.7-det`` (``quantity-engine/1.3``, ``descriptive/6``): wiersz zaadresowany samym symbolem (``dla MW.14: 18 m``) jest
# listą stref, także w podpunktach pod nim; przy wątpliwym adresie wartość zostaje z ``manual_review_required``.
# ``3.8-det``: tryb ``legacy`` czyta też dalsze części własnej sekcji strefy (``mpzp_parser_continuation``), a stronę
# dowodu bierze z położenia dopasowania, nie z wyszukiwania cytatu w tekście.
# ``3.9-det``: gdy akt ma symbole różniące się tylko wielkością liter (``MNu`` i ``MNU``), każde dopasowanie tych
# rodzin uwzględnia wielkość liter, więc strefa nie dostaje wartości z przepisów drugiej grupy.
# ``3.10-det`` (``quantity-engine/1.4``, ``descriptive/7``): tiret ``᠆`` jest znacznikiem pozycji listy, przedział
# przełamany po łączniku (``1PU-`` / ``6PU``) jest przedziałem, a człon ``, dla terenu X`` należy do listy stref
# zaczętej tym samym przyimkiem, gdy lista jest domknięta i nie stoi przed nią wartość.
# ``3.11-det``: ``legacy`` czyta segmenty strefy w kolejności dokumentu od początku §, a wartości bierze tylko
# z segmentów wybranych, więc punkty z następnej strony nie tracą nagłówka z listą stref.
# ``3.12-det`` (``quantity-engine/1.5``): kąt zakazanego dachu nie jest wartością, a żądany symbol jednoliterowy
# (``W``, ``C``) bywa członem listy stref.
# ``3.13-det``: w trybie ``legacy`` § wymieniający strefę tylko jako punkt odniesienia (``od drogi 1KDW``) nie daje
# jej wartości.
# ``3.14-det``: symbol jednoliterowy (``W``, ``C``) jest wzmianką strefy tylko w zapisie adresującym teren, a nie jako
# przyimek „w” albo znacznik listy „c)”.
# ``3.15-det`` (``quantity-engine/1.6``, ``quantity-lexicon/1.2``, ``descriptive/8``): kilka stref z własnymi wartościami
# w jednym zdaniu, śródtytuł „Dla terenów X” kończący §, przymiotniki dachu po czasowniku i dach łukowy.
# ``3.16-det``: tryb ``blocks`` (``scope.7``) czyta wiersze „wartość → lista stref” z przepisów ogólnych.
# ``3.17-det``: tryb ``blocks`` (``scope.8``) zwraca osobno przepisy ogólne planu; wartości stref bez zmian.
# ``3.18-det``: przepisy ogólne (``scope.9``) mówią, czego dotyczy norma parkingowa, i czytają dalsze jej zapisy.
# ``3.18-det``: tryb ``blocks`` (``scope.9``) czyta symbol bez jednej kropki, wiersze z opisem terenów przed symbolami
# i ustęp z jedną wartością dla całego „§”; ``legacy`` bez zmian.
# ``3.20-det``: tryb ``blocks`` (``scope.11``) zachowuje jednostkę normy parkingowej i dodaje warunek albo odrzuca wartości
# z kontekstu (dach mansardowy, istniejące garaże, przyrost wysokości, kondygnacje podziemne, obiekt lub działka,
# dopuszczenie przy granicy); ``legacy`` bez zmian.
# ``3.21-det``: przepisy ogólne (``scope.12``) czytają dalsze normy tego samego zdania, udziały i proporcje miejsc na
# kartę parkingową oraz jednoznaczne wiersze tabel; wartości stref bez zmian.
MPZP_PARSER_VERSION = "mpzp-parser/3.21-det"
# Tryb zakresu strefy (PV3-06): ``legacy`` skleja tekst kandydackich segmentów (domyślny do
# czasu Task 20.14), ``blocks`` przypisuje parametry na poziomie bloku strefy z prawdziwym
# źródłem (strona i zakres znaków) każdej wartości.
ScopeMode = Literal["legacy", "blocks"]


__all__ = [
    "DocumentSegment",
    "ParserMode",
    "ZoneSectionResult",
    "extract_parameters",
    "find_zone_sections",
    "parse_mpzp_document",
    "segment_document",
    "validate_result",
]


def scope_mode_for(mode: ParserMode) -> ScopeMode:
    """Tryb zakresu rdzenia dla trybu parsera: ``legacy`` skleja segmenty, pozostałe używają bloków."""
    return "legacy" if mode == "legacy" else "blocks"


async def parse_mpzp_document(
    document: DocumentBlob,
    zone_symbols: list[str] | None = None,
    ocr_provider: OcrProvider | None = None,
    scope_mode: ScopeMode = "legacy",
    *,
    mode: ParserMode | None = None,
    llm: MpzpLlmPipeline | None = None,
    llm_unavailable_reason: str | None = None,
    scope_threshold: float = 0.6,
) -> MpzpParseResult:
    """Uruchamia pipeline i NIGDY nie podnosi niekontrolowanego wyjątku.

    ``zone_symbols`` to pomocniczy zestaw kandydatów z MPZP discovery (Task 3.9),
    a nie ostateczne przypisanie działki do stref planistycznych. ``scope_mode``
    wybiera sposób przypisania parametrów do strefy (patrz ``ScopeMode``).

    ``mode`` (PV3-14, ``MPZP_PARSER_MODE``) ma pierwszeństwo przed ``scope_mode``: ``legacy`` i ``v3``
    są deterministyczne, ``hybrid`` dokłada zweryfikowanych kandydatów modelu (``llm``), a
    ``hybrid_shadow`` zwraca wynik ``v3`` i liczy model w tle. Bez ``mode`` zachowanie jest
    dokładnie takie jak przed PV3-14. Błąd ścieżki modelu nigdy nie zmienia wyniku w ``failed``.
    """
    zone_symbols = zone_symbols or []
    if mode is not None:
        scope_mode = scope_mode_for(mode)
    capture: dict[str, object] = {}
    try:
        result = await _run_parse_pipeline(document, zone_symbols, ocr_provider, scope_mode, capture)
    except Exception:
        # Granica fasady celowo łapie wszystkie przyszłe tryby awarii etapów,
        # ponieważ publiczny kontrakt gwarantuje wynik failed zamiast wyjątku.
        logger.exception("Nieoczekiwany błąd w pipeline parsera MPZP.")
        await close_pipeline(llm)
        return MpzpParseResult(
            plan_id=None,
            zones=[],
            status="failed",
            warnings=[
                MpzpParserWarning(
                    stage="validate_result",
                    code="PARSER_UNEXPECTED_ERROR",
                    message=(
                        "Parser MPZP napotkał nieoczekiwany błąd i nie mógł "
                        "zwrócić wyniku."
                    ),
                    zone_symbol=None,
                    parameter_name=None,
                    page_number=None,
                    severity="error",
                )
            ],
        )
    if mode not in LLM_MODES:
        await close_pipeline(llm)
        return result
    context = capture.get("context")
    blocks_context = context if isinstance(context, BlocksContext) and result.status != "failed" else None
    if mode == "hybrid_shadow":
        await schedule_shadow(result, blocks_context, llm)
        return result
    return await apply_hybrid(
        result, blocks_context, llm, unavailable_reason=llm_unavailable_reason, threshold=scope_threshold
    )


# Załącznik z rozstrzygnięciem o uwagach albo o finansowaniu infrastruktury nie zawiera ustaleń planu, a cytuje je
# (także wnioski odrzucone).
_DECISION_ANNEX: re.Pattern[str] = re.compile(
    r"^[ \t]*Rozstrzygnięcie\s+(?:w\s+sprawie\s+|o\s+)?sposobi?e?\s+(?:rozpatrzenia|realizacji)(?![^.]{0,200}\bstanowi)",
    re.IGNORECASE | re.MULTILINE,
)
_ANNEX_HEADER: re.Pattern[str] = re.compile(r"Załącznik\w*\s+(?:nr|Nr)\s*\d+[a-z]?\s+do\s+uchwały", re.IGNORECASE)
_ANNEX_HEADER_WINDOW = 600


def _without_decision_annexes(extraction: TextExtractionResult) -> TextExtractionResult:
    """Ucina tekst od załącznika „Rozstrzygnięcie o sposobie…”; liczba stron zostaje bez zmian."""
    pages = extraction.pages
    for index, page in enumerate(pages):
        for match in _DECISION_ANNEX.finditer(page):
            previous = pages[index - 1][-_ANNEX_HEADER_WINDOW:] if index else ""
            before = f"{previous}\n{page[: match.start()]}"[-_ANNEX_HEADER_WINDOW:]
            after = "\n".join([page[match.start() :], *pages[index + 1 :]])
            if _ANNEX_HEADER.search(before) is None or re.search(r"^[ \t]*§\s*\d", after, re.MULTILINE):
                continue
            trimmed = [*pages[:index], page[: match.start()], *("" for _ in pages[index + 1 :])]
            tables = [table for table in extraction.tables if table.page_number <= index + 1]
            return replace(extraction, pages=trimmed, tables=tables, blocks=extraction.blocks[: index + 1])
    return extraction


async def _run_parse_pipeline(
    document: DocumentBlob,
    zone_symbols: list[str],
    ocr_provider: OcrProvider | None,
    scope_mode: ScopeMode = "legacy",
    capture: dict[str, object] | None = None,
) -> MpzpParseResult:
    extraction = (
        await extract_document_text(document, ocr_provider)
        if ocr_provider is not None
        else await extract_document_text(document)
    )
    warnings = [
        _extraction_warning_to_parser_warning(message)
        for message in extraction.warnings
    ]
    extraction = _without_decision_annexes(extraction)
    segments = segment_document(extraction)
    inferred_symbols = False
    general_provisions = []
    # Przepisy ogólne nie zależą od symboli stref; tryb ``legacy`` ich nie czyta.
    tree = view = None
    if scope_mode == "blocks":
        tree = build_tree_from_extraction(extraction)
        view = structure_view(tree)
        general_provisions = general_provision_results(tree, view)
    active_zone_symbols = zone_symbols
    if not active_zone_symbols:
        active_zone_symbols = discover_zone_symbols(segments)
        inferred_symbols = bool(active_zone_symbols)

    if not active_zone_symbols:
        zones = [
            MpzpZoneResult(
                zone_symbol="UNKNOWN",
                zone_evidence=None,
                parameters=[],
            )
        ]
        warnings.append(
            MpzpParserWarning(
                stage="segment_document",
                code="ZONE_SYMBOL_NOT_DISCOVERED",
                message=(
                    "Nie przekazano symbolu strefy i nie udało się go "
                    "jednoznacznie odkryć w dokumencie. Wynik wymaga ręcznej "
                    "weryfikacji."
                ),
                zone_symbol="UNKNOWN",
                parameter_name=None,
                page_number=None,
                severity="warning",
            )
        )
    else:
        # Symbole różniące się tylko wielkością liter (``MNu``/``MNU``) to różne strefy w każdym porównaniu poniżej.
        families = colliding_case_families("\n".join(segment.text for segment in segments), active_zone_symbols)
        with case_sensitive_families(families):
            if scope_mode == "blocks":
                assert tree is not None and view is not None
                resolution = resolve_zone_scope(
                    view, active_zone_symbols, ocr_confusions=extraction.extraction_method == "ocr" or extraction.ocr_used
                )
                warnings.extend(scope_warnings(resolution, active_zone_symbols))
                zones = [
                    extract_zone_from_blocks(symbol, resolution, tree, view) for symbol in active_zone_symbols
                ]
                # MP-12: tabele macierzowe (strefa × parametr) uzupełniają parametry, których tekst nie dał.
                zones, replaced = merge_table_values(
                    zones,
                    [(table.page_number, table.rows) for table in extraction.tables],
                    extraction_method=extraction.extraction_method,
                    page_texts=extraction.pages,
                )
                if replaced:
                    warnings.append(
                        MpzpParserWarning(
                            stage="extract_parameters",
                            code="MPZP_TABLE_TEXT_VALUES_REPLACED",
                            message=(
                                f"Pominięto {replaced} wartości odczytanych ze spłaszczonego tekstu tabeli parametrów; "
                                "wartości stref wzięto z komórek tabeli (wymagają weryfikacji)."
                            ),
                            zone_symbol=None,
                            parameter_name=None,
                            page_number=None,
                            severity="info",
                        )
                    )
                if capture is not None:
                    capture["context"] = BlocksContext(
                        tree=tree,
                        view=view,
                        resolution=resolution,
                        symbols=tuple(active_zone_symbols),
                        extraction_method=extraction.extraction_method,
                        quality_score=extraction.quality_score,
                        document_sha256=hashlib.sha256(document.content).hexdigest(),
                        parser_version=MPZP_PARSER_VERSION_BLOCKS,
                    )
            else:
                zone_section_results = find_zone_sections(segments, active_zone_symbols)
                warnings.extend(_zone_section_warnings_to_parser_warnings(zone_section_results))
                zones = []
                for section, section_segments in add_continuations(extraction, segments, zone_section_results):
                    zones.extend(extract_parameters([section], section_segments))
        if inferred_symbols:
            warnings.append(
                MpzpParserWarning(
                    stage="segment_document",
                    code="ZONE_SYMBOLS_INFERRED",
                    message=(
                        "Symbole stref odkryto w tekście bez potwierdzenia z "
                        "geometrii planu; wszystkie wartości wymagają ręcznej "
                        "weryfikacji."
                    ),
                    zone_symbol=None,
                    parameter_name=None,
                    page_number=None,
                    severity="warning",
                )
            )
            # Odkryte symbole to cecha pewności (``symbols_inferred``, ostrzeżenie ``ZONE_SYMBOLS_INFERRED``
            # czyta ``validate_mpzp_result``), a nie stały mnożnik; tu wymuszamy tylko ręczną weryfikację.
            zones = [
                zone.model_copy(
                    update={
                        "parameters": [
                            parameter.model_copy(update={"manual_review_required": True})
                            for parameter in zone.parameters
                        ]
                    }
                )
                for zone in zones
            ]
    # MP-08: wartości ze skanu — obszar dowodu na obrazie strony i flaga jakości strony (wartości bez zmian).
    zones, weak_pages = annotate_scan_evidence(zones, extraction)
    if weak_pages:
        warnings.append(
            MpzpParserWarning(
                stage="extract_text",
                code="OCR_PAGE_WEAK",
                message=(
                    "Strony skanu o słabej jakości odczytu: "
                    + ", ".join(str(page) for page in weak_pages)
                    + ". Wartości z tych stron wymagają szczególnie starannej weryfikacji z obrazem strony."
                ),
                zone_symbol=None,
                parameter_name=None,
                page_number=weak_pages[0],
                severity="warning",
            )
        )
    warnings = refine_missing_section_warnings(warnings, extraction)
    status = validate_result(zones)
    if (inferred_symbols or extraction.limit_exceeded) and status == "complete":
        status = "partial"
    result = MpzpParseResult(
        plan_id=None,
        zones=zones,
        general_provisions=general_provisions,
        status=status,
        warnings=warnings,
        document_audit=_build_document_audit(
            document.media_type,
            extraction,
            segments,
        ),
    )
    # Walidacja systemowa (etap 5 w pełnym znaczeniu) jest ostatnim krokiem
    # pipeline'u: dokłada kary confidence i wykrywa konflikty parametrów już
    # na kompletnym wyniku, nie zamienia strukturalnego validate_result powyżej.
    validated = validate_mpzp_result(result)
    return _attach_evidence_metadata(
        validated,
        document_sha256=hashlib.sha256(document.content).hexdigest(),
        extraction_method=extraction.extraction_method,
        parser_version=MPZP_PARSER_VERSION_BLOCKS if scope_mode == "blocks" else MPZP_PARSER_VERSION,
    )


def _attach_evidence_metadata(
    result: MpzpParseResult,
    *,
    document_sha256: str,
    extraction_method: str,
    parser_version: str = MPZP_PARSER_VERSION,
) -> MpzpParseResult:
    """Dopina do parametru hash dokumentu i wersję parsera.

    Segment i stronę dowodu parametr niesie już z miejsca swojego dopasowania: w trybie blokowym z bloku,
    w trybie ``legacy`` z segmentu, w którego tekście wartość dopasowano. Miejsce nie jest wyszukiwane po
    cytacie w dokumencie, bo to samo zdanie (``zakaz zabudowy``) powtarza się w sekcjach wielu stref.
    """
    metadata = {
        "document_sha256": document_sha256,
        "extraction_method": extraction_method,
        "parser_version": parser_version,
    }
    zones = [
        zone.model_copy(update={"parameters": [p.model_copy(update=metadata) for p in zone.parameters]})
        for zone in result.zones
    ]
    provisions = [item.model_copy(update=metadata) for item in result.general_provisions]
    return result.model_copy(update={"zones": zones, "general_provisions": provisions})


def _extraction_warning_to_parser_warning(message: str) -> MpzpParserWarning:
    lowered = message.lower()
    if message.startswith("DOCUMENT_TOO_EXPENSIVE"):
        code = "DOCUMENT_TOO_EXPENSIVE"
    elif "ocr nie powiódł" in lowered or "bez czytelnego tekstu" in lowered:
        code = "OCR_FAILED"
    elif "odczytano przez ocr" in lowered:
        code = "OCR_APPLIED"
    elif "ocr" in lowered:
        code = "NEEDS_OCR"
    else:
        code = "TEXT_EXTRACTION_WARNING"
    return MpzpParserWarning(
        stage="extract_text",
        code=code,
        message=message,
        zone_symbol=None,
        parameter_name=None,
        page_number=None,
        severity="warning",
    )


def _build_document_audit(
    media_type: str,
    extraction,
    segments: list[DocumentSegment],
) -> ParserDocumentAudit:
    qualities = page_qualities(extraction)
    return ParserDocumentAudit(
        media_type=media_type,
        extraction_method=extraction.extraction_method,
        ocr_engine_version=extraction.ocr_engine_version,
        quality_score=extraction.quality_score,
        manual_review_required=extraction.manual_review_required,
        pages=[
            ParserDocumentPage(
                page_number=index,
                text=text,
                ocr_used=extraction.ocr_used,
                quality=(
                    extraction.page_qualities[index - 1]
                    if index <= len(extraction.page_qualities)
                    else None
                ),
                blocks=(
                    extraction.blocks[index - 1]
                    if index <= len(extraction.blocks)
                    else []
                ),
                quality_label=qualities[index - 1].label if index <= len(qualities) else None,
                quality_metrics=(
                    {
                        "score": qualities[index - 1].score,
                        "mean_confidence": qualities[index - 1].mean_confidence,
                        "garbage_token_share": qualities[index - 1].garbage_token_share,
                        "digit_share": qualities[index - 1].digit_share,
                        "tokens": qualities[index - 1].tokens,
                    }
                    if index <= len(qualities)
                    else None
                ),
            )
            for index, text in enumerate(extraction.pages, start=1)
        ],
        segments=[
            ParserDocumentSegment(
                segment_id=segment.segment_id,
                text=segment.text,
                page_number=segment.page_number,
                heading=segment.heading,
                source=segment.source,
            )
            for segment in segments
        ],
    )


def _zone_section_warnings_to_parser_warnings(
    results: list[ZoneSectionResult],
) -> list[MpzpParserWarning]:
    warnings: list[MpzpParserWarning] = []
    for result in results:
        for warning in result.warnings:
            code, separator, message = warning.partition(":")
            warnings.append(
                MpzpParserWarning(
                    stage="segment_document",
                    code=code,
                    message=message.strip() if separator else warning,
                    zone_symbol=result.zone_symbol,
                    parameter_name=None,
                    page_number=None,
                    severity="warning",
                )
            )
    return warnings


def extract_parameters(
    zone_section_results: list[ZoneSectionResult],
    segments: list[DocumentSegment] | None = None,
) -> list[MpzpZoneResult]:
    """Ekstrahuje parametry liczbowe i opisowe dla każdej strefy z ``segments``.

    ``segments`` jest potrzebny, bo ekstraktory operują na PEŁNYM tekście
    segmentu, nie na krótkim ``source_text`` kandydata sekcji strefy (patrz
    docstringi ``mpzp_parser_numeric.py``/``mpzp_parser_descriptive.py``).
    Brak ``segments`` (np. wywołanie bez segmentacji) daje puste parametry
    bez błędu — to zachowanie zgodne z resztą pipeline'u opartego na
    graceful degradation.
    """
    segments = segments or []
    zones: list[MpzpZoneResult] = []
    for result in zone_section_results:
        top_candidate = result.candidates[0] if result.candidates else None
        zone_evidence = (
            ExtractedEvidence(
                raw_value=None,
                source_text=top_candidate.source_text,
                page_number=top_candidate.page_number,
            )
            if top_candidate is not None
            else None
        )
        parameters = extract_numeric_parameters(
            result.zone_symbol, result, segments
        ) + extract_descriptive_parameters(result.zone_symbol, result, segments)
        zones.append(
            MpzpZoneResult(
                zone_symbol=result.zone_symbol,
                zone_evidence=zone_evidence,
                parameters=parameters,
            )
        )
    return zones


def validate_result(
    zones: list[MpzpZoneResult],
) -> Literal["complete", "partial", "failed"]:
    """STUB: klasyfikuje strukturalną kompletność wyniku parsera.

    Walidacja sprzeczności parametrów i reguł biznesowych pozostaje zakresem
    przyszłego zadania.
    """
    if not zones:
        return "failed"
    if all(len(zone.parameters) == 0 for zone in zones):
        return "partial"
    return "complete"
