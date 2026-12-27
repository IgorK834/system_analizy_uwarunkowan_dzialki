"""Łańcuch aktów MPZP dla działki i tekst właściwy dla daty analizy (MP-05, ADR-036).

Moduł jest czystą logiką (bez sieci, bazy i XML) nad rekordami ``MpzpActRecord`` po scaleniu kanałów i ocenie
pierwszeństwa (``mpzp_acts``). Dla każdego aktu w punkcie buduje łańcuch dokumentów: plan (uchwała uchwalająca),
zmiany planu i uchylenia — z datami „obowiązuje od” i stanem na dzień analizy. Na tej podstawie wskazuje akt, którego
tekst jest właściwy na ten dzień, **tylko** gdy rozstrzygają o tym jawne sygnały danych (status, „obowiązuje do”,
dokument uchylający wskazujący inny obowiązujący akt albo jeden akt w punkcie). Przy braku rozstrzygnięcia wynik jest
listą aktów z kodem powodu — nigdy pustym wynikiem bez kodu i nigdy cichym wyborem „nowszego”.

Automatyczny wybór tekstu aktu dominującego (``mpzp-dominant-act/1.0``, ADR-036): akty obejmujące rozłączne części
działki nie mają jednego tekstu dla całości. Gdy wszystkie dane są znane, a jeden akt obejmuje co najmniej
``DOMINANT_ACT_MIN_SHARE_PCT`` procent działki, czytany jest jego tekst — wyłącznie z zastrzeżeniem, że nie dotyczy
reszty działki; wynik łańcucha pozostaje ``complementary_parts``.

Zmiany planu nie zastępują tekstu bazowego: dopóki nie istnieje tekst jednolity, tekst właściwy to uchwała
uchwalająca, a obowiązujące na dzień analizy zmiany są wymienione i oznaczone kodem ``MPZP_ACT_TEXT_MAY_BE_AMENDED``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Final, Literal, Sequence

from app.modules.planning.domain.mpzp_acts import (
    ActAmendment,
    ActChannel,
    ActLegalStatus,
    ActPrecedence,
    MPZP_ACT_REPEAL_DOCUMENT_UNMATCHED as _REPEAL_UNMATCHED,
    MPZP_ACT_REPEAL_SCOPE_UNKNOWN as _REPEAL_SCOPE_UNKNOWN,
    MpzpActRecord,
)
from app.shared.mpzp_status_text import MPZP_RU_IN_FORCE_UNCONFIRMED as _RU_UNCONFIRMED

CHAIN_RULE_VERSION: Final[str] = "mpzp-act-chain/1.1"
DOMINANT_ACT_RULE_VERSION: Final[str] = "mpzp-dominant-act/1.0"
# Próg udziału aktu dominującego [% działki]. Wartość przyjęta roboczo — NIE ustalona przez właściciela produktu
# (decyzja z 2026-12-27 mówi o akcie obejmującym „prawie całą” działkę); wymaga potwierdzenia.
DOMINANT_ACT_MIN_SHARE_PCT: Final[float] = 95.0

MPZP_ACT_CHAIN_RESOLVED: Final[str] = "MPZP_ACT_CHAIN_RESOLVED"
MPZP_ACT_CHAIN_UNRESOLVED: Final[str] = "MPZP_ACT_CHAIN_UNRESOLVED"
MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS: Final[str] = "MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS"
MPZP_ACT_CHAIN_NO_ACT: Final[str] = "MPZP_ACT_CHAIN_NO_ACT"
MPZP_ACT_TEXT_MAY_BE_AMENDED: Final[str] = "MPZP_ACT_TEXT_MAY_BE_AMENDED"
MPZP_DOMINANT_ACT_PARTIAL_COVERAGE: Final[str] = "MPZP_DOMINANT_ACT_PARTIAL_COVERAGE"

ChainOutcome = Literal["single", "resolved_by_repeal", "complementary_parts", "unresolved", "none"]
StepRole = Literal["plan", "amendment", "repeal"]
StepState = Literal["in_force", "not_yet_in_force", "ended", "date_unknown"]


@dataclass(frozen=True)
class ChainStep:
    """Jeden dokument łańcucha aktu: plan, zmiana albo uchylenie, ze stanem na dzień analizy."""

    role: StepRole
    resolution_number: str | None
    name: str | None
    document_url: str | None
    effective_from: date | None
    state: StepState
    channel: ActChannel | None = None


@dataclass(frozen=True)
class ChainAct:
    """Akt w łańcuchu: jego dokumenty, status prawny i rozstrzygnięcie reguły pierwszeństwa."""

    label: str
    resolution_number: str | None
    act_identifier: str | None
    legal_status: ActLegalStatus
    precedence: ActPrecedence
    effective_from: date | None
    effective_to: date | None
    sources: tuple[ActChannel, ...]
    text_document_url: str | None
    text_channel: ActChannel | None
    steps: tuple[ChainStep, ...]
    reason_codes: tuple[str, ...]
    is_text_act: bool = False


def _pct(value: float) -> str:
    if 0 <= value < 0.01:
        return "mniej niż 0,01%"
    if value > 99.99:
        return "ponad 99,99%"
    return f"{value:.2f}".replace(".", ",") + "%"


@dataclass(frozen=True)
class ActShare:
    label: str
    share_pct: float


@dataclass(frozen=True)
class DominantAct:
    """Akt, którego tekst wybrano, mimo że nie obejmuje całej działki (``mpzp-dominant-act/1.0``)."""

    rule_version: str
    threshold_pct: float
    label: str
    share_pct: float
    remaining_pct: float
    other_acts: tuple[ActShare, ...]
    unmatched_repeal: bool = False

    @property
    def message(self) -> str:
        """Zastrzeżenie pokazywane bez zmian w API, interfejsie, PDF i CSV."""
        others = ", ".join(f"{item.label} ({_pct(item.share_pct)} działki)" for item in self.other_acts)
        text = (
            f"Parametry MPZP dotyczą wyłącznie części działki objętej aktem {self.label} ({_pct(self.share_pct)} "
            f"działki). Nie dotyczą pozostałych {_pct(self.remaining_pct)} działki. Inne akty na działce: {others} — "
            "sprawdź je dla ich części."
        )
        if self.unmatched_repeal:
            text += (
                f" Akt {self.label} ma w danych dokument uchylający, który nie odpowiada żadnemu aktowi na działce — "
                "sprawdź, czy go nie dotyczy."
            )
        return text


def _dominant(
    participants: Sequence[MpzpActRecord], *, extent_unknown: bool
) -> tuple[MpzpActRecord, DominantAct] | None:
    """Akt dominujący albo ``None``. Każda niewiadoma (nakładanie, zasięg, zasięg uchylenia, status, odczyt RU) blokuje."""
    if extent_unknown or len(participants) < 2:
        return None
    shares: list[tuple[float, MpzpActRecord]] = []
    for item in participants:
        if (
            item.precedence != "complementary"
            or item.intersection is None
            or item.legal_status != "binding"
            or {_REPEAL_SCOPE_UNKNOWN, _RU_UNCONFIRMED} & set(item.reason_codes)
        ):
            return None
        shares.append((item.intersection.pct, item))
    share, act = max(shares, key=lambda pair: pair[0])
    if share < DOMINANT_ACT_MIN_SHARE_PCT:
        return None
    others = tuple(ActShare(act_label(item), pct) for pct, item in shares if item is not act)
    return act, DominantAct(
        rule_version=DOMINANT_ACT_RULE_VERSION,
        threshold_pct=DOMINANT_ACT_MIN_SHARE_PCT,
        label=act_label(act),
        share_pct=share,
        remaining_pct=round(max(0.0, 100.0 - share), 2),
        other_acts=others,
        unmatched_repeal=_REPEAL_UNMATCHED in act.reason_codes,
    )


@dataclass(frozen=True)
class ActChain:
    """Łańcuch aktów dla działki na dzień ``as_of`` i akt z tekstem właściwym (albo jawny brak rozstrzygnięcia)."""

    rule_version: str
    as_of: date
    outcome: ChainOutcome
    reason_code: str
    acts: tuple[ChainAct, ...]
    reason_codes: tuple[str, ...] = ()
    selected: MpzpActRecord | None = field(default=None, compare=False)
    dominant: DominantAct | None = None


def act_label(record: MpzpActRecord) -> str:
    return record.resolution_number or record.act_identifier or record.title or "akt bez numeru"


def usable_text_url(record: MpzpActRecord) -> str | None:
    """Adres tekstu planu: uchwała o przystąpieniu nie jest tekstem planu, więc nie jest adresem tekstu."""
    if record.document_kind == "commencement":
        return None
    return record.document_url


def _step_state(effective_from: date | None, as_of: date, *, ended_on: date | None = None) -> StepState:
    if ended_on is not None and ended_on <= as_of:
        return "ended"
    if effective_from is None:
        return "date_unknown"
    return "in_force" if effective_from <= as_of else "not_yet_in_force"


def _amendment_step(item: ActAmendment, role: StepRole, as_of: date) -> ChainStep:
    return ChainStep(
        role=role,
        resolution_number=item.resolution_number,
        name=item.name,
        document_url=item.document_url,
        effective_from=item.effective_from,
        state=_step_state(item.effective_from, as_of),
        channel=item.source,
    )


def _steps(record: MpzpActRecord, as_of: date) -> tuple[ChainStep, ...]:
    steps = [
        ChainStep(
            role="plan",
            resolution_number=record.resolution_number,
            name=record.title,
            document_url=usable_text_url(record),
            effective_from=record.effective_from,
            state=_step_state(record.effective_from, as_of, ended_on=record.effective_to),
            channel=record.document_channel,
        )
    ]
    steps.extend(_amendment_step(item, "amendment", as_of) for item in record.amendments)
    steps.extend(_amendment_step(item, "repeal", as_of) for item in record.repeals)
    return tuple(steps)


def amendments_in_force(steps: Sequence[ChainStep]) -> list[ChainStep]:
    """Zmiany planu obowiązujące na dzień analizy albo o nieznanej dacie (ostrożnie: mogą zmieniać tekst bazowy)."""
    return [step for step in steps if step.role == "amendment" and step.state in {"in_force", "date_unknown"}]


def _chain_act(record: MpzpActRecord, as_of: date, *, is_text_act: bool) -> ChainAct:
    steps = _steps(record, as_of)
    codes = list(record.reason_codes)
    if is_text_act and amendments_in_force(steps):
        codes.append(MPZP_ACT_TEXT_MAY_BE_AMENDED)
    return ChainAct(
        label=act_label(record),
        resolution_number=record.resolution_number,
        act_identifier=record.act_identifier,
        legal_status=record.legal_status,
        precedence=record.precedence,
        effective_from=record.effective_from,
        effective_to=record.effective_to,
        sources=record.sources,
        text_document_url=usable_text_url(record),
        text_channel=record.document_channel if usable_text_url(record) else None,
        steps=steps,
        reason_codes=tuple(dict.fromkeys(codes)),
        is_text_act=is_text_act,
    )


def build_act_chain(
    records: Sequence[MpzpActRecord],
    as_of: date,
    *,
    allow_dominant: bool = True,
    extent_unknown: bool = False,
) -> ActChain:
    """Łańcuch aktów (po ``apply_precedence``) i tekst właściwy na dzień ``as_of``.

    ``single`` — jeden akt w punkcie; ``resolved_by_repeal`` — jeden akt po jawnym uchyleniu pozostałych dokumentem
    uchylającym; ``complementary_parts`` — kilka aktów obejmujących rozłączne części działki (brak jednego tekstu);
    przy ``complementary_parts`` tekst aktu dominującego jest wskazany w ``selected``/``dominant`` (patrz ``_dominant``);
    ``allow_dominant=False`` wyłącza tę regułę (np. strefy z lokalnego wektora), a ``extent_unknown`` mówi, że istnieje
    akt o nieznanym zasięgu;
    ``unresolved`` — akty mogą się nakładać i dane nie rozstrzygają, który obowiązuje; ``none`` — brak aktu, który
    może obowiązywać (lista zawiera ewentualne akty bez mocy).
    """
    participants = [
        item for item in records if item.in_force_candidate and item.precedence != "superseded"
    ]
    selected: MpzpActRecord | None = None
    dominant: DominantAct | None = None
    outcome: ChainOutcome
    if not participants:
        outcome, code = "none", MPZP_ACT_CHAIN_NO_ACT
    elif any(item.precedence == "unresolved" for item in participants):
        outcome, code = "unresolved", MPZP_ACT_CHAIN_UNRESOLVED
    elif len(participants) > 1:
        outcome, code = "complementary_parts", MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS
        found = _dominant(participants, extent_unknown=extent_unknown) if allow_dominant else None
        if found is not None:
            selected, dominant = found
    else:
        selected = participants[0]
        has_superseded = any(item.precedence == "superseded" for item in records)
        outcome = "resolved_by_repeal" if has_superseded else "single"
        code = MPZP_ACT_CHAIN_RESOLVED
    acts = tuple(_chain_act(item, as_of, is_text_act=item is selected) for item in records)
    codes: list[str] = [code]
    if dominant is not None:
        codes.append(MPZP_DOMINANT_ACT_PARTIAL_COVERAGE)
    for item in acts:
        if item.is_text_act:
            codes.extend(c for c in item.reason_codes if c == MPZP_ACT_TEXT_MAY_BE_AMENDED)
    return ActChain(
        rule_version=CHAIN_RULE_VERSION,
        as_of=as_of,
        outcome=outcome,
        reason_code=code,
        acts=acts,
        reason_codes=tuple(dict.fromkeys(codes)),
        selected=selected,
        dominant=dominant,
    )
