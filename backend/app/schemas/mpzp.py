"""Kontrakty realnego parsera dokumentów MPZP.

Uwaga: ``MpzpZoneResult`` w tym module ma INNY kształt niż
``app.schemas.analyze.MpzpZoneResult``. Tamta klasa jest płaskim, z góry
ustalonym kontraktem wczesnej odpowiedzi API. Tutaj wynik parsera przechowuje
generyczne parametry i ślad dowodowy każdej wartości. Kolizja nazw jest
świadoma; scalenie obu kontraktów wymaga przyszłego zadania integracyjnego.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer


class ExtractedEvidence(BaseModel):
    """Ślad dowodowy wartości: fragment, szerszy kontekst i numer strony."""

    raw_value: str | None = Field(
        default=None,
        description="Dokładny fragment źródłowy przed normalizacją.",
    )
    source_text: str | None = Field(
        default=None,
        description="Szerszy kontekst zawierający wyekstrahowaną wartość.",
    )
    page_number: int | None = Field(
        default=None,
        description="Numer strony; None dla materiałów bez pojęcia strony.",
    )


ConditionKind = Literal["building_type", "roof_type", "subzone", "location", "other"]
# Pola provenance wartości z modelu językowego (PV3-13); pomijane w JSON, gdy puste.
LLM_PROVENANCE_FIELDS: tuple[str, ...] = ("review_status", "model_id", "prompt_version", "response_sha256")
ValueKind = Literal["unconditional", "conditional", "conflict"]
# Ślad odwołania wartości (MP-11) jest pomijany w JSON, gdy puste: wynik bez odwołań ma bajtowo ten sam JSON co wcześniej.
REFERENCE_TRACE_FIELD: str = "via_reference"
# Obszar dowodu na obrazie strony skanu (MP-08) — pomijany w JSON, gdy pusty (wynik PDF/HTML bez zmian bajtowych).
EVIDENCE_REGION_FIELD: str = "evidence_region"
ReferenceRole = Literal["value_at_target", "scope_of_value", "exception"]
ReferenceKind = Literal["follow", "exception", "drawing"]
ReferenceOutcome = Literal[
    "followed", "target_not_found", "ambiguous_target", "cycle", "depth_exceeded", "limit_exceeded", "on_drawing"
]


class EvidenceRegion(BaseModel):
    """Prostokąt słów wartości na stronie skanu, w punktach PDF (1/72 cala) od lewego górnego rogu (MP-08)."""

    page_number: int = Field(ge=1)
    left: float = Field(ge=0)
    top: float = Field(ge=0)
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    unit: Literal["pt"] = "pt"
    method: Literal["char_span", "token_match"] = Field(
        description="``char_span`` — z zakresu znaków wartości (słowa OCR), ``token_match`` — jednoznaczne dopasowanie tokenów."
    )


class ReferenceHop(BaseModel):
    """Jedno przejście odwołania: miejsce odwołania i miejsce docelowe, oba z cytatem i stroną (MP-11)."""

    address: str | None = Field(
        default=None,
        description="Adres docelowy, np. ``§ 11 ust. 2 pkt 8`` (względny rozwiązany do bezwzględnego); brak — wyjątek bez adresu.",
    )
    from_quote: str = Field(description="Cytat miejsca odwołania (zwrot z adresem).")
    from_page: int | None = None
    from_path: str | None = Field(default=None, description="Ścieżka redakcyjna miejsca odwołania.")
    to_quote: str = Field(description="Początek tekstu miejsca docelowego (cytat).")
    to_page: int | None = None
    to_path: str | None = Field(default=None, description="Ścieżka redakcyjna miejsca docelowego.")


class ReferenceTrace(BaseModel):
    """Skąd wartość: ustalona przez odwołanie, a nie tekstem sekcji strefy (MP-11).

    ``role``: ``value_at_target`` — wartość leży w miejscu docelowym odwołania z sekcji strefy; ``scope_of_value`` —
    wartość leży w sekcji strefy, a odwołanie wskazuje, czego dotyczy (``dla obiektu, o którym mowa w pkt 3``);
    ``exception`` — wartość pochodzi z wyjątku (``z zastrzeżeniem …``) i nie jest ustaleniem bezwarunkowym.
    ``hops`` ma 1–2 elementy (głębokość rozwinięcia); wartość z odwołania ma zawsze oba cytaty.
    """

    role: ReferenceRole
    depth: int = Field(ge=1, le=2)
    hops: list[ReferenceHop] = Field(min_length=1, max_length=2)


class ZoneReference(BaseModel):
    """Odwołanie znalezione w sekcji strefy (albo w jej miejscu docelowym) i jego wynik (MP-11)."""

    kind: ReferenceKind
    outcome: ReferenceOutcome
    address: str | None = None
    quote: str
    page_number: int | None = None
    path: str | None = None
    depth: int = Field(default=1, ge=1, le=3)
    parameters: list[str] = Field(
        default_factory=list,
        description="Parametry katalogu, których rzeczownik stoi w klauzuli odwołania (dla rysunku i odwołań nierozwiązanych).",
    )
    target_paths: list[str] = Field(default_factory=list)


class ReferenceCheck(BaseModel):
    """Wynik przejścia odwołań strefy: liczniki i lista odwołań (MP-11, ``reference-graph/1.0``)."""

    version: str
    internal: int = 0
    followed: int = 0
    unresolved: int = 0
    cycles: int = 0
    depth_exceeded: int = 0
    exceptions: int = 0
    drawing: int = 0
    external_ignored: int = 0
    items: list[ZoneReference] = Field(default_factory=list)


class ValueCondition(BaseModel):
    """Warunek, od którego zależy wartość parametru (PV3-08).

    Wysokość dla dachu płaskiego i wysokość dla pozostałych budynków to dwie wartości
    warunkowe, nie sprzeczność. ``quote`` to dosłowny fragment uchwały wskazujący warunek;
    może leżeć w nagłówku nadrzędnej pozycji listy, więc nie musi należeć do ``source_text``.
    """

    kind: ConditionKind = Field(
        description="Rodzaj warunku: building_type, roof_type, subzone, location albo other."
    )
    label: str = Field(description="Znormalizowana, krótka nazwa warunku do wyświetlenia.")
    quote: str = Field(description="Dosłowny cytat z uchwały wskazujący warunek.")


class MpzpParameter(BaseModel):
    """Parametr planistyczny z płaskim śladem dowodowym i poziomem pewności."""

    name: str = Field(
        description="Identyfikator znormalizowanego parametru planistycznego.",
        json_schema_extra={"example": "max_building_height_m"},
    )
    normalized_value: float | str | None = Field(
        default=None,
        description="Znormalizowana wartość liczbowa albo kategoryczna.",
    )
    unit: str | None = Field(
        default=None,
        description="Jednostka wartości; None dla wartości tekstowych.",
    )
    raw_value: str | None = Field(
        default=None,
        description="Wartość zapisana dosłownie w dokumencie źródłowym.",
    )
    source_text: str | None = Field(
        default=None,
        description="Fragment uchwały stanowiący dowód wartości.",
    )
    page_number: int | None = Field(
        default=None,
        description="Numer strony dokumentu źródłowego.",
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Poziom pewności ekstrakcji tego parametru.",
    )
    manual_review_required: bool = Field(
        description="Czy wartość wymaga ręcznej weryfikacji.",
    )
    segment_id: str | None = Field(
        default=None, description="Segment dokumentu zawierający fragment dowodowy."
    )
    extraction_method: str | None = Field(
        default=None,
        description=(
            "Metoda ekstrakcji: pdf_text, html albo ocr (tekst dokumentu); llm_verified — wartość z "
            "modelu językowego po bramkach deterministycznych (PV3-12)."
        ),
    )
    parser_version: str | None = Field(default=None)
    document_sha256: str | None = Field(default=None)
    conflict_group_id: str | None = Field(
        default=None,
        description="Wspólne ID sprzecznych kandydatur tego samego parametru strefy.",
    )
    char_start: int | None = Field(
        default=None,
        description=(
            "Początek dopasowania wartości w tekście SUROWYM strony ``page_number`` (znaki); "
            "tylko w trybie blokowym (PV3-06)."
        ),
    )
    char_end: int | None = Field(
        default=None, description="Koniec dopasowania (wyłącznie), jak ``char_start``."
    )
    block_id: str | None = Field(
        default=None, description="Blok strefy, z którego pochodzi wartość (tryb blokowy)."
    )
    scope_kind: Literal["zone_section", "general_clause", "residual_clause", "fallback"] | None = Field(
        default=None,
        description=(
            "Zakres wartości: sekcja strefy, klauzula ogólna, klauzula resztowa albo zapas "
            "(zakres nierozstrzygnięty); ``None`` w trybie dotychczasowym."
        ),
    )
    scope_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    scope_strategy: int | None = Field(
        default=None, ge=0, le=6, description="Strategia zakresu 0–6 (Task 20.6)."
    )
    conditions: list[ValueCondition] = Field(
        default_factory=list,
        description=(
            "Warunki wartości (PV3-08); pusta lista oznacza wartość bezwarunkową. Różne warunki "
            "tego samego parametru to wartości warunkowe, nie sprzeczność."
        ),
    )
    value_kind: ValueKind = Field(
        default="unconditional",
        description=(
            "unconditional — wartość bez warunku; conditional — wartość alternatywna z warunkami; "
            "conflict — ta sama przesłanka ma kilka różnych wartości (ręczna weryfikacja)."
        ),
    )
    via_reference: ReferenceTrace | None = Field(
        default=None,
        description=(
            "Ślad odwołania (MP-11): wartość ustalona przez odwołanie §/ust./pkt/lit. (albo zawężona odwołaniem do "
            "obiektu, albo z wyjątku) z cytatem miejsca odwołania i miejsca docelowego; ``None`` — tekst sekcji strefy."
        ),
    )
    confidence_band: Literal["low", "medium", "high"] | None = Field(
        default=None,
        description=(
            "Pasmo pewności z artefaktu kalibracji (PV3-09): low/medium/high. ``None`` — wartość bez "
            "skalibrowanej pewności (zapis opisowy albo parametr poza kalibracją)."
        ),
    )
    confidence_calibration: str | None = Field(
        default=None,
        description="Identyfikator artefaktu kalibracji, z którego pochodzi ``confidence`` (wersja + skrót danych).",
    )
    confidence_features: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Cechy dowodu, z których wyliczono pewność (PV3-09): metoda ekstrakcji, jakość OCR, zakres, "
            "weryfikacja cytatu, strategia, flagi, liczba kandydatów, rodzaj wartości. Brak samooceny modelu."
        ),
    )
    extraction_strategy: str | None = Field(
        default=None,
        description=(
            "Strategia dopasowania silnika ilości (PV3-07): adjective, max_min_noun, comparative, "
            "up_to, range_from_to, range_dash, exact_word, bare, frame_setback, frame_parking."
        ),
    )
    normalization_flags: list[str] = Field(
        default_factory=list,
        description=(
            "Przeróbki zapisu wykonane przy normalizacji (PV3-07): ratio_to_percent, "
            "degree_artifact, number_word, inherited_noun, operator_implied itd. Wartość z flagą "
            "nie była zapisana dosłownie, więc ma obniżoną pewność."
        ),
    )

    # PV3-13: provenance wartości z modelu językowego. Pola są emitowane WYŁĄCZNIE dla wartości z modelu
    # (``extraction_method = llm_verified``), więc wynik trybów deterministycznych ma bajtowo ten sam JSON co
    # przed PV3-13. Wartość z modelu jest zawsze kandydatem do ręcznej weryfikacji, nigdy „verified”.
    review_status: Literal["ai_candidate"] | None = Field(
        default=None,
        description=(
            "``ai_candidate`` — wartość z modelu językowego po bramkach deterministycznych (PV3-12); "
            "brak — wartość z silnika deterministycznego."
        ),
    )
    model_id: str | None = Field(default=None, description="Model, który zaproponował wartość.")
    prompt_version: str | None = Field(default=None, description="Wersja instrukcji ekstrakcji.")
    response_sha256: str | None = Field(
        default=None, description="SHA-256 odpowiedzi modelu zapisanej w ``mpzp_llm_extractions``."
    )
    evidence_region: EvidenceRegion | None = Field(
        default=None,
        description=(
            "MP-08: obszar słów wartości na obrazie strony skanu (wycinek dla recenzenta w API przeglądu). Tylko dla "
            "wartości z OCR; pomijane w JSON, gdy puste."
        ),
    )

    @model_serializer(mode="wrap")
    def _omit_absent_llm_provenance(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if isinstance(data, dict):
            for key in (*LLM_PROVENANCE_FIELDS, REFERENCE_TRACE_FIELD, EVIDENCE_REGION_FIELD):
                if key in data and data[key] is None:
                    del data[key]
        return data


class MpzpZoneResult(BaseModel):
    """Wynik parsera jednej strefy; NIE jest ``analyze.MpzpZoneResult``.

    Parserowy kontrakt przechowuje generyczną listę parametrów z evidence,
    podczas gdy klasa w ``schemas.analyze`` ma płaskie pola odpowiedzi API.
    """

    zone_symbol: str = Field(
        description="Symbol strefy MPZP.",
        json_schema_extra={"example": "MN"},
    )
    zone_evidence: ExtractedEvidence | None = Field(
        default=None,
        description="Opcjonalny dowód identyfikacji symbolu strefy.",
    )
    parameters: list[MpzpParameter] = Field(
        default_factory=list,
        description="Parametry wyekstrahowane dla tej strefy.",
    )
    reference_check: ReferenceCheck | None = Field(
        default=None,
        description=(
            "Przejście odwołań §/ust./pkt/lit. i rysunku planu z sekcji strefy (MP-11); ``None`` — odwołań nie "
            "rozwiązywano (tryb dotychczasowy ``legacy`` albo brak sekcji strefy). Pole pomijane w JSON, gdy ``None``."
        ),
    )

    @model_serializer(mode="wrap")
    def _omit_absent_reference_check(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if isinstance(data, dict) and data.get("reference_check") is None:
            data.pop("reference_check", None)
        return data


ParserStage = Literal[
    "classify_document",
    "extract_text",
    "segment_document",
    "extract_parameters",
    "validate_result",
]


class MpzpParserWarning(BaseModel):
    """Ostrzeżenie parsera wskazujące etap i opcjonalny kontekst domenowy."""

    stage: ParserStage = Field(
        description="Etap pipeline'u, na którym powstało ostrzeżenie.",
    )
    code: str = Field(
        description="Krótki identyfikator ostrzeżenia.",
        json_schema_extra={"example": "NEEDS_OCR"},
    )
    message: str = Field(description="Czytelny komunikat dla użytkownika.")
    zone_symbol: str | None = Field(
        default=None,
        description="Symbol strefy, jeżeli ostrzeżenie jej dotyczy.",
    )
    parameter_name: str | None = Field(
        default=None,
        description="Nazwa parametru, jeżeli ostrzeżenie dotyczy wartości.",
    )
    page_number: int | None = Field(default=None)
    severity: Literal["info", "warning", "error"] = Field(
        description="Poziom istotności zgodny z WarningMessage.",
    )


class MpzpParseRequest(BaseModel):
    """Wejście przyszłego endpointu parsera; endpoint nie powstaje w tym zadaniu."""

    uchwala_url: str = Field(description="URL dokumentu MPZP do przetworzenia.")
    plan_id: str | None = Field(
        default=None,
        description="Identyfikator planu znany z etapu discovery.",
    )
    zone_symbols: list[str] = Field(
        default_factory=list,
        description="Pomocnicze symbole kandydatów z MPZP discovery.",
    )


class ParserDocumentPage(BaseModel):
    """Wewnętrzny ślad strony używany do trwałego persistence."""

    page_number: int
    text: str
    ocr_used: bool
    quality: float | None = None
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    # MP-08: etykieta jakości strony skanu (``good``/``weak``/``unreadable``) i jej miary; ``None`` dla PDF/HTML.
    quality_label: Literal["good", "weak", "unreadable"] | None = None
    quality_metrics: dict[str, float | int | None] | None = None


class ParserDocumentSegment(BaseModel):
    """Wewnętrzny ślad segmentu zachowujący stronę i identyfikator."""

    segment_id: str
    text: str
    page_number: int | None
    heading: str | None
    source: Literal["paragraph", "table"]


class ParserDocumentAudit(BaseModel):
    """Metadane umożliwiające zapis stron i jednostek bez ponownej ekstrakcji."""

    media_type: str
    extraction_method: Literal["pdf_text", "html", "ocr", "unsupported"]
    ocr_engine_version: str | None = None
    quality_score: float
    manual_review_required: bool
    pages: list[ParserDocumentPage] = Field(default_factory=list)
    segments: list[ParserDocumentSegment] = Field(default_factory=list)


class MpzpGeneralProvision(BaseModel):
    """Przepis ogólny planu: ustalenie liczbowe dla całego planu, nieprzypisane do żadnej strefy.

    Nie jest parametrem strefy: nie wchodzi do wartości, kompletności, sprzeczności, obliczeń ani kolejki przeglądu.
    """

    kind: Literal["parking", "retail_sales_area", "boundary_distance"] = Field(
        description="parking — miejsca parkingowe; retail_sales_area — powierzchnia sprzedaży; "
        "boundary_distance — odległość od granicy lub linii (także dopuszczenie, patrz quote)."
    )
    parking_for: Literal["car", "bicycle", "parking_card", "not_stated"] | None = Field(
        default=None,
        description="Czego dotyczy norma parkingowa, czytane z pozycji i zdań nadrzędnych: car — samochody, bicycle — rowery, "
        "parking_card — pojazdy z kartą parkingową, not_stated — tekst tego nie mówi. null — inny rodzaj zapisu albo "
        "analiza sprzed odczytu tego pola.",
    )
    value: float = Field(description="Wartość z tekstu; dla zakresu — dolna granica.")
    share_of: str | None = Field(
        default=None,
        description="Czego częścią jest wartość, dosłownie z tekstu. Ustawione dla udziału (unit = %) i dla proporcji miejsc "
        "do miejsc (unit = miejsca/N miejsc: „1 na N”) — takiej wartości nie pokazuje się jako liczby miejsc.",
    )
    alternative_group: int | None = Field(
        default=None,
        ge=1,
        description="Numer wariantu: pozycje aktu o tym samym numerze przepis łączy spójnikiem „lub”/„albo” i nie sumują "
        "się. Numer przy jednej pozycji — drugiego wariantu nie dało się odczytać (patrz quote). null — brak alternatywy.",
    )
    upper_value: float | None = Field(default=None, description="Górna granica zakresu; null poza zakresem.")
    bound: Literal["min", "max", "range", "unspecified"] = Field(
        description="Rodzaj granicy nazwany w tekście; unspecified — tekst jej nie nazywa."
    )
    unit: str = Field(description="Jednostka w zapisie jak w parametrach stref (np. miejsca/lokal, m2, m).")
    applies_to: str | None = Field(default=None, description="Przeznaczenie albo rodzaj zabudowy, dosłownie z tekstu.")
    basis: str | None = Field(default=None, description="Podstawa wskaźnika, dosłownie z tekstu (np. „na 1 lokal mieszkalny”).")
    context: list[str] = Field(default_factory=list, description="Zdania nadrzędne (§, ust., pkt) — od najszerszego.")
    quote: str = Field(description="Cytat pozycji, z której pochodzi wartość.")
    section_ref: str | None = Field(default=None, description="Odniesienie redakcyjne, np. „§ 14 ust. 8 pkt 1 lit. a”.")
    page_number: int | None = None
    char_start: int | None = Field(default=None, ge=0, description="Początek pozycji w surowym tekście strony.")
    char_end: int | None = Field(default=None, ge=0)
    document_sha256: str | None = None
    document_version_id: int | None = None
    legal_unit_id: int | None = None
    extraction_method: str | None = None
    parser_version: str | None = None
    manual_review_required: bool = True


class MpzpParseResult(BaseModel):
    """Zagregowany, pełny, częściowy albo nieudany wynik parsowania dokumentu."""

    plan_id: str | None = Field(default=None)
    zones: list[MpzpZoneResult] = Field(default_factory=list)
    general_provisions: list[MpzpGeneralProvision] = Field(
        default_factory=list,
        description=(
            "Przepisy ogólne planu (tryb blokowy). Pusta lista w trybie legacy i gdy nic nie rozpoznano — nie oznacza, "
            "że plan nie ma przepisów ogólnych."
        ),
    )
    status: Literal["complete", "partial", "failed"] = Field(
        description=(
            "Complete oznacza strefę z parametrem, partial strefy bez parametrów, "
            "a failed brak możliwej do wyznaczenia strefy."
        )
    )
    warnings: list[MpzpParserWarning] = Field(default_factory=list)
    conflict_flags: list[str] = Field(
        default_factory=list,
        description=(
            "Krótkie, ludzkie opisy wykrytych sprzeczności parametrów, np. "
            '"230_UMW: max_building_height_m ma sprzeczne wartości (15.0, 13.0)".'
        ),
    )
    document_audit: ParserDocumentAudit | None = Field(
        default=None,
        exclude=True,
        description=(
            "Wewnętrzny ślad persistence; nie jest elementem publicznego "
            "kontraktu odpowiedzi parsera."
        ),
    )
