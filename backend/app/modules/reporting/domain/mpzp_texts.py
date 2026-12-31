"""Teksty MPZP w raporcie PDF: wybór dokumentu, łańcuch aktów, pochodzenie wartości (ADR-035, ADR-036, ADR-037, MP-11).

Sformułowania są te same, co w interfejsie (``frontend/lib/mpzpChain.ts``, ``mpzpIndexRef.ts``, ``mpzpReference.ts``):
PDF i UI mówią to samo. Test ``tests/test_report_mpzp_texts.py`` pilnuje zgodności ze źródłami frontendu. Moduł jest czysty
(bez I/O): operuje na polach obiektów odpowiedzi, więc nie importuje schematów.
"""

from __future__ import annotations

from typing import Any, Final, Mapping

from app.shared.labels import category as labels_category

CHANNEL_LABELS: Final[dict[str, str]] = {
    "mpzp_ru": "Rejestr Urbanistyczny",
    "kimpzp": "KIMPZP",
    "municipal_wfs": "usługa planów miasta",
}

OUTCOME_LABELS: Final[dict[str, str]] = {
    "ready": "Dokument i symbol strefy ustalone",
    "document_without_symbol": "Uchwała znana, strefy działki nie ustalono",
    "no_document": "Brak adresu tekstu uchwały",
    "chain_unresolved": "Łańcuch aktów nierozstrzygnięty",
    "complementary_parts": "Akty obejmują różne części działki",
    "no_act": "Brak aktu MPZP na działce",
}

OUTCOME_MESSAGES: Final[dict[str, str]] = {
    "ready": "Wybrano akt, którego tekst jest właściwy na dzień analizy.",
    "document_without_symbol": (
        "Uchwała planu dla działki jest znana i podlinkowana, ale symbolu strefy działki nie ustalono (żadne źródło go nie "
        "podało). Parametrów nie odczytano — wskaż strefę na rysunku planu albo sprawdź uchwałę samodzielnie."
    ),
    "no_document": "Źródła wskazały plan, ale żadne nie podało adresu tekstu uchwały — parametrów nie odczytano.",
    "chain_unresolved": (
        "Na działce występuje kilka aktów, które mogą się nakładać, a dane nie rozstrzygają, który obowiązuje. Żaden tekst "
        "nie został wybrany po cichu — rozstrzygnij w uchwałach z listy poniżej."
    ),
    "complementary_parts": (
        "Akty obejmują różne części działki, więc nie ma jednego tekstu dla całej działki. Parametrów nie odczytano — "
        "sprawdź uchwałę właściwą dla interesującej Cię części."
    ),
    "no_act": "Żaden kanał nie wskazał aktu MPZP, który mógłby obowiązywać na działce.",
}

# Notki powodów łańcucha aktów i podpowiedzi odwołań pochodzą ze wspólnego słownika (kategoria ``reason``, #386):
# UI, PDF i eksporty mają jedno brzmienie, a frontend nie trzyma własnej mapy.
_CHAIN_NOTE_CODES: Final[tuple[str, ...]] = (
    "MPZP_ACT_CHAIN_UNRESOLVED",
    "MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS",
    "MPZP_ACT_TEXT_MAY_BE_AMENDED",
    "MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL",
    "MPZP_DOCUMENT_OR_SYMBOL_MISSING",
    "MPZP_ACT_NOT_IN_RU",
    "MPZP_ACT_SUPERSEDED_BY_REPEAL",
    "MPZP_ACT_REPEAL_DOCUMENT_UNMATCHED",
    "MPZP_ACT_REPEAL_PARTIAL",
    "MPZP_ACT_REPEAL_SCOPE_UNKNOWN",
    "MPZP_ACT_DOCUMENT_KIND_OTHER",
    "MPZP_RU_IN_FORCE_UNCONFIRMED",
)
_REASON_LABELS: Final[Mapping[str, str]] = labels_category("reason")
REASON_CODE_NOTES: Final[dict[str, str]] = {code: _REASON_LABELS[code] for code in _CHAIN_NOTE_CODES}

