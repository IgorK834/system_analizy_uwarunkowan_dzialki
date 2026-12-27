"""Kandydat dokumentu MPZP i symbole stref z odkrycia kanałów — czysta funkcja bez bazy i sieci (MP-05, ADR-036).

Z wyniku scalenia kanałów (``MpzpActsResolution``: RU + KIMPZP) wyznacza jedno rozstrzygnięcie dla toru dokumentu:

* **adres tekstu**: RU (akt przecinający działkę → dokument uchwalający → ``lacze``), a gdy RU nie ma aktu albo
  łącza — KIMPZP; rekord niesie kanał, który dał adres (``url_channel``);
* **symbole stref**: RU ich nie podaje; pochodzą z KIMPZP (symbole aktu), z wektora gminy albo z ręcznego wyboru
  (te dwa ostatnie poza tym modułem). Gdy symbolu brak, a dokument jest, wynik to ``document_without_symbol`` z
  jawnym kodem — strefa bez symbolu nie udaje odczytu (ADR-035);
* **akt**: łańcuch (``mpzp_act_chain``) wskazuje akt z tekstem właściwym na dzień analizy tylko wtedy, gdy rozstrzygają
  jawne sygnały danych; inaczej ``chain_unresolved``/``complementary_parts`` z listą aktów i kodem. Wyjątek: akt
  dominujący (``mpzp-dominant-act/1.0``) — jego tekst jest czytany z zastrzeżeniem o pozostałej części działki.

Tę funkcję wywołuje orkiestrator (``_analyze_mpzp_best_effort``) i ewaluator lejka (``scripts/mpzp_parcel_funnel``),
więc ewaluator mierzy ten sam kod, a nie jego kopię.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Final, Literal

from app.modules.planning.domain.mpzp_act_chain import (
    MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS,
    MPZP_ACT_CHAIN_UNRESOLVED,
    MPZP_ACT_TEXT_MAY_BE_AMENDED,
    MPZP_DOMINANT_ACT_PARTIAL_COVERAGE,
    ActChain,
    ChainAct,
    act_label,
    build_act_chain,
    usable_text_url,
)
from app.modules.planning.domain.mpzp_acts import (
    MPZP_ACT_REPEAL_PARTIAL,
    ActChannel,
    MpzpActRecord,
    ru_repository_document_id,
)
from app.modules.planning.domain.mpzp_status import derive_mpzp_status

if TYPE_CHECKING:  # pragma: no cover - tylko typy; moduł nie importuje usług w czasie działania
    from app.services.mpzp_acts import MpzpActsResolution

MPZP_DOCUMENT_OR_SYMBOL_MISSING: Final[str] = "MPZP_DOCUMENT_OR_SYMBOL_MISSING"
MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL: Final[str] = "MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL"
MPZP_NOT_FOUND: Final[str] = "MPZP_NOT_FOUND"
MPZP_NO_ACT_AT_PARCEL: Final[str] = "MPZP_NO_ACT_AT_PARCEL"
MPZP_ONLY_NON_BINDING_ACTS: Final[str] = "MPZP_ONLY_NON_BINDING_ACTS"

CandidateOutcome = Literal[
    "ready", "document_without_symbol", "no_document", "chain_unresolved", "complementary_parts", "no_act"
]
CandidateSeverity = Literal["info", "warning"]


@dataclass(frozen=True)
class CandidateWarning:
    """Ostrzeżenie z kodem zwracane razem z kandydatem (orkiestrator zamienia je na ``WarningMessage``)."""

    code: str
    message: str
    severity: CandidateSeverity = "warning"


@dataclass(frozen=True)
class DocumentCandidate:
    """Rozstrzygnięcie toru dokumentu dla działki.

    ``gate_code`` to kod, dla którego tor dokumentu się zatrzymuje (``None`` = ``ready``: jest adres i symbol).
    Dla ``no_act`` jest to kod stanu MPZP (``MPZP_NO_ACT_AT_PARCEL``, ``MPZP_SOURCE_UNAVAILABLE``, …), dla pozostałych
    — kod łańcucha albo brakującego dokumentu/symbolu. ``act`` to akt z tekstem właściwym (gdy rozstrzygnięty).
    """

    outcome: CandidateOutcome
    gate_code: str | None
    chain: ActChain
    as_of: date
    act: MpzpActRecord | None = None
    plan_id: str | None = None
    url: str | None = None
    url_channel: ActChannel | None = None
    symbols: tuple[str, ...] = ()
    symbols_channel: ActChannel | Literal["municipal_wfs"] | None = None
    reason_codes: tuple[str, ...] = ()
    message: str | None = None

    @property
    def act_selected(self) -> bool:
        return self.act is not None

    @property
    def ready(self) -> bool:
        return self.outcome == "ready"

    def warnings(self) -> list[CandidateWarning]:
        """Ostrzeżenia, które tor dokumentu zwraca zamiast pustego wyniku (kod + wyjaśnienie)."""
        found: list[CandidateWarning] = []
        if self.chain.dominant is not None:
            found.append(CandidateWarning(MPZP_DOMINANT_ACT_PARTIAL_COVERAGE, self.chain.dominant.message))
        if self.outcome in {"chain_unresolved", "complementary_parts", "no_document", "document_without_symbol"}:
            found.append(CandidateWarning(self.gate_code or "", self.message or ""))
        elif self.outcome == "no_act" and self.gate_code == MPZP_ONLY_NON_BINDING_ACTS:
            found.append(CandidateWarning(self.gate_code, self.message or ""))
        if self.act is not None and MPZP_ACT_TEXT_MAY_BE_AMENDED in self.reason_codes:
            found.append(
                CandidateWarning(
                    MPZP_ACT_TEXT_MAY_BE_AMENDED,
                    _amendment_message(self.act, self.chain),
                )
            )
        return found


def _amendment_message(act: MpzpActRecord, chain: ActChain) -> str:
    chain_act = next((item for item in chain.acts if item.is_text_act), None)
    names = (
        ", ".join(
            step.resolution_number or step.name or "zmiana bez numeru"
            for step in (chain_act.steps if chain_act else ())
            if step.role == "amendment" and step.state in {"in_force", "date_unknown"}
        )
        or "zmiany planu"
    )
    return (
        f"Do planu {act_label(act)} wskazano zmiany: {names}. Odczytano tekst uchwały uchwalającej; tekst jednolity "
        "nie jest dostępny, więc wartości mogą być zmienione przez zmiany planu — sprawdź je w uchwałach zmieniających."
    )


def _channels_label(sources: tuple[ActChannel, ...]) -> str:
    labels = {"mpzp_ru": "RU", "kimpzp": "KIMPZP"}
    return "+".join(labels[item] for item in sources) or "?"


def _act_line(item: ChainAct) -> str:
    since = f", obowiązuje od {item.effective_from.isoformat()}" if item.effective_from else ""
    return f"{item.label} ({_channels_label(item.sources)}{since})"


def _list_acts(chain: ActChain) -> str:
    return "; ".join(_act_line(item) for item in chain.acts if item.legal_status in {"binding", "unknown"})


def _partial_repeal_note(chain: ActChain) -> str:
    """Akt z dokumentem uchylającym, który działa tylko na części obszaru — inaczej czytelnik uznałby go za uchylony."""
    names = [item.label for item in chain.acts if MPZP_ACT_REPEAL_PARTIAL in item.reason_codes]
    if not names:
        return ""
    return (
        f" Uchwała wskazana jako uchylająca {', '.join(names)} obejmuje tylko część obszaru, więc poza tą częścią "
        "ten akt nie jest uznany za uchylony."
    )


def _symbols_for(resolution: MpzpActsResolution, act: MpzpActRecord) -> tuple[tuple[str, ...], ActChannel | None]:
    """Symbole stref z KIMPZP dla wybranego aktu (RU ich nie podaje); bez dopasowanego aktu KIMPZP — brak."""
    if act.kimpzp is None:
        return (), None
    symbols = list(act.kimpzp.zone_symbols)
    kimpzp_in_force = [item for item in resolution.records if item.kimpzp is not None and item.in_force_candidate]
    if len(kimpzp_in_force) == 1:
        # Jeden obowiązujący akt KIMPZP: wszystkie symbole z odkrycia należą do niego (także te bez przypisania do aktu).
        symbols.extend(resolution.kimpzp_zone_symbols)
    unique = tuple(dict.fromkeys(symbols))
    return unique, ("kimpzp" if unique else None)


def select_document_candidate(
    resolution: MpzpActsResolution, *, as_of: date | None = None
) -> DocumentCandidate:
    """Wyznacza adres dokumentu, jego kanał, symbole stref i powód zatrzymania toru (czysta funkcja)."""
    day = as_of or resolution.as_of or datetime.now(timezone.utc).date()
    chain = build_act_chain(
        resolution.records,
        day,
        allow_dominant=not (resolution.has_local_zones or resolution.in_force_unconfirmed),
        # Akt z RU, który mógłby obowiązywać, ale nie ma użytecznej granicy: nie wiadomo, jaką część działki obejmuje.
        extent_unknown=any(
            item.reason == "geometry_unusable" and item.legal_status in {"binding", "unknown"}
            for item in resolution.rejected
        ),
    )
    if chain.outcome == "unresolved":
        return DocumentCandidate(
            outcome="chain_unresolved",
            gate_code=MPZP_ACT_CHAIN_UNRESOLVED,
            chain=chain,
            as_of=day,
            reason_codes=chain.reason_codes,
            message=(
                f"W punkcie działki wskazano akty MPZP bez rozstrzygnięcia: {_list_acts(chain)}. Dane nie rozstrzygają, "
                "który z nich obowiązuje na działce (późniejsza data nie rozstrzyga), więc system nie wybiera tekstu "
                "automatycznie — ustal w uchwałach, który akt rozstrzyga o przeznaczeniu."
                + _partial_repeal_note(chain)
            ),
        )
    if chain.outcome == "complementary_parts" and chain.selected is None:
        return DocumentCandidate(
            outcome="complementary_parts",
            gate_code=MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS,
            chain=chain,
            as_of=day,
            reason_codes=chain.reason_codes,
            message=(
                f"Działkę obejmuje kilka aktów MPZP, każdy w innej jej części: {_list_acts(chain)}. Odczyt parametrów "
                "wymaga wskazania części działki i aktu — wynik zawiera listę aktów bez automatycznego wyboru tekstu."
                + _partial_repeal_note(chain)
            ),
        )
    if chain.outcome == "none":
        decision = derive_mpzp_status(
            channels=resolution.channels, acts=resolution.records, has_zones=False, manual_zone_required=False
        )
        non_binding = decision.reason_code == MPZP_ONLY_NON_BINDING_ACTS
        return DocumentCandidate(
            outcome="no_act",
            gate_code=decision.reason_code,
            chain=chain,
            as_of=day,
            reason_codes=decision.reason_codes,
            message=(
                "Wskazane akty MPZP nie obowiązują na dzień analizy (projekt albo utrata mocy): "
                + "; ".join(_act_line(item) for item in chain.acts)
                + ". Tekst żadnego z nich nie został odczytany."
                if non_binding
                else None
            ),
        )
    act = chain.selected
    assert act is not None
    url = usable_text_url(act)
    symbols, symbols_channel = _symbols_for(resolution, act)
    if not symbols and resolution.municipal_zone_symbols:
        symbols, symbols_channel = resolution.municipal_zone_symbols, "municipal_wfs"
    plan = f"plan {act.resolution_number}" if act.resolution_number else "plan bez numeru uchwały"
    codes = tuple(dict.fromkeys([*chain.reason_codes, *act.reason_codes]))
    common = {
        "chain": chain,
        "as_of": day,
        "act": act,
        "plan_id": act.resolution_number,
        "url": url,
        "url_channel": act.document_channel if url else None,
        "symbols": symbols,
        "symbols_channel": symbols_channel,
        "reason_codes": codes,
    }
    if not url:
        missing = "linku do tekstu uchwały ani symbolu strefy" if not symbols else "linku do tekstu uchwały"
        lookup = act.document_lookup
        # Szukanie po numerze (Task 28.10): wynik z kodem przyczyny zastępuje milczące „brak linku”.
        lookup_note = f" Szukanie uchwały po numerze: {lookup.message}" if lookup is not None else ""
        page = next((link for link in act.match_links if ru_repository_document_id(link)), None)
        if page is not None:
            lookup_note += f" Tekst aktu w repozytorium RU można otworzyć ręcznie: {page}"
        return DocumentCandidate(
            outcome="no_document",
            gate_code=MPZP_DOCUMENT_OR_SYMBOL_MISSING,
            message=(
                f"Wskazano {plan} ({_channels_label(act.sources)}), ale nie podano {missing} — ani Rejestr "
                "Urbanistyczny, ani KIMPZP. Parametry strefy nie zostały ustalone — sprawdź rysunek i tekst planu."
                + lookup_note
            ),
            **common,  # type: ignore[arg-type]
        )
    if not symbols:
        return DocumentCandidate(
            outcome="document_without_symbol",
            gate_code=MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL,
            message=(
                f"Wskazano {plan} i adres jego tekstu (kanał: {_channels_label((act.document_channel,)) if act.document_channel else '?'}), "
                "ale żadne źródło nie podało symbolu strefy działki (Rejestr Urbanistyczny nie zawiera wydzieleń stref, "
                "a KIMPZP ich tu nie zwróciło). Parametry strefy nie zostały odczytane — wskaż symbol z rysunku planu."
            ),
            **common,  # type: ignore[arg-type]
        )
    return DocumentCandidate(outcome="ready", gate_code=None, **common)  # type: ignore[arg-type]
