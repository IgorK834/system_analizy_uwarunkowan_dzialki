"""Kontrakt stanu parametrów i ustaleń opisowych strefy MPZP (MP-03, ADR-035).

Warstwa mapowania wyniku parsera na odpowiedź API. Nie zmienia parsera: korzysta wyłącznie z tego, co parser
już zwraca — parametrów strefy (nazwa, wartość, warunki, ``scope_kind``, cytat, strona) i ostrzeżeń z kodem
strefy (``ZONE_NOT_IN_DOCUMENT``, ``SCANNED_NO_OCR``, ``ZONE_SECTION_NOT_FOUND``, ``ZONE_SECTION_AMBIGUOUS`` …).

Zasada nadrzędna: ``not_stated_in_text`` wolno nadać TYLKO wtedy, gdy sekcja strefy została znaleziona i
przeczytana (parser zwrócił co najmniej jedną wartość z sekcji strefy, bez ostrzeżeń o braku albo niejednoznaczności
sekcji, tekst nie pochodzi z OCR), a parametru w niej nie ma. Przy każdej wątpliwości status to ``not_checked``
(nie przeczytano) albo ``unresolved`` (nie wiadomo, która wartość albo sekcja dotyczy strefy). Parser nie rozwiązuje
jeszcze odwołań (§, ust., rysunek planu), więc ``references_followed`` jest zawsze ``False``, a status
``on_drawing`` nie jest nadawany — czeka na odwołania (MP-09, MP-11); zob. ADR-035.

Od MP-11 parser w trybie blokowym (``v3``/``hybrid``) rozwiązuje odwołania §/ust./pkt/lit. sekcji strefy do głębokości 2
i zwraca ``MpzpZoneResult.reference_check``. Kontrakt nadaje stany DOKŁADNIE według tego, co parser zrobił:
``references_followed`` = ``True`` tylko gdy ``reference_check`` istnieje i żadne odwołanie wewnętrzne nie zostało
nierozwiązane (brak celu, kilka kandydatów, limit pracy); ``on_drawing`` — parametr bez wartości, którego rzeczownik stoi
w klauzuli z odwołaniem do rysunku planu; ``not_stated_in_text`` przy ``references_followed`` = ``True`` oznacza „nie ma
w sekcji ani w przepisach, do których sekcja odsyła”. Bez ``reference_check`` (tryb ``legacy``, strefa bez sekcji) stan
jest jak przed MP-11. Nierozwiązane odwołanie z głębokości 1 (a z głębszej — tylko gdy jego klauzula nazywa parametr)
zamienia ``not_stated_in_text`` w ``unresolved``: nie wiemy, co jest pod adresem, więc nie twierdzimy, że wartości nie ma.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Final

from app.schemas import analyze as analyze_schemas
from app.schemas import mpzp as mpzp_schemas
from app.modules.planning.domain.reference_graph import UNRESOLVED_OUTCOMES
from app.services.mpzp_zones import PARSER_TO_API_PARAMETER_MAP

# Parametry katalogu, dla których strefa zawsze niesie stan (nazwy parsera): dziewięć z katalogu ewaluacji
# (ADR-013) bez odpowiedników w płaskim kontrakcie też — brak ``setback_m`` jest informacją, nie lukę.
CATALOG_PARAMETERS: Final[tuple[str, ...]] = (
    "max_building_height_m",
    "max_storeys",
    "max_building_coverage_percent",
    "min_biologically_active_percent",
    "min_intensity",
    "max_intensity",
    "roof_angle_min_deg",
    "roof_angle_max_deg",
    "setback_m",
)

# Zapisy opisowe parsera (nie liczby): trafiają do ``descriptive_provisions``.
DESCRIPTIVE_PARAMETERS: Final[frozenset[str]] = frozenset(
    {
        "primary_use",
        "supplementary_use",
        "prohibition",
        "permission",
        "environmental_restriction",
        "parking_requirement_descriptive",
        "roof_geometry",
        "large_retail_restriction",
    }
)

PROVISION_LABELS: Final[dict[str, str]] = {
    "primary_use": "przeznaczenie podstawowe",
    "supplementary_use": "przeznaczenie uzupełniające",
    "prohibition": "zakaz",
    "permission": "dopuszczenie",
    "environmental_restriction": "ograniczenie środowiskowe",
    "parking_requirement_descriptive": "wymóg miejsc postojowych (opis)",
    "roof_geometry": "geometria dachu",
    "large_retail_restriction": "ograniczenie obiektów handlowych",
}
STATUS_LABELS: Final[dict[str, str]] = {
    "stated": "podano w uchwale",
    "not_stated_in_text": "nie podano w tekście sekcji strefy",
    "on_drawing": "do sprawdzenia na rysunku planu",
    "unresolved": "nierozstrzygnięte",
    "not_checked": "nie sprawdzono",
}

# Kody ostrzeżeń parsera dla strefy, które pozbawiają sekcji strefy (nie przeczytano jej).
SECTION_MISSING_CODES: Final[frozenset[str]] = frozenset(
    {"ZONE_NOT_IN_DOCUMENT", "SCANNED_NO_OCR", "ZONE_SECTION_NOT_FOUND"}
)
# Kody, przy których sekcja jest, ale nie wiadomo, która (albo czy poprawnie) dotyczy strefy.
SECTION_UNCERTAIN_CODES: Final[frozenset[str]] = frozenset(
    {
        "ZONE_SECTION_AMBIGUOUS",
        "ZONE_SCOPE_AMBIGUOUS",
        "ZONE_SCOPE_MULTIPLE_SECTIONS",
        "ZONE_SYMBOL_NEAR_MATCH",
        "ZONE_SYMBOL_OCR_MATCH",
    }
)
# Ostrzeżenia całego dokumentu (bez symbolu strefy), po których brak wartości nie dowodzi braku zapisu.
DOCUMENT_UNREADABLE_CODES: Final[frozenset[str]] = frozenset(
    {"OCR_FAILED", "NEEDS_OCR", "PARSER_UNEXPECTED_ERROR", "DOCUMENT_TOO_EXPENSIVE"}
)

REASON_SCANNED_NO_OCR: Final[str] = "SCANNED_NO_OCR"
REASON_ZONE_NOT_IN_DOCUMENT: Final[str] = "ZONE_NOT_IN_DOCUMENT"
REASON_SECTION_NOT_FOUND: Final[str] = "ZONE_SECTION_NOT_FOUND"
REASON_SECTION_UNCERTAIN: Final[str] = "SECTION_UNCERTAIN"
REASON_DOCUMENT_UNREADABLE: Final[str] = "DOCUMENT_UNREADABLE"
REASON_DOCUMENT_TOO_EXPENSIVE: Final[str] = "DOCUMENT_TOO_EXPENSIVE"
REASON_OCR_TEXT: Final[str] = "OCR_TEXT_UNVERIFIED"
REASON_DOCUMENT_UNAVAILABLE: Final[str] = "DOCUMENT_UNAVAILABLE"
REASON_SECTION_NOT_READ: Final[str] = "SECTION_NOT_READ"
REASON_NOT_IN_ZONE_SECTION: Final[str] = "NOT_IN_ZONE_SECTION_TEXT"
REASON_VALUE_CONFLICT: Final[str] = "VALUE_CONFLICT"
REASON_SCOPE_FALLBACK: Final[str] = "SCOPE_UNRESOLVED"
REASON_AI_CANDIDATE: Final[str] = "AI_CANDIDATE_UNVERIFIED"
REASON_CONDITIONAL_ONLY: Final[str] = "CONDITIONAL_VALUES_ONLY"
REASON_NOT_IN_SECTION_OR_REFERENCES: Final[str] = "NOT_IN_SECTION_OR_REFERENCED_TEXT"
REASON_ON_DRAWING: Final[str] = "ON_DRAWING_REFERENCE"
REASON_REFERENCE_UNRESOLVED: Final[str] = "REFERENCE_NOT_RESOLVED"

_REASON_TEXT: Final[dict[str, str]] = {
    REASON_SCANNED_NO_OCR: (
        "Dokument jest skanem bez czytelnej warstwy tekstowej, a OCR nie został użyty albo nie dał tekstu — "
        "sekcji strefy nie przeczytano. To nie znaczy, że uchwała nie ustala parametru."
    ),
    REASON_ZONE_NOT_IN_DOCUMENT: (
        "W czytelnym tekście dokumentu nie występuje symbol tej strefy — dokument może dotyczyć innego planu "
        "albo strefa jest oznaczona tylko na rysunku. Sekcji strefy nie przeczytano."
    ),
    REASON_SECTION_NOT_FOUND: (
        "Symbol strefy występuje w tekście, ale nie wyznaczono jej sekcji — parametru nie sprawdzono."
    ),
    REASON_SECTION_UNCERTAIN: (
        "Parser nie rozstrzygnął, która sekcja dokumentu dotyczy tej strefy (kilka kandydatów albo zakres "
        "wspólny) — brak wartości nie dowodzi, że uchwała jej nie podaje."
    ),
    REASON_DOCUMENT_UNREADABLE: (
        "Tekstu dokumentu nie udało się bezpiecznie odczytać (OCR niedostępny lub nieudany) — parametru nie sprawdzono."
    ),
    REASON_DOCUMENT_TOO_EXPENSIVE: (
        "Dokument przekroczył limit zasobów przetwarzania (liczba stron, rozmiar, czas albo pamięć), więc jego "
        "tekstu nie odczytano w całości — parametru nie sprawdzono. To nie znaczy, że uchwała go nie ustala."
    ),
    REASON_OCR_TEXT: (
        "Tekst dokumentu pochodzi z OCR — brak wartości może wynikać z błędu odczytu, więc nie uznajemy go za "
        "brak ustalenia w uchwale."
    ),
    REASON_DOCUMENT_UNAVAILABLE: "Dokumentu uchwały nie pobrano albo nie przypięto — parametru nie sprawdzono.",
    REASON_SECTION_NOT_READ: (
        "Parser nie zwrócił żadnego ustalenia z sekcji tej strefy — nie wiadomo, czy sekcję przeczytano; "
        "parametru nie sprawdzono."
    ),
    REASON_NOT_IN_ZONE_SECTION: (
        "Sekcja strefy została znaleziona i przeczytana, a parametru w niej nie ma. Odwołań do przepisów "
        "ogólnych i rysunku planu w tym odczycie nie rozwiązano (tryb dotychczasowy albo nierozwiązane odwołanie), więc "
        "uchwała może ustalać go gdzie indziej."
    ),
    REASON_VALUE_CONFLICT: "Uchwała podaje sprzeczne wartości tego parametru — żadna nie została wybrana.",
    REASON_SCOPE_FALLBACK: (
        "Wartość pochodzi z fragmentu o nierozstrzygniętym zakresie — nie wiadomo, czy dotyczy tej strefy."
    ),
    REASON_AI_CANDIDATE: "Wartość pochodzi wyłącznie z odczytu modelu językowego i wymaga potwierdzenia w uchwale.",
    REASON_CONDITIONAL_ONLY: (
        "Uchwała podaje wartości zależne od warunków; nie ma jednej wartości dla całej strefy."
    ),
    REASON_NOT_IN_SECTION_OR_REFERENCES: (
        "Sekcja strefy została przeczytana, a odwołania §/ust./pkt/lit., do których odsyła (do głębokości 2), zostały "
        "rozwiązane i przeczytane — parametru nie ma ani w sekcji, ani w tych miejscach. Rysunku planu parser nie czyta."
    ),
    REASON_ON_DRAWING: (
        "Klauzula o tym parametrze odsyła do rysunku planu (oznaczenia na rysunku) — wartości nie ma w tekście uchwały; "
        "parser nie odczytuje rysunku."
    ),
    REASON_REFERENCE_UNRESOLVED: (
        "Tekst odsyła do miejsca, którego parser nie rozwiązał (brak celu, kilka kandydatów albo limit pracy) — nie wiadomo, "
        "czy parametr jest ustalony pod tym adresem."
    ),
}


@dataclass(frozen=True)
class ZoneContractContext:
    """Informacje o odczycie dokumentu potrzebne do wyprowadzenia stanu (z wyniku parsera lub od wywołującego).

    ``absent_reason`` — kod powodu, gdy strefa nie ma wyniku parsera (dokument niepobrany, brak strefy w wyniku).
    """

    zone_codes: frozenset[str] = frozenset()
    document_codes: frozenset[str] = frozenset()
    absent_reason: str | None = None
    force_manual_review: bool = False
    references: mpzp_schemas.ReferenceCheck | None = None

    @property
    def references_followed(self) -> bool:
        """Czy parser rozwiązał wszystkie odwołania wewnętrzne sekcji strefy (MP-11)."""
        return self.references is not None and self.references.unresolved == 0


@dataclass(frozen=True)
class ParseContext:
    """Ostrzeżenia parsera pogrupowane per strefa i dla całego dokumentu."""

    by_zone: dict[str, frozenset[str]] = field(default_factory=dict)
    document: frozenset[str] = frozenset()

    def for_zone(
        self, zone_symbol: str, *, absent_reason: str | None = None, force_manual_review: bool = False
    ) -> ZoneContractContext:
        return ZoneContractContext(
            zone_codes=self.by_zone.get(zone_symbol, frozenset()),
            document_codes=self.document,
            absent_reason=absent_reason,
            force_manual_review=force_manual_review,
        )


def parse_context(warnings: Iterable[mpzp_schemas.MpzpParserWarning]) -> ParseContext:
    """Grupuje ostrzeżenia parsera: kod strefy trafia do swojej strefy, pozostałe do dokumentu."""
    by_zone: dict[str, set[str]] = {}
    document: set[str] = set()
    for warning in warnings:
        if warning.zone_symbol and warning.zone_symbol != "UNKNOWN":
            by_zone.setdefault(warning.zone_symbol, set()).add(warning.code)
        else:
            document.add(warning.code)
    return ParseContext({symbol: frozenset(codes) for symbol, codes in by_zone.items()}, frozenset(document))


def _stated_value(
    evidence: analyze_schemas.MpzpParameterEvidence,
    index: int,
    scope_kind: str | None,
    force_review: bool,
) -> analyze_schemas.MpzpStatedValue:
    return analyze_schemas.MpzpStatedValue(
        value=evidence.normalized_value,
        unit=evidence.unit,
        raw_value=evidence.raw_value,
        quote=evidence.evidence_text,
        page_number=evidence.page_number,
        conditions=list(evidence.conditions),
        value_kind=evidence.value_kind or "unconditional",
        scope_kind=scope_kind,  # type: ignore[arg-type]
        manual_review_required=evidence.manual_review_required or force_review,
        review_status=evidence.review_status,
        parameter_index=index,
        via_reference=evidence.via_reference,
    )


def _scope_kinds(
    parser_zone: mpzp_schemas.MpzpZoneResult | None, count: int
) -> list[str | None]:
    if parser_zone is None or len(parser_zone.parameters) != count:
        return [None] * count
    return [parameter.scope_kind for parameter in parser_zone.parameters]


def descriptive_provisions(
    parameters: Sequence[analyze_schemas.MpzpParameterEvidence],
    scope_kinds: Sequence[str | None],
    *,
    force_review: bool = False,
) -> list[analyze_schemas.MpzpDescriptiveProvision]:
    """Ustalenia opisowe w kolejności parsera; ``text`` to znormalizowana treść, ``quote`` — cytat z uchwały."""
    provisions: list[analyze_schemas.MpzpDescriptiveProvision] = []
    for index, evidence in enumerate(parameters):
        if evidence.name not in DESCRIPTIVE_PARAMETERS or evidence.normalized_value is None:
            continue
        provisions.append(
            analyze_schemas.MpzpDescriptiveProvision(
                kind=evidence.name,
                text=str(evidence.normalized_value),
                quote=evidence.evidence_text or evidence.raw_value,
                page_number=evidence.page_number,
                legal_unit_id=evidence.legal_unit_id,
                conditions=list(evidence.conditions),
                scope_kind=scope_kinds[index],  # type: ignore[arg-type]
                manual_review_required=evidence.manual_review_required or force_review,
                review_status=evidence.review_status,
                parameter_index=index,
            )
        )
    return provisions


def _section_basis(
    parameters: Sequence[analyze_schemas.MpzpParameterEvidence],
    scope_kinds: Sequence[str | None],
) -> tuple[bool, analyze_schemas.MpzpParameterEvidence | None]:
    """Czy sekcję strefy przeczytano i który zapis to dowodzi (pierwszy wg strony z sekcji strefy)."""
    in_section = [
        evidence
        for evidence, scope in zip(parameters, scope_kinds, strict=True)
        if scope in {None, "zone_section"} and evidence.normalized_value is not None and evidence.review_status is None
    ]
    if not in_section:
        return False, None
    return True, min(in_section, key=lambda item: (item.page_number is None, item.page_number or 0))


def _missing_status(
    name: str,
    context: ZoneContractContext,
    *,
    section_read: bool,
    basis: analyze_schemas.MpzpParameterEvidence | None,
    ocr_text: bool,
) -> analyze_schemas.MpzpParameterStatus:
    zone_codes = context.zone_codes
    api_field = PARSER_TO_API_PARAMETER_MAP.get(name)

    def build(
        status: analyze_schemas.MpzpParameterStatusCode, reason: str, *, with_basis: bool = False
    ) -> analyze_schemas.MpzpParameterStatus:
        return analyze_schemas.MpzpParameterStatus(
            parameter=name,
            api_field=api_field,
            status=status,
            reason_code=reason,
            reason=_REASON_TEXT[reason],
            basis_quote=(basis.evidence_text or basis.raw_value) if with_basis and basis else None,
            basis_page_number=basis.page_number if with_basis and basis else None,
            manual_review_required=context.force_manual_review,
            references_followed=context.references_followed,
        )

    def build_reference(
        status: analyze_schemas.MpzpParameterStatusCode, reason: str, item: mpzp_schemas.ZoneReference
    ) -> analyze_schemas.MpzpParameterStatus:
        return analyze_schemas.MpzpParameterStatus(
            parameter=name,
            api_field=api_field,
            status=status,
            reason_code=reason,
            reason=_REASON_TEXT[reason],
            basis_quote=item.quote,
            basis_page_number=item.page_number,
            manual_review_required=context.force_manual_review,
            references_followed=context.references_followed,
        )

    if context.absent_reason is not None:
        return build("not_checked", context.absent_reason)
    if "DOCUMENT_TOO_EXPENSIVE" in context.document_codes:
        return build("not_checked", REASON_DOCUMENT_TOO_EXPENSIVE)
    if "SCANNED_NO_OCR" in zone_codes:
        return build("not_checked", REASON_SCANNED_NO_OCR)
    if "ZONE_NOT_IN_DOCUMENT" in zone_codes:
        return build("not_checked", REASON_ZONE_NOT_IN_DOCUMENT)
    if "ZONE_SECTION_NOT_FOUND" in zone_codes:
        return build("not_checked", REASON_SECTION_NOT_FOUND)
    if context.document_codes & DOCUMENT_UNREADABLE_CODES:
        return build("not_checked", REASON_DOCUMENT_UNREADABLE)
    if zone_codes & SECTION_UNCERTAIN_CODES:
        return build("unresolved", REASON_SECTION_UNCERTAIN)
    if ocr_text or "OCR_APPLIED" in context.document_codes:
        return build("not_checked", REASON_OCR_TEXT)
    if not section_read:
        return build("not_checked", REASON_SECTION_NOT_READ)
    references = context.references
    if references is not None:
        drawing = next(
            (item for item in references.items if item.kind == "drawing" and name in item.parameters), None
        )
        if drawing is not None:
            return build_reference("on_drawing", REASON_ON_DRAWING, drawing)
        blocking = next(
            (
                item
                for item in references.items
                if item.outcome in UNRESOLVED_OUTCOMES and (item.depth <= 1 or name in item.parameters)
            ),
            None,
        )
        if blocking is not None:
            return build_reference("unresolved", REASON_REFERENCE_UNRESOLVED, blocking)
    reason = REASON_NOT_IN_SECTION_OR_REFERENCES if context.references_followed else REASON_NOT_IN_ZONE_SECTION
    return build("not_stated_in_text", reason, with_basis=True)


def _present_status(
    name: str,
    entries: list[tuple[int, analyze_schemas.MpzpParameterEvidence]],
    scope_kinds: Sequence[str | None],
    context: ZoneContractContext,
) -> analyze_schemas.MpzpParameterStatus:
    values = [
        _stated_value(evidence, index, scope_kinds[index], context.force_manual_review) for index, evidence in entries
    ]
    deterministic = [value for value in values if value.review_status is None]
    conflict = any(value.value_kind == "conflict" for value in values)
    unconditional = {value.value for value in deterministic if not value.conditions and value.value_kind != "conflict"}
    in_scope = [value for value in deterministic if value.scope_kind != "fallback"]

    status: analyze_schemas.MpzpParameterStatusCode = "stated"
    reason: str | None = None
    if conflict:
        status, reason = "unresolved", REASON_VALUE_CONFLICT
    elif not deterministic:
        status, reason = "unresolved", REASON_AI_CANDIDATE
    elif not in_scope:
        status, reason = "unresolved", REASON_SCOPE_FALLBACK
    elif not unconditional:
        # Wartości stwierdzone, każda z warunkiem: to jest ustalenie, tylko bez jednej wartości dla strefy.
        reason = REASON_CONDITIONAL_ONLY
    return analyze_schemas.MpzpParameterStatus(
        parameter=name,
        api_field=PARSER_TO_API_PARAMETER_MAP.get(name),
        status=status,
        reason_code=reason,
        reason=_REASON_TEXT[reason] if reason else None,
        values=values,
        manual_review_required=context.force_manual_review or any(value.manual_review_required for value in values),
        references_followed=context.references_followed,
    )


def parameter_statuses(
    parameters: Sequence[analyze_schemas.MpzpParameterEvidence],
    scope_kinds: Sequence[str | None],
    context: ZoneContractContext,
) -> list[analyze_schemas.MpzpParameterStatus]:
    """Stan każdego parametru katalogu oraz każdego innego parametru liczbowego, który parser zwrócił."""
    grouped: dict[str, list[tuple[int, analyze_schemas.MpzpParameterEvidence]]] = {}
    for index, evidence in enumerate(parameters):
        if evidence.name in DESCRIPTIVE_PARAMETERS or evidence.normalized_value is None:
            continue
        grouped.setdefault(evidence.name, []).append((index, evidence))
    section_read, basis = _section_basis(parameters, scope_kinds)
    ocr_text = any(evidence.extraction_method == "ocr" for evidence in parameters)
    names = list(CATALOG_PARAMETERS) + [name for name in grouped if name not in CATALOG_PARAMETERS]
    return [
        _present_status(name, grouped[name], scope_kinds, context)
        if name in grouped
        else _missing_status(name, context, section_read=section_read, basis=basis, ocr_text=ocr_text)
        for name in names
    ]


def attach_zone_contract(
    zone: analyze_schemas.MpzpZoneResult,
    parser_zone: mpzp_schemas.MpzpZoneResult | None,
    context: ZoneContractContext,
) -> analyze_schemas.MpzpZoneResult:
    """Dołącza do strefy API stan parametrów i ustalenia opisowe; pola płaskie i ``parameters`` bez zmian."""
    scope_kinds = _scope_kinds(parser_zone, len(zone.parameters))
    if parser_zone is not None and parser_zone.reference_check is not None and context.references is None:
        context = replace(context, references=parser_zone.reference_check)
    return zone.model_copy(
        update={
            "contract_version": analyze_schemas.MPZP_ZONE_CONTRACT_VERSION,
            "parameter_statuses": parameter_statuses(zone.parameters, scope_kinds, context),
            "descriptive_provisions": descriptive_provisions(
                zone.parameters, scope_kinds, force_review=context.force_manual_review
            ),
        }
    )


__all__ = [
    "CATALOG_PARAMETERS",
    "DESCRIPTIVE_PARAMETERS",
    "PROVISION_LABELS",
    "ParseContext",
    "STATUS_LABELS",
    "ZoneContractContext",
    "attach_zone_contract",
    "descriptive_provisions",
    "parameter_statuses",
    "parse_context",
]