# Brzmienie przy ``MPZP_RU_IN_FORCE_UNCONFIRMED`` (RU nie odpowiedział w całości); takie samo jak w ``lib/mpzpUnconfirmed.ts``.
UNCONFIRMED_NOTE: Final[str] = _REASON_LABELS["MPZP_RU_IN_FORCE_UNCONFIRMED"]
UNCONFIRMED_PRECEDENCE_LABEL: Final[str] = "wskazany przez źródła — obowiązywanie niepotwierdzone"
UNCONFIRMED_BINDING_LABEL: Final[str] = "obowiązujący według źródła — niepotwierdzone w Rejestrze Urbanistycznym"
UNCONFIRMED_STEP_STATE_LABEL: Final[str] = "data wejścia w życie minęła — obowiązywanie niepotwierdzone"
UNCONFIRMED_READY_LABEL: Final[str] = "Dokument i symbol strefy wskazane — obowiązywanie niepotwierdzone"
UNCONFIRMED_READY_MESSAGE: Final[str] = (
    "Wybrano tekst aktu wskazanego przez źródła, ale nie potwierdzono, że obowiązuje na dzień analizy: Rejestr "
    "Urbanistyczny nie odpowiedział w pełni."
)

AMENDED_TEXT_NOTE: Final[str] = (
    "Obowiązują zmiany planu, a tekst jednolity nie jest dostępny: odczytano uchwałę bazową, więc wartości mogą być "
    "nieaktualne. Sprawdź zmiany z listy poniżej."
)

DOMINANT_TEXT_ACT_LABEL: Final[str] = "Akt, którego tekst odczytano (tylko część działki)"
DOMINANT_READY_MESSAGE: Final[str] = "Wybrano tekst aktu obejmującego przeważającą część działki — nie całą działkę."


def dominant_note(response: Any) -> str | None:
    """Zastrzeżenie aktu dominującego (``mpzp-dominant-act``) dla każdego miejsca, które pokazuje parametry MPZP."""
    state = response.mpzp_status
    selection = state.document_selection if state is not None else None
    if selection is None or selection.dominant_act is None:
        return None
    return str(selection.dominant_act.message)


STEP_ROLE_LABELS: Final[dict[str, str]] = {"plan": "Plan", "amendment": "Zmiana planu", "repeal": "Uchylenie"}
STEP_STATE_LABELS: Final[dict[str, str]] = {
    "in_force": "obowiązuje na dzień analizy",
    "not_yet_in_force": "jeszcze nie obowiązuje",
    "ended": "utracił moc",
    "date_unknown": "data wejścia w życie nieznana",
}

REVIEW_LABELS: Final[dict[str, str]] = {
    "auto": "odczyt automatyczny",
    "auto_agreed": "odczyt automatyczny",
    "needs_review": "wymaga przeglądu",
    "reviewed": "sprawdzone",
}
REVIEW_EXPLANATIONS: Final[dict[str, str]] = {
    "auto": "Wartość odczytał program z dokumentu i nikt jej jeszcze nie przejrzał.",
    "auto_agreed": (
        "Wartość odczytano automatycznie dwiema niezależnymi metodami i wyniki są zgodne; człowiek jej nie przeglądał."
    ),
    "needs_review": (
        "Dwa odczyty automatyczne różnią się albo wartość jest sporna — czeka na przegląd; nie traktuj jej jako pewnej."
    ),
    "reviewed": "Wartość potwierdził (albo poprawił) człowiek.",
}

REFERENCE_ROLE_TEXT: Final[dict[str, str]] = {
    "value_at_target": "Wartość ustalona przez odwołanie: uchwała w sekcji strefy odsyła do przepisu, w którym ją podano.",
    "scope_of_value": "Odwołanie wskazuje, czego dotyczy wartość (np. dla obiektu, o którym mowa w innym punkcie).",
    "exception": "Wartość pochodzi z wyjątku („z zastrzeżeniem…”) i nie jest ustaleniem bezwarunkowym.",
}

