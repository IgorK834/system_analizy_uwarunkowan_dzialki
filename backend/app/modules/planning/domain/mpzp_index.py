"""Indeks offline aktów MPZP: reguły czyste, bez bazy i sieci (MP-06, ADR-037).

Model: akt → wersja (SHA-256 dokumentu + daty z RU + ``dokumentZmieniajacy``) → strefa → wartość parametru z dowodem
→ status przeglądu. Ten moduł zawiera wyłącznie decyzje, które da się sprawdzić testem jednostkowym:

* odcisk wersji i decyzja „co zrobić z aktem po ponownym sprawdzeniu” (bez zmian / nowa wersja / unieważnienie),
* początkowy status przeglądu wartości z parsera deterministycznego i powody ``needs_review``,
* przejścia statusów przeglądu (zatwierdź / odrzuć / popraw / otwórz ponownie) z obowiązkowym uzasadnieniem,
* polityka publikacji: co analiza pokazuje bez przeglądu i jak to oznacza.

Zapis do bazy to ``mpzp_index_repository``, odczyt w analizie i zadanie wsadowe — ``app.services.mpzp_index``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Final, Literal

from app.shared.zone_symbol import zone_symbol_key

MPZP_INDEX_SCHEMA_VERSION: Final[str] = "mpzp-index/1"

ReviewStatus = Literal["auto", "auto_agreed", "needs_review", "reviewed", "rejected"]
VersionStatus = Literal["active", "superseded", "invalidated"]
QueueReason = Literal["not_in_index", "invalidated", "symbol_not_in_index", "requested", "ru_listing"]
ReviewAction = Literal["approve", "reject", "correct", "reopen"]

REVIEW_STATUSES: Final[tuple[str, ...]] = ("auto", "auto_agreed", "needs_review", "reviewed", "rejected")
VERSION_STATUSES: Final[tuple[str, ...]] = ("active", "superseded", "invalidated")
QUEUE_REASONS: Final[tuple[str, ...]] = ("not_in_index", "invalidated", "symbol_not_in_index", "requested", "ru_listing")

# Powody wpisu do kolejki przeglądu (``mpzp_index_values.review_flags``).
FLAG_CONFLICT: Final[str] = "conflict"
FLAG_LOW_CONFIDENCE: Final[str] = "low_confidence"
FLAG_SCANNED: Final[str] = "scanned"
FLAG_SCOPE_FALLBACK: Final[str] = "scope_fallback"
FLAG_AI_CANDIDATE: Final[str] = "ai_candidate"
FLAG_READINGS_DISAGREE: Final[str] = "readings_disagree"  # miejsce dla MP-07/MP-08: dwa odczyty się różnią
FLAG_REVIEW_NOT_CARRIED: Final[str] = "review_not_carried"  # wartość przejrzana w poprzedniej wersji, w nowej inna
# MP-18: teksty uchwał zmieniających (flagi niesione w ``normalization_flags`` wartości, ``app/services/mpzp_index_amendments.py``).
FLAG_AMENDED_ZONE: Final[str] = "amended_zone"
FLAG_FROM_AMENDMENT: Final[str] = "from_amendment"
FLAG_AMENDMENT_SCOPE_UNRESOLVED: Final[str] = "amendment_scope_unresolved"
FLAG_AMENDMENT_TEXT_UNAVAILABLE: Final[str] = "amendment_text_unavailable"
AMENDMENT_FLAGS: Final[tuple[str, ...]] = (
    FLAG_AMENDED_ZONE, FLAG_FROM_AMENDMENT, FLAG_AMENDMENT_SCOPE_UNRESOLVED, FLAG_AMENDMENT_TEXT_UNAVAILABLE,
)

# Powody unieważnienia wersji (``mpzp_index_versions.invalidation_reason``).
REASON_DOCUMENT_CHANGED: Final[str] = "document_changed"
REASON_AMENDMENT_ADDED: Final[str] = "amendment_added"
REASON_PARSER_CHANGED: Final[str] = "parser_changed"
REASON_ACT_DATES_CHANGED: Final[str] = "act_dates_changed"

MIN_REVIEW_REASON_LENGTH: Final[int] = 3

# Reguły eksploatacji (decyzja właściciela pkt 11): ``recheck`` co 24 h; dokument niedostępny nie unieważnia wersji — po 3
# kolejnych nieudanych próbach wersja jest „niezweryfikowana od <data ostatniego udanego sprawdzenia>”.
RECHECK_INTERVAL_HOURS: Final[float] = 24.0
UNVERIFIED_AFTER_FAILURES: Final[int] = 3
DEFAULT_LEASE_SECONDS: Final[int] = 1800


@dataclass(frozen=True)
class AmendingDocument:
    """``dokumentZmieniajacy`` z RU albo zmiana z KIMPZP — to, co po dopisaniu zmienia tekst aktu."""

    identifier: str
    effective_from: date | None = None
    # Adres tekstu uchwały zmieniającej (MP-18); nie wchodzi do odcisku zbioru zmian — ten sam akt pod innym adresem
    # nie jest nową zmianą.
    document_url: str | None = None

    def as_json(self) -> dict[str, str | None]:
        data = {"identifier": self.identifier, "effective_from": self.effective_from.isoformat() if self.effective_from else None}
        if self.document_url:
            data["document_url"] = self.document_url
        return data


@dataclass(frozen=True)
class ActIndexSpec:
    """Co wiemy o akcie, zanim pobierzemy dokument (wejście zadania wsadowego i wpisu do kolejki)."""

    act_key: str
    document_url: str
    teryt: str | None = None
    title: str | None = None
    ru_identifier: str | None = None
    kimpzp_identifier: str | None = None
    ru_dates: Mapping[str, str | None] = field(default_factory=dict)
    amending_documents: tuple[AmendingDocument, ...] = ()
    symbols_hint: tuple[str, ...] = ()

    def as_json(self) -> dict[str, Any]:
        return {
            "act_key": self.act_key,
            "document_url": self.document_url,
            "teryt": self.teryt,
            "title": self.title,
            "ru_identifier": self.ru_identifier,
            "kimpzp_identifier": self.kimpzp_identifier,
            "ru_dates": dict(self.ru_dates),
            "amending_documents": [item.as_json() for item in self.amending_documents],
            "symbols_hint": list(self.symbols_hint),
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> ActIndexSpec:
        amending = tuple(
            AmendingDocument(
                identifier=str(item["identifier"]),
                effective_from=date.fromisoformat(item["effective_from"]) if item.get("effective_from") else None,
                document_url=item.get("document_url"),
            )
            for item in data.get("amending_documents") or ()
        )
        return cls(
            act_key=str(data["act_key"]),
            document_url=str(data["document_url"]),
            teryt=data.get("teryt"),
            title=data.get("title"),
            ru_identifier=data.get("ru_identifier"),
            kimpzp_identifier=data.get("kimpzp_identifier"),
            ru_dates=dict(data.get("ru_dates") or {}),
            amending_documents=amending,
            symbols_hint=tuple(data.get("symbols_hint") or ()),
        )


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def amendments_fingerprint(amendments: Iterable[AmendingDocument]) -> str:
    """Odcisk zbioru zmian aktu — niezależny od kolejności; nowy ``dokumentZmieniajacy`` zmienia go."""
    items = sorted({(item.identifier.strip(), item.effective_from.isoformat() if item.effective_from else "") for item in amendments})
    return hashlib.sha256(_canonical(items).encode("utf-8")).hexdigest()


def version_fingerprint(document_sha256: str, amendments: Iterable[AmendingDocument], parser_version: str) -> str:
    """Odcisk wersji: skrót dokumentu + zmiany aktu + wersja parsera (zmiana parsera to nowy odczyt, nie nowy dokument)."""
    payload = {"document": document_sha256, "amendments": amendments_fingerprint(amendments), "parser": parser_version}
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


ReindexAction = Literal["new_act", "unchanged", "new_version"]


@dataclass(frozen=True)
class ReindexDecision:
    """Wynik porównania stanu obserwowanego ze stanem w indeksie.

    ``invalidate_reason`` jest ustawiony, gdy dotychczasowa aktywna wersja przestaje być prawdziwa: od tej chwili analiza
    jej nie serwuje (tor w żądaniu + kolejka), nawet jeśli odczyt nowej wersji się nie powiedzie.
    """

    action: ReindexAction
    invalidate_reason: str | None = None


def decide_reindex(
    *,
    active_document_sha256: str | None,
    active_amendments: Iterable[AmendingDocument] | None,
    active_parser_version: str | None,
    observed_document_sha256: str,
    observed_amendments: Iterable[AmendingDocument],
    parser_version: str,
    has_version: bool = True,
) -> ReindexDecision:
    """Reguły unieważnienia (ADR-037): zmiana skrótu dokumentu, nowy akt zmieniający, nowa wersja parsera.

    Kolejność ma znaczenie: zmiana dokumentu wygrywa z resztą (najsilniejszy sygnał), potem zmiany aktu, na końcu parser.
    Ten sam skrót, te same zmiany i ten sam parser to ``unchanged`` — żadnej nowej wersji (idempotencja).
    """
    if not has_version or active_document_sha256 is None:
        return ReindexDecision("new_act" if not has_version else "new_version")
    if observed_document_sha256 != active_document_sha256:
        return ReindexDecision("new_version", REASON_DOCUMENT_CHANGED)
    if amendments_fingerprint(observed_amendments) != amendments_fingerprint(active_amendments or ()):
        return ReindexDecision("new_version", REASON_AMENDMENT_ADDED)
    if parser_version != active_parser_version:
        return ReindexDecision("new_version", REASON_PARSER_CHANGED)
    return ReindexDecision("unchanged")


# --- początkowy status przeglądu --------------------------------------------------------------------------------------


def initial_review_status(parameter: Mapping[str, Any]) -> tuple[ReviewStatus, tuple[str, ...]]:
    """Status wartości zaraz po odczycie deterministycznym i powody ``needs_review``.

    Do kolejki trafiają wartości sporne: sprzeczne kandydatury, niska pewność skalibrowana, skan (OCR), zakres
    nierozstrzygnięty (``fallback``) i wartości z modelu (``ai_candidate``). Reszta to ``auto`` — pokazywana z oznaczeniem
    „odczyt automatyczny”. ``auto_agreed`` nadaje dopiero drugi, niezależny odczyt (MP-07/MP-08), więc tu nie powstaje.
    """
    flags: list[str] = []
    if parameter.get("value_kind") == "conflict":
        flags.append(FLAG_CONFLICT)
    if parameter.get("confidence_band") == "low":
        flags.append(FLAG_LOW_CONFIDENCE)
    if parameter.get("extraction_method") == "ocr":
        flags.append(FLAG_SCANNED)
    if parameter.get("scope_kind") == "fallback":
        flags.append(FLAG_SCOPE_FALLBACK)
    if parameter.get("review_status") == "ai_candidate":
        flags.append(FLAG_AI_CANDIDATE)
    normalization = set(parameter.get("normalization_flags") or ())
    flags.extend(flag for flag in AMENDMENT_FLAGS if flag in normalization)
    return ("needs_review" if flags else "auto"), tuple(flags)


# --- przegląd ----------------------------------------------------------------------------------------------------------


class ReviewError(ValueError):
    """Niedozwolona decyzja przeglądu (brak uzasadnienia, zła korekta, zły status wyjściowy)."""


@dataclass(frozen=True)
class ReviewDecision:
    to_status: ReviewStatus
    correction: Mapping[str, Any] | None = None


def decide_review(
    action: ReviewAction,
    *,
    current_status: str,
    reason: str,
    original_value: float | str | None,
    correction: Mapping[str, Any] | None = None,
) -> ReviewDecision:
    """Przejście statusu przeglądu. Uzasadnienie jest obowiązkowe; korekta zmienia tylko wartość i jednostkę.

    ``correct`` zachowuje dowód (strona, cytat, zakres znaków) — poprawiona jest wartość odczytana z tego samego
    cytatu, więc recenzent nie może „wymyślić” wartości bez dowodu. Typ wartości (liczba/tekst) musi się zgadzać.
    """
    if current_status not in REVIEW_STATUSES:
        raise ReviewError(f"Nieznany status wyjściowy: {current_status!r}.")
    if len((reason or "").strip()) < MIN_REVIEW_REASON_LENGTH:
        raise ReviewError("Decyzja przeglądu wymaga uzasadnienia.")
    if action == "approve":
        if current_status == "rejected":
            raise ReviewError("Wartość odrzucona trzeba najpierw otworzyć ponownie.")
        return ReviewDecision("reviewed")
    if action == "reject":
        return ReviewDecision("rejected")
    if action == "reopen":
        return ReviewDecision("needs_review")
    if action == "correct":
        if not correction or "normalized_value" not in correction:
            raise ReviewError("Korekta wymaga pola normalized_value.")
        new_value = correction["normalized_value"]
        if isinstance(new_value, bool) or not isinstance(new_value, (int, float, str)):
            raise ReviewError("Wartość korekty musi być liczbą albo tekstem.")
        original_numeric = isinstance(original_value, (int, float))
        new_numeric = isinstance(new_value, (int, float))
        if original_value is not None and original_numeric != new_numeric:
            raise ReviewError("Korekta musi mieć ten sam typ co odczyt (liczba albo tekst).")
        if isinstance(new_value, str) and not new_value.strip():
            raise ReviewError("Korekta tekstowa nie może być pusta.")
        clean: dict[str, Any] = {"normalized_value": new_value}
        if "unit" in correction:
            clean["unit"] = correction["unit"]
        return ReviewDecision("reviewed", clean)
    raise ReviewError(f"Nieznana akcja przeglądu: {action!r}.")


# --- polityka publikacji (decyzja do potwierdzenia przez właściciela, ADR-037 D-1) -------------------------------------

LABEL_AUTOMATIC: Final[str] = "odczyt automatyczny"
LABEL_NEEDS_REVIEW: Final[str] = "wymaga przeglądu"
LABEL_REVIEWED: Final[str] = "przeglądnięte"


@dataclass(frozen=True)
class PublicationPolicy:
    """Co analiza pokazuje z indeksu. Domyślnie: ``reviewed`` i ``auto``/``auto_agreed`` z oznaczeniem, ``needs_review``
    też, ale z oznaczeniem „wymaga przeglądu”; ``rejected`` nigdy."""

    show_needs_review: bool = True

    def is_published(self, status: str) -> bool:
        if status == "rejected":
            return False
        if status == "needs_review":
            return self.show_needs_review
        return status in {"auto", "auto_agreed", "reviewed"}


def review_label(status: str) -> str | None:
    """Oznaczenie wartości dla użytkownika; ``None`` — wartość nie jest publikowana."""
    return {
        "auto": LABEL_AUTOMATIC,
        "auto_agreed": LABEL_AUTOMATIC,
        "needs_review": LABEL_NEEDS_REVIEW,
        "reviewed": LABEL_REVIEWED,
    }.get(status)


# --- stan weryfikacji wersji (decyzja właściciela pkt 11) ---------------------------------------------------------------


def unverified_since_after_failure(
    *, failures_after: int, current: datetime | None, last_success: datetime | None, fallback: datetime
) -> datetime | None:
    """Moment, od którego wersja jest „niezweryfikowana”, po kolejnej nieudanej próbie odczytu dokumentu.

    Do ``UNVERIFIED_AFTER_FAILURES - 1`` kolejnych porażek wersja pozostaje zweryfikowana; trzecia (i każda następna) ustawia
    stan, a datą jest ostatnie UDANE sprawdzenie (``last_success``, a gdy go nie było — ``fallback``, czyli data odczytu
    wersji). Stan ustawiony wcześniej nie przesuwa się z każdą kolejną porażką. Udany odczyt zdejmuje stan w repozytorium.
    """
    if failures_after < UNVERIFIED_AFTER_FAILURES:
        return current
    return current or last_success or fallback


def verification_label(unverified_since: datetime | None) -> str | None:
    """Oznaczenie stanu dla użytkownika (``None`` — wersja zweryfikowana)."""
    return f"niezweryfikowana od {unverified_since:%Y-%m-%d}" if unverified_since is not None else None


# --- przeniesienie przeglądu na nową wersję aktu ---------------------------------------------------------------------------


def normalize_quote(quote: str | None) -> str:
    """Cytat po normalizacji spacji (ciągi białych znaków → jedna spacja); ``None`` → pusty."""
    return " ".join((quote or "").split())


def _normalize_json(value: Any) -> Any:
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, Mapping):
        return {str(key): _normalize_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_json(item) for item in value]
    return value


def canonical_conditions(conditions: Iterable[Mapping[str, Any]] | None) -> str:
    """Warunki wartości w postaci porównywalnej: bez znaczenia kolejności i krotności spacji."""
    return _canonical(sorted(_canonical(_normalize_json(item)) for item in conditions or ()))


def _same_value(left: float | str | None, right: float | str | None) -> bool:
    if isinstance(left, (int, float)) and isinstance(right, (int, float)) and not isinstance(left, bool) and not isinstance(right, bool):
        return abs(float(left) - float(right)) < 1e-9
    if isinstance(left, str) and isinstance(right, str):
        return left.strip() == right.strip()
    return left is None and right is None


def _same_unit(left: str | None, right: str | None) -> bool:
    return (left or None) == (right or None)


@dataclass(frozen=True)
class ReadingFacts:
    """Cztery cechy odczytu, od których zależy przeniesienie decyzji: wartość, jednostka, warunki i cytat."""

    value: float | str | None
    unit: str | None
    conditions: str  # ``canonical_conditions``
    quote: str  # ``normalize_quote``


@dataclass(frozen=True)
class ReviewedSnapshot:
    """Przejrzana wartość poprzedniej wersji: odczyt parsera (``original``) i wartość po korekcie recenzenta (``current``)."""

    value_id: int
    version_id: int
    zone_symbol: str
    parameter_name: str
    original: ReadingFacts
    current: ReadingFacts
    correction: Mapping[str, Any] | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    reason: str | None


CarryKind = Literal["same_reading", "matches_correction"]
_CARRY_FIELDS: Final[tuple[str, ...]] = ("value", "unit", "conditions", "quote")


def reading_differences(old: ReadingFacts, new: ReadingFacts) -> tuple[str, ...]:
    """Nazwy cech, którymi odczyt się różni (``value``, ``unit``, ``conditions``, ``quote``); puste — odczyty identyczne."""
    different: list[str] = []
    if not _same_value(old.value, new.value):
        different.append("value")
    if not _same_unit(old.unit, new.unit):
        different.append("unit")
    if old.conditions != new.conditions:
        different.append("conditions")
    if old.quote != new.quote:
        different.append("quote")
    return tuple(different)


def carry_kind(old: ReviewedSnapshot, new: ReadingFacts) -> CarryKind | None:
    """Czy decyzja ``reviewed`` poprzedniej wersji przechodzi na nowy odczyt tej samej strefy i parametru.

    Reguła (decyzja właściciela): ta sama wartość, jednostka, warunek i ten sam cytat (po normalizacji spacji). Porównanie
    dotyczy odczytu parsera (``original``): decyzja „zgodne z cytatem” albo korekta recenzenta dotyczy tego odczytu, więc
    przenosi się razem z nim. Gdy nowy parser odczytał dokładnie to, co recenzent ustalił korektą (``current``), decyzja
    też przechodzi — wartość jest już poprawna, korekty nie trzeba powielać.
    """
    if not reading_differences(old.original, new):
        return "same_reading"
    if old.correction is not None and not reading_differences(old.current, new):
        return "matches_correction"
    return None


@dataclass(frozen=True)
class CarryResolution:
    """Rozstrzygnięcie dla jednej nowej wartości: przeniesiona decyzja albo odmowa z różnicami."""

    new_index: int
    source: ReviewedSnapshot
    kind: CarryKind | None
    differences: tuple[str, ...] = ()


def resolve_review_carry(
    previous: Iterable[ReviewedSnapshot], candidates: Sequence[tuple[str, str, ReadingFacts]]
) -> list[CarryResolution]:
    """Dopasowuje przejrzane wartości poprzedniej wersji do nowych (strefa, parametr, odczyt) — jeden do jednego.

    ``candidates`` to kolejne nowe wartości jako (symbol strefy, nazwa parametru, cechy odczytu). Najpierw parują się odczyty
    identyczne, potem zgodne z korektą; każda przejrzana wartość daje decyzję najwyżej jednej nowej. Nowa wartość, której
    strefa i parametr były wcześniej przejrzane, a odczyt się nie zgadza, dostaje odmowę (``kind=None``) z różnicami wobec
    najbliższej przejrzanej wartości — taka wartość wraca do przeglądu. Nowa wartość bez przejrzanego poprzednika nie
    jest tu wymieniona (zostaje przy statusie początkowym).
    """
    by_group: dict[tuple[str, str], list[ReviewedSnapshot]] = {}
    for snapshot in previous:
        by_group.setdefault((zone_symbol_key(snapshot.zone_symbol), snapshot.parameter_name), []).append(snapshot)
    for group in by_group.values():
        group.sort(key=lambda item: item.value_id)
    resolutions: dict[int, CarryResolution] = {}
    consumed: set[int] = set()
    for wanted in ("same_reading", "matches_correction"):
        for index, (zone, parameter, facts) in enumerate(candidates):
            if index in resolutions:
                continue
            for snapshot in by_group.get((zone_symbol_key(zone), parameter), ()):
                if snapshot.value_id in consumed:
                    continue
                if carry_kind(snapshot, facts) == wanted:
                    resolutions[index] = CarryResolution(index, snapshot, wanted)  # type: ignore[arg-type]
                    consumed.add(snapshot.value_id)
                    break
    for index, (zone, parameter, facts) in enumerate(candidates):
        if index in resolutions:
            continue
        reviewed = by_group.get((zone_symbol_key(zone), parameter))
        if not reviewed:
            continue
        closest = min(reviewed, key=lambda item: (len(reading_differences(item.original, facts)), item.value_id))
        resolutions[index] = CarryResolution(index, closest, None, reading_differences(closest.original, facts))
    return [resolutions[index] for index in sorted(resolutions)]