REASON_HINTS: Final[dict[str, str]] = {
    code: _REASON_LABELS[code]
    for code in ("ON_DRAWING_REFERENCE", "NOT_IN_SECTION_OR_REFERENCED_TEXT", "REFERENCE_NOT_RESOLVED")
}
REFERENCES_NOT_FOLLOWED_HINT: Final[str] = (
    "Odwołań (§, ust., rysunek) nie rozwiązywano — brak wartości nie dowodzi, że uchwała nie ustala jej gdzie indziej."
)

# Nazwy parametrów pochodzą ze wspólnego słownika (AU-302) — te same co w interfejsie.
PARAMETER_LABELS: Final[Mapping[str, str]] = labels_category("parameter")

DOCUMENT_URL_WITHOUT_CHANNEL: Final[str] = "nieznane"
NO_DOCUMENT_URL: Final[str] = "brak adresu tekstu"
NO_TEXT_ACT: Final[str] = "nie wybrano"
SYMBOLS_UNKNOWN: Final[str] = "nie ustalono"


def channel_name(channel: str | None) -> str | None:
    return CHANNEL_LABELS.get(channel, channel) if channel else None


def outcome_tone(outcome: str) -> str:
    return "ok" if outcome == "ready" else "warn"


def step_role_label(role: str) -> str:
    return STEP_ROLE_LABELS.get(role, role)


def step_state_label(role: str, state: str) -> str:
    if role == "repeal" and state == "in_force":
        return "obowiązuje na dzień analizy"
    return STEP_STATE_LABELS.get(state, state)


def active_amendments(steps: list[Any]) -> list[Any]:
    """Zmiany planu, które obowiązują albo mają nieznaną datę — tekst bazowy może być przez nie zmieniony."""
    return [step for step in steps if step.role == "amendment" and step.state in {"in_force", "date_unknown"}]


def text_may_be_amended(selection: Any) -> bool:
    """Akt z tekstem właściwym ma obowiązujące zmiany albo kod ``MPZP_ACT_TEXT_MAY_BE_AMENDED``."""
    if "MPZP_ACT_TEXT_MAY_BE_AMENDED" in selection.reason_codes:
        return True
    return any(
        act.is_text_act and ("MPZP_ACT_TEXT_MAY_BE_AMENDED" in act.reason_codes or active_amendments(act.steps))
        for act in selection.chain
    )


def document_channel_text(document_url: str | None, document_channel: str | None) -> str | None:
    """Kanał adresu tekstu aktu z listy aktów (``document_channel``) — „Adres tekstu: …”."""
    if not document_url:
        return None
    name = channel_name(document_channel)
    return f"Adres tekstu: {name}" if name else None


def review_label(review_status: str, review_label_from_api: str | None) -> str:
    """Etykieta z API ma pierwszeństwo; brak — stała z tabeli."""
    return (review_label_from_api or "").strip() or REVIEW_LABELS.get(review_status) or "odczyt automatyczny"


def reference_address(trace: Any) -> str | None:
    """Adres miejsca docelowego (ostatni krok) albo ``None``, gdy wyjątek nie ma adresu."""
    for hop in reversed(trace.hops):
        if hop.address:
            return hop.address  # type: ignore[no-any-return]
    return None


def reference_mark(trace: Any) -> str:
    """Krótka etykieta przy wartości, np. „z § 11 ust. 2 pkt 8” albo „z wyjątku”."""
    address = reference_address(trace)
    if trace.role == "exception":
        return f"z wyjątku ({address})" if address else "z wyjątku"
    if trace.role == "scope_of_value":
        return f"zakres wg {address}" if address else "zakres wg odwołania"
    return f"z {address}" if address else "z odwołania"


def page_text(page: int | None) -> str:
    return f"str. {page}" if page is not None else "strona nieustalona"


def reason_hint(reason_code: str | None, status: str, references_followed: bool) -> str | None:
    """Tekst dla kodu powodu; zastrzeżenie, gdy odwołań nie rozwiązywano, a brak wartości nie jest dowodem."""
    if reason_code and reason_code in REASON_HINTS:
        return REASON_HINTS[reason_code]
    if status == "not_stated_in_text" and not references_followed:
        return REFERENCES_NOT_FOLLOWED_HINT
    return None


# --- przepisy ogólne planu (parser 3.17) ----------------------------------------------------
# Te same teksty co w ``frontend/lib/mpzpGeneralProvisions.ts``.

GENERAL_PROVISIONS_HEADING: Final[str] = "Przepisy ogólne planu"
GENERAL_PROVISIONS_NOTE: Final[str] = (
    "Te zasady dotyczą całego planu i nie są przypisane do strefy działki. Ustalenia szczegółowe dla terenu mogą "
    "stanowić inaczej."
)
GENERAL_PROVISIONS_INCOMPLETE: Final[str] = (
    "Lista odczytana automatycznie może być niepełna — sprawdź każdy przepis w tekście uchwały."
)
GENERAL_PROVISION_KIND_LABELS: Final[dict[str, str]] = {
    "parking": "Miejsca parkingowe",
    "retail_sales_area": "Powierzchnia sprzedaży obiektów handlowych",
    "boundary_distance": "Odległość od granicy lub linii",
}
PARKING_FOR_LABELS: Final[dict[str, str]] = {
    "car": "samochody",
    "bicycle": "rowery",
    "parking_card": "pojazdy z kartą parkingową (osoby z niepełnosprawnościami)",
    "not_stated": "rodzaj pojazdu nie podany w przepisie",
}
GENERAL_PROVISION_BOUNDARY_NOTE: Final[str] = "Zapis może być dopuszczeniem, a nie wymogiem — rozstrzyga cytat."


GENERAL_PROVISION_ALTERNATIVE_NOTE: Final[str] = "wariant „lub” nr {group}: nie sumuje się z drugim wariantem"


def general_provision_label(provision: Any) -> str:
    """Rodzaj zapisu; przy normie parkingowej także to, czego dotyczy (brak pola w zapisie sprzed 3.18 — sam rodzaj)."""
    label = GENERAL_PROVISION_KIND_LABELS[provision.kind]
    vehicle = PARKING_FOR_LABELS.get(provision.parking_for or "")
    return f"{label} — {vehicle}" if vehicle else label


def _general_number(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def general_provision_value(provision: Any) -> str:
    """Wartość z rodzajem granicy i jednostką: „co najmniej 1,2 miejsca/lokal”, „od 5 do 10 miejsca/1000 m²”."""
    unit = provision.unit.replace("m2", "m²")
    number = _general_number(provision.value)
    # Proporcja („1 na 5 stanowisk”) nie jest liczbą miejsc; udział ma już jednostkę „%”.
    if provision.share_of and unit.startswith("miejsca/"):
        unit = "na " + unit.removeprefix("miejsca/")
    if provision.bound == "range" and provision.upper_value is not None:
        return f"od {number} do {_general_number(provision.upper_value)} {unit}"
    prefix = {"min": "co najmniej ", "max": "najwyżej "}.get(provision.bound, "")
    return f"{prefix}{number} {unit}"


def general_provision_scope(provision: Any) -> str | None:
    """Przeznaczenie, podstawa albo warunek, całość udziału i oznaczenie wariantu; ``None``, gdy całość mówi sam cytat."""
    share = f"udział liczony od: {provision.share_of}" if provision.share_of and provision.unit == "%" else None
    scope = ", ".join(part for part in (provision.applies_to, share, provision.basis) if part)
    if provision.alternative_group is not None:
        note = GENERAL_PROVISION_ALTERNATIVE_NOTE.format(group=provision.alternative_group)
        scope = f"{scope} — {note}" if scope else note
    return scope or None
