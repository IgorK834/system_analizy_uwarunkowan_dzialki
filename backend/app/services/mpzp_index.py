"""Indeks offline aktów MPZP: zadanie wsadowe, odczyt w analizie, kolejka indeksowania (MP-06, ADR-037).

* ``index_act`` — dla aktu pobiera dokument (wstrzykiwany ``fetcher``), porównuje odcisk wersji z aktywną wersją w indeksie
  (``decide_reindex``) i dopiero przy zmianie parsuje WSZYSTKIE strefy aktu parserem deterministycznym (``v3``, bez modelu).
  Ten sam skrót dokumentu, te same zmiany aktu i ten sam parser = brak nowej wersji (idempotencja).
* ``read_indexed_act`` — odtwarza z indeksu wynik parsera w tym samym kształcie co tor w żądaniu (``MpzpParseResult``), więc
  mapowanie na strefy API i kontrakt stanu parametrów (ADR-035) są jednym kodem dla obu torów.
* ``annotate_zone_with_index`` — dokłada do strefy API ``index_ref`` (wersja aktu, data odczytu, status przeglądu).

Brak sieci i modeli w odczycie; zapis wsadowy używa tylko ``fetcher`` i ``parser``, które testy podstawiają.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import socket
import uuid
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Final

from sqlalchemy.orm import Session

from app.core.settings import settings
from app.modules.planning.domain.amendment_scope import AMENDMENT_SCOPE_VERSION
from app.modules.planning.domain.mpzp_acts import MpzpActRecord
from app.modules.planning.domain.mpzp_index import (
    DEFAULT_LEASE_SECONDS,
    FLAG_REVIEW_NOT_CARRIED,
    RECHECK_INTERVAL_HOURS,
    ActIndexSpec,
    AmendingDocument,
    CarryResolution,
    PublicationPolicy,
    QueueReason,
    ReadingFacts,
    ReviewAction,
    ReviewedSnapshot,
    ReviewError,
    canonical_conditions,
    decide_reindex,
    decide_review,
    initial_review_status,
    normalize_quote,
    resolve_review_carry,
    review_label,
    verification_label,
    version_fingerprint,
)
from app.modules.planning.domain.mpzp_index_symbols import SkippedSymbol, select_index_symbols
from app.modules.planning.infrastructure.mpzp_index_repository import (
    IndexedVersion,
    IndexedZone,
    JournalEntry,
    PostgresMpzpIndexRepository,
    ValueToStore,
    VersionToStore,
    ZoneToStore,
)
from app.schemas import analyze as analyze_schemas
from app.schemas import mpzp as mpzp_schemas
from app.schemas.source import SourceMetadata, WarningMessage
from app.services.mpzp_contract import attach_zone_contract, parse_context
from app.services.mpzp_fetch import DocumentBlob, fetch_mpzp_document
from app.services.mpzp_index_amendments import AMENDMENTS_READ, apply_amendments, read_amendments
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_parser_blocks import MPZP_PARSER_VERSION_BLOCKS
from app.services.mpzp_zones import DocumentEvidenceContext, map_parser_zone_to_analyze_response
from app.shared.zone_symbol import same_zone_symbol

logger = logging.getLogger(__name__)

INDEX_PARSER_MODE: Final[str] = "v3"
INDEX_AMENDMENTS_APPLIED: Final[str] = "MPZP_INDEX_AMENDMENTS_APPLIED"
# Wersja odczytu indeksu = parser trybu blokowego + zakres uchwał zmieniających (MP-18): zmiana którejkolwiek unieważnia wersje.
INDEX_PARSER_VERSION: Final[str] = f"{MPZP_PARSER_VERSION_BLOCKS}+{AMENDMENT_SCOPE_VERSION}"
UNKNOWN_ZONE: Final[str] = "UNKNOWN"

Fetcher = Callable[[str], Awaitable[DocumentBlob]]
Parser = Callable[..., Awaitable[mpzp_schemas.MpzpParseResult]]


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- zadanie wsadowe -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class IndexOutcome:
    act_key: str
    action: str  # new_act | new_version | unchanged | reactivated | failed
    version_id: int | None = None
    invalidated_reason: str | None = None
    zones: int = 0
    values: int = 0
    needs_review: int = 0
    error: str | None = None
    # Przyrost 2: porażki odczytu (decyzja pkt 11), symbole pominięte jako fragmenty, przeniesione przeglądy.
    consecutive_failures: int = 0
    unverified_since: datetime | None = None
    skipped_symbols: int = 0
    skipped_symbol_list: tuple[str, ...] = ()
    reviews_carried: int = 0
    reviews_not_carried: int = 0


def document_sha256(blob: DocumentBlob) -> str:
    return hashlib.sha256(blob.content).hexdigest()


def _numeric(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def build_zones_to_store(
    result: mpzp_schemas.MpzpParseResult, source: SourceMetadata, *, skip: Iterable[str] = ()
) -> list[ZoneToStore]:
    """Strefy wyniku parsera → wiersze indeksu, z migawką kontraktu stanu parametrów (ADR-035) i statusem przeglądu.

    ``skip`` — symbole pominięte w indeksie (fragmenty symboli złożonych, ``select_index_symbols``).
    """
    context = parse_context(result.warnings)
    skipped = {item for item in skip}
    zones: list[ZoneToStore] = []
    for parser_zone in result.zones:
        if parser_zone.zone_symbol == UNKNOWN_ZONE or parser_zone.zone_symbol in skipped:
            continue
        mapped, _skipped = map_parser_zone_to_analyze_response(parser_zone, 0.0, source, evidence=None)
        with_contract = attach_zone_contract(mapped, parser_zone, context.for_zone(parser_zone.zone_symbol))
        statuses = [item.model_dump(mode="json") for item in with_contract.parameter_statuses or []]
        status_by_name = {item["parameter"]: item["status"] for item in statuses}
        values: list[ValueToStore] = []
        for parameter in parser_zone.parameters:
            review_status, flags = initial_review_status(parameter.model_dump(mode="json"))
            values.append(
                ValueToStore(
                    parameter_name=parameter.name,
                    payload=parameter.model_dump(mode="json"),
                    review_status=review_status,
                    review_flags=flags,
                    contract_status=status_by_name.get(parameter.name, "descriptive"),
                    value_number=_numeric(parameter.normalized_value),
                    value_text=parameter.normalized_value if isinstance(parameter.normalized_value, str) else None,
                    unit=parameter.unit,
                    raw_value=parameter.raw_value,
                    conditions=[item.model_dump(mode="json") for item in parameter.conditions],
                    value_kind=parameter.value_kind,
                    page_number=parameter.page_number,
                    quote=parameter.source_text,
                    char_start=parameter.char_start,
                    char_end=parameter.char_end,
                    block_id=parameter.block_id,
                    scope_kind=parameter.scope_kind,
                    confidence=parameter.confidence,
                )
            )
        zones.append(
            ZoneToStore(
                zone_symbol=parser_zone.zone_symbol,
                zone_payload=parser_zone.model_dump(mode="json", exclude={"parameters"}),
                parameter_statuses=statuses,
                values=values,
            )
        )
    return zones


async def _parse_all_zones(
    blob: DocumentBlob, spec: ActIndexSpec, parser: Parser, ocr_provider: object | None
) -> mpzp_schemas.MpzpParseResult:
    """Odkrywa symbole w dokumencie (``zone_symbols=[]``); symbole z podpowiedzi, których nie odkryto, dodaje drugim przebiegiem."""
    result = await parser(blob, [], ocr_provider, mode=INDEX_PARSER_MODE)
    discovered = [zone.zone_symbol for zone in result.zones if zone.zone_symbol != UNKNOWN_ZONE]
    missing = [hint for hint in spec.symbols_hint if not any(same_zone_symbol(hint, found) for found in discovered)]
    if missing:
        result = await parser(blob, [*discovered, *missing], ocr_provider, mode=INDEX_PARSER_MODE)
    return result


def select_symbols_for_index(
    result: mpzp_schemas.MpzpParseResult, spec: ActIndexSpec
) -> tuple[SkippedSymbol, ...]:
    """Symbole odkryte w akcie, których indeks nie bierze (fragmenty symboli złożonych); puste, gdy brak tekstu dokumentu.

    Tekst pochodzi ze śladu dokumentu parsera (``document_audit.pages``). Symbole z podpowiedzi analizy (``symbols_hint``)
    są chronione. Filtr nie zmienia słownika symboli ani parsera — to warstwa indeksu (polecenie właściciela).
    """
    audit = result.document_audit
    if audit is None or not audit.pages:
        return ()
    text = "\n".join(page.text for page in audit.pages)
    symbols = [zone.zone_symbol for zone in result.zones if zone.zone_symbol != UNKNOWN_ZONE]
    return select_index_symbols(text, symbols, protected=spec.symbols_hint).skipped


_FIELD_NAMES_PL: Final[dict[str, str]] = {"value": "wartością", "unit": "jednostką", "conditions": "warunkami", "quote": "cytatem"}


def _reading_facts(value: ValueToStore) -> ReadingFacts:
    payload = value.payload
    return ReadingFacts(
        value=payload.get("normalized_value"),
        unit=payload.get("unit"),
        conditions=canonical_conditions(payload.get("conditions")),
        quote=normalize_quote(payload.get("source_text")),
    )


def _with_correction(value: ValueToStore, correction: dict[str, Any] | None) -> ValueToStore:
    """Kolumny wartości po przeniesionej korekcie (jak ``apply_review``): wartość i jednostka recenzenta, dowód bez zmian."""
    if not correction:
        return value
    number = correction["normalized_value"]
    return replace(
        value,
        value_number=float(number) if isinstance(number, (int, float)) and not isinstance(number, bool) else None,
        value_text=number if isinstance(number, str) else None,
        unit=correction.get("unit") if correction.get("unit") is not None else value.unit,
    )


def _source_trace(source: ReviewedSnapshot) -> str:
    who = source.reviewed_by or "nieznany recenzent"
    when = f", {source.reviewed_at:%Y-%m-%d}" if source.reviewed_at else ""
    why = f": {source.reason}" if source.reason else ""
    return f"wartość #{source.value_id} (wersja {source.version_id}; {who}{when}{why})"


def apply_review_carry(
    snapshots: Sequence[ReviewedSnapshot], zones: Sequence[ZoneToStore]
) -> tuple[list[ZoneToStore], int, int]:
    """Przenosi przeglądy z poprzedniej wersji aktu na nowe wartości (decyzja właściciela, ADR-037 „Przyrost 2”).

    Gdy ta sama strefa ma w nowej wersji tę samą wartość, jednostkę, warunek i ten sam cytat (po normalizacji spacji), nowa
    wartość jest ``reviewed`` z odnośnikiem do decyzji źródłowej (``carried_from_value_id``) i wpisem „carry” w dzienniku.
    Gdy strefa i parametr były przejrzane, a odczyt się różni, wartość jest ``needs_review`` (flaga ``review_not_carried``)
    i wpisem „carry_denied” — decyzja o innym odczycie nie obejmuje nowego.
    Zwraca (strefy, liczba przeniesionych, liczba odmów).
    """
    if not snapshots:
        return list(zones), 0, 0
    positions: list[tuple[int, int]] = []
    candidates: list[tuple[str, str, ReadingFacts]] = []
    for zone_index, zone in enumerate(zones):
        for value_index, value in enumerate(zone.values):
            positions.append((zone_index, value_index))
            candidates.append((zone.zone_symbol, value.parameter_name, _reading_facts(value)))
    updated: dict[tuple[int, int], ValueToStore] = {}
    carried = denied = 0
    resolutions: list[CarryResolution] = resolve_review_carry(snapshots, candidates)
    for resolution in resolutions:
        position = positions[resolution.new_index]
        value = zones[position[0]].values[position[1]]
        source = resolution.source
        if resolution.kind is not None:
            correction = dict(source.correction) if source.correction and resolution.kind == "same_reading" else None
            reason = (
                f"Przeniesiono decyzję z poprzedniej wersji aktu: ta sama strefa, wartość, jednostka, warunek i cytat; "
                f"decyzja źródłowa — {_source_trace(source)}."
            )
            updated[position] = replace(
                _with_correction(value, correction),
                review_status="reviewed",
                carried_from_value_id=source.value_id,
                reviewed_by=source.reviewed_by,
                reviewed_at=source.reviewed_at,
                review_reason=source.reason,
                correction=correction,
                journal=(JournalEntry("carry", value.review_status, "reviewed", "system", reason, correction),),
            )
            carried += 1
        else:
            differs = ", ".join(_FIELD_NAMES_PL[name] for name in resolution.differences) or "odczytem"
            reason = (
                f"Decyzja nie przechodzi na nową wersję aktu: odczyt różni się od przejrzanego {differs}; "
                f"decyzja źródłowa — {_source_trace(source)}."
            )
            flags = value.review_flags if FLAG_REVIEW_NOT_CARRIED in value.review_flags else (*value.review_flags, FLAG_REVIEW_NOT_CARRIED)
            updated[position] = replace(
                value,
                review_status="needs_review",
                review_flags=flags,
                journal=(JournalEntry("carry_denied", value.review_status, "needs_review", "system", reason),),
            )
            denied += 1
    rebuilt = [
        replace(zone, values=tuple(updated.get((zone_index, value_index), value) for value_index, value in enumerate(zone.values)))
        for zone_index, zone in enumerate(zones)
    ]
    return rebuilt, carried, denied


def _owner_id() -> str:
    """Identyfikator procesu do dzierżaw (``host:pid:losowy``), mieści się w ``VARCHAR(80)``."""
    return f"{socket.gethostname()[:40]}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


async def index_act(
    session: Session,
    spec: ActIndexSpec,
    *,
    fetcher: Fetcher = fetch_mpzp_document,
    parser: Parser = parse_mpzp_document,
    ocr_provider: object | None = None,
    now: datetime | None = None,
    created_by: str = "batch",
) -> IndexOutcome:
    """Indeksuje jeden akt; idempotentne. Błąd pobrania nie zmienia indeksu (poza ``touch``), błąd po unieważnieniu zostawia akt bez aktywnej wersji."""
    moment = now or _now()
    repo = PostgresMpzpIndexRepository(session)
    act_id = repo.upsert_act(spec, moment)
    try:
        blob = await fetcher(spec.document_url)
    except Exception as exc:  # fetcher niezaufanego źródła: każdy błąd to „nie udało się”, nie awaria zadania
        error = f"fetch:{type(exc).__name__}"
        # Decyzja pkt 11: niedostępny dokument NIE unieważnia wersji; po 3 kolejnych próbach wersja jest „niezweryfikowana od …”.
        failures, since = repo.record_fetch_failure(act_id, error, moment)
        logger.warning("mpzp_index_fetch_failed act=%s error=%s failures=%d", spec.act_key, type(exc).__name__, failures)
        return IndexOutcome(spec.act_key, "failed", error=error, consecutive_failures=failures, unverified_since=since)
    sha = document_sha256(blob)
    fingerprint = version_fingerprint(sha, spec.amending_documents, INDEX_PARSER_VERSION)
    active = repo.active_version(spec.act_key)
    decision = decide_reindex(
        active_document_sha256=active.document_sha256 if active else None,
        active_amendments=active.amending_documents if active else None,
        active_parser_version=active.parser_version if active else None,
        observed_document_sha256=sha,
        observed_amendments=spec.amending_documents,
        parser_version=INDEX_PARSER_VERSION,
        has_version=active is not None or repo.latest_version(spec.act_key) is not None,
    )
    if decision.action == "unchanged":
        repo.touch_checked(act_id, moment)
        return IndexOutcome(spec.act_key, "unchanged", version_id=active.id if active else None)
    if decision.invalidate_reason and active is not None:
        # Od tej chwili analiza nie serwuje starej wersji — także gdy poniższy odczyt się nie powiedzie.
        repo.invalidate_active(act_id, decision.invalidate_reason, moment)
    known = repo.version_id_by_fingerprint(act_id, fingerprint)
    if known is not None:
        # Treść wróciła do znanego odcisku (np. wycofana zmiana): wracamy do wersji z jej przeglądami zamiast kopiować ją.
        repo.reactivate_version(act_id, known, moment)
        repo.touch_checked(act_id, moment)
        return IndexOutcome(spec.act_key, "reactivated", version_id=known, invalidated_reason=decision.invalidate_reason)
    result = await _parse_all_zones(blob, spec, parser, ocr_provider)
    # MP-18: teksty uchwał zmieniających — strefy objęte zmianą, nowe brzmienie, przegląd przy niepewności.
    zone_records: dict[str, dict[str, Any]] = {}
    if spec.amending_documents:
        base_text = "\n".join(page.text for page in result.document_audit.pages) if result.document_audit else ""
        symbols = [zone.zone_symbol for zone in result.zones if zone.zone_symbol != UNKNOWN_ZONE]
        report = await read_amendments(spec, fetcher, base_text, symbols)
        result, zone_records = apply_amendments(result, report)
    skipped = select_symbols_for_index(result, spec)
    zones = build_zones_to_store(result, blob.source_metadata, skip=[item.symbol for item in skipped])
    if zone_records:
        zones = [
            replace(zone, zone_payload={**zone.zone_payload, "amendment": zone_records[zone.zone_symbol]})
            if zone.zone_symbol in zone_records else zone
            for zone in zones
        ]
    previous = repo.latest_version(spec.act_key)
    carried = denied = 0
    if previous is not None:
        zones, carried, denied = apply_review_carry(repo.reviewed_snapshots(previous.id), zones)
    version = VersionToStore(
        fingerprint=fingerprint,
        document_sha256=sha,
        document_url=spec.document_url,
        parser_mode=INDEX_PARSER_MODE,
        parser_version=INDEX_PARSER_VERSION,
        parse_status=result.status,
        parse_warnings=[warning.model_dump(mode="json") for warning in result.warnings],
        result_payload=result.model_dump(mode="json", exclude={"zones", "warnings"}),
        ru_dates=dict(spec.ru_dates),
        amending_documents=spec.amending_documents,
        zones=zones,
        read_at=moment,
        media_type=blob.media_type,
        extraction_method=result.document_audit.extraction_method if result.document_audit else None,
        created_by=created_by,
        skipped_symbols=[item.as_json() for item in skipped],
    )
    version_id = repo.store_version(act_id, version)
    repo.touch_checked(act_id, moment)
    values = [value for zone in zones for value in zone.values]
    return IndexOutcome(
        spec.act_key,
        "new_act" if decision.action == "new_act" else "new_version",
        version_id=version_id,
        invalidated_reason=decision.invalidate_reason,
        zones=len(zones),
        values=len(values),
        needs_review=sum(1 for value in values if value.review_status == "needs_review"),
        skipped_symbols=len(skipped),
        skipped_symbol_list=tuple(item.symbol for item in skipped),
        reviews_carried=carried,
        reviews_not_carried=denied,
    )


async def _index_guarded(session: Session, spec: ActIndexSpec, **kwargs: Any) -> IndexOutcome:
    """``index_act`` z granicą błędu: wyjątek w jednym akcie (np. parser) nie zatrzymuje przebiegu po pozostałych."""
    try:
        return await index_act(session, spec, **kwargs)
    except Exception as exc:  # noqa: BLE001 - akt zostaje jako ``failed``, reszta przebiegu idzie dalej
        session.rollback()
        logger.exception("mpzp_index_act_error act=%s", spec.act_key)
        return IndexOutcome(spec.act_key, "failed", error=f"error:{type(exc).__name__}")


async def drain_queue(
    session: Session,
    *,
    limit: int = 50,
    teryt_prefix: str = "",
    fetcher: Fetcher = fetch_mpzp_document,
    parser: Parser = parse_mpzp_document,
    ocr_provider: object | None = None,
    now: datetime | None = None,
    lease_owner: str | None = None,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> list[IndexOutcome]:
    """Przetwarza oczekujące wpisy kolejki (najpierw te o największym ruchu), każdy pod dzierżawą.

    Wpis jest dzierżawiony atomowo (``FOR UPDATE SKIP LOCKED``), a potem także akt (wspólna dzierżawa z ``recheck``), więc
    równoległe ``drain-queue``/``recheck`` nie biorą tego samego aktu. Akt dzierżawiony przez inny proces jest oddawany do
    kolejki (wynik ``skipped_leased``). Dzierżawa wygasa po ``lease_seconds``, więc proces, który padł, niczego nie blokuje.
    """
    moment = now or _now()
    owner = lease_owner or _owner_id()
    until = moment + timedelta(seconds=lease_seconds)
    repo = PostgresMpzpIndexRepository(session)
    outcomes: list[IndexOutcome] = []
    for item in repo.claim_queue(limit, teryt_prefix, owner=owner, lease_until=until, now=moment):
        act_id = repo.lease_act(item.spec, owner, until, moment)
        if act_id is None:
            repo.release_queue(item.act_key, owner)
            outcomes.append(IndexOutcome(item.act_key, "skipped_leased"))
            continue
        try:
            outcome = await _index_guarded(
                session, item.spec, fetcher=fetcher, parser=parser, ocr_provider=ocr_provider, now=now, created_by="queue"
            )
        finally:
            repo.release_act(act_id, owner)
        repo.finish_queue(item.act_key, ok=outcome.action != "failed", error=outcome.error, now=now or _now(), owner=owner)
        outcomes.append(outcome)
    return outcomes


async def recheck_due(
    session: Session,
    *,
    older_than_hours: float = RECHECK_INTERVAL_HOURS,
    limit: int = 500,
    teryt_prefix: str = "",
    fetcher: Fetcher = fetch_mpzp_document,
    parser: Parser = parse_mpzp_document,
    ocr_provider: object | None = None,
    now: datetime | None = None,
    lease_owner: str | None = None,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> list[IndexOutcome]:
    """Ponowne sprawdzenie aktów, których ostatnia próba jest starsza niż ``older_than_hours`` (domyślnie 24 h).

    Dokument jest pobierany, ale parsowany tylko przy zmianie odcisku; cykliczne uruchomienie co ≤ 24 h daje wykrycie zmiany
    w ≤ 24 h (kryterium MP-06). Dokument niedostępny NIE unieważnia wersji: porażka zwiększa licznik prób, a po trzeciej
    kolejnej wersja jest „niezweryfikowana od <data ostatniego udanego sprawdzenia>” (decyzja właściciela pkt 11); udany
    odczyt zdejmuje stan. Akty są dzierżawione (``FOR UPDATE SKIP LOCKED``), więc równoległy ``recheck``/``drain-queue``
    nie bierze tego samego aktu.
    """
    moment = now or _now()
    owner = lease_owner or _owner_id()
    until = moment + timedelta(seconds=lease_seconds)
    repo = PostgresMpzpIndexRepository(session)
    outcomes: list[IndexOutcome] = []
    due = repo.claim_acts_for_recheck(
        moment - timedelta(hours=older_than_hours), limit, teryt_prefix, owner=owner, lease_until=until, now=moment
    )
    for act in due:
        try:
            previous = repo.latest_version(act.act_key)
            spec = ActIndexSpec(
                act_key=act.act_key,
                document_url=act.document_url,
                teryt=act.teryt,
                title=act.title,
                ru_dates=previous.ru_dates if previous else {},
                amending_documents=previous.amending_documents if previous else (),
            )
            outcomes.append(
                await _index_guarded(
                    session, spec, fetcher=fetcher, parser=parser, ocr_provider=ocr_provider, now=moment, created_by="recheck"
                )
            )
        finally:
            repo.release_act(act.id, owner)
    return outcomes


# --- wpis do kolejki z analizy ---------------------------------------------------------------------------------------

_PARCEL_TERYT = re.compile(r"^(\d{6})_(\d)\.")


def teryt_from_parcel_identifier(parcel_identifier: str) -> str | None:
    """TERYT gminy (7 cyfr: 6 + rodzaj) z identyfikatora działki ``126105_9.0001.49/2``; ``None``, gdy nie da się ustalić."""
    match = _PARCEL_TERYT.match(parcel_identifier or "")
    return f"{match.group(1)}{match.group(2)}" if match else None


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def spec_from_analysis(
    *,
    act_key: str,
    document_url: str,
    parcel_identifier: str,
    symbols: Iterable[str],
    act: MpzpActRecord | None = None,
) -> ActIndexSpec:
    """Specyfikacja aktu dla kolejki: co analiza wie o akcie (RU/KIMPZP, daty, zmiany) i jakie symbole jej potrzebne."""
    amendments: list[AmendingDocument] = []
    ru_dates: dict[str, str | None] = {}
    title = ru_id = kim_id = None
    if act is not None:
        title = act.title
        ru_id = act.ru.identifier if act.ru else None
        kim_id = act.kimpzp.resolution_number if act.kimpzp else None
        ru_dates = {
            "effective_from": _iso(act.effective_from),
            "effective_to": _iso(act.effective_to),
            "resolution_date": _iso(act.resolution_date),
            "raw_status": act.raw_status,
        }
        for item in act.amendments:
            identifier = item.resolution_number or item.name or item.document_url
            if identifier:
                amendments.append(
                    AmendingDocument(identifier=identifier, effective_from=item.effective_from, document_url=item.document_url)
                )
    return ActIndexSpec(
        act_key=act_key,
        document_url=document_url,
        teryt=teryt_from_parcel_identifier(parcel_identifier),
        title=title,
        ru_identifier=ru_id,
        kimpzp_identifier=kim_id,
        ru_dates=ru_dates,
        amending_documents=tuple(amendments),
        symbols_hint=tuple(dict.fromkeys(symbols)),
    )


# --- odczyt w analizie -----------------------------------------------------------------------------------------------


def _value_key(name: str, value: object, raw: str | None, page: int | None, quote: str | None) -> tuple[str, str, str, int, str]:
    return (name, "" if value is None else str(value), raw or "", page if page is not None else -1, quote or "")


@dataclass
class IndexReadInfo:
    """Pochodzenie odczytu z indeksu: wersja i wartości (klucz dowodu → ``MpzpIndexRef``)."""

    version: IndexedVersion
    refs: dict[tuple[str, str, str, int, str], list[analyze_schemas.MpzpIndexRef]] = field(default_factory=dict)
    needs_review_served: int = 0
    hidden_values: int = 0

    def take(self, key: tuple[str, str, str, int, str]) -> analyze_schemas.MpzpIndexRef | None:
        refs = self.refs.get(key)
        if not refs:
            return None
        return refs.pop(0) if len(refs) > 1 else refs[0]


@dataclass(frozen=True)
class IndexRead:
    parsed: mpzp_schemas.MpzpParseResult
    source: SourceMetadata
    evidence: DocumentEvidenceContext
    info: IndexReadInfo
    warnings: list[WarningMessage]


def _indexed_parameter(value: Any, version: IndexedVersion) -> mpzp_schemas.MpzpParameter:
    payload = dict(value.payload)
    if value.correction:
        payload["normalized_value"] = value.correction["normalized_value"]
        if "unit" in value.correction and value.correction["unit"] is not None:
            payload["unit"] = value.correction["unit"]
    if value.review_status == "reviewed":
        payload["manual_review_required"] = False
    return mpzp_schemas.MpzpParameter.model_validate(payload)


def read_indexed_act(
    session: Session,
    act_key: str,
    symbols: Sequence[str] = (),
    *,
    policy: PublicationPolicy | None = None,
) -> IndexRead | None:
    """Wynik aktu z indeksu albo ``None`` (akt/wersja poza indeksem, brak strefy dla któregoś z symboli, wersja bez stref).

    Symbole, których indeks nie zna, to pudło całości: parser w żądaniu może je odnaleźć (podany symbol wymusza szukanie), a
    indeks odkrył tylko symbole, które rozpoznał sam — nie wolno więc twierdzić „brak w dokumencie”.
    """
    active_policy = policy or PublicationPolicy(show_needs_review=settings.mpzp_index_show_needs_review)
    repo = PostgresMpzpIndexRepository(session)
    version = repo.active_version(act_key)
    if version is None:
        return None
    stored = repo.zones(version.id)
    if not stored:
        return None
    wanted = [symbol for symbol in symbols if symbol]
    if wanted and not all(any(same_zone_symbol(symbol, zone.zone_symbol) for zone in stored) for symbol in wanted):
        return None
    info = IndexReadInfo(version=version)
    zones = [_rebuild_zone(zone, version, info, active_policy) for zone in stored]
    result = mpzp_schemas.MpzpParseResult.model_validate(
        {
            **version.result_payload,
            "plan_id": act_key,
            "status": version.parse_status,
            "zones": zones,
            "warnings": [mpzp_schemas.MpzpParserWarning.model_validate(item) for item in version.parse_warnings],
        }
    )
    source = SourceMetadata(
        source_name="MPZP_BIP",
        source_url=version.document_url,
        fetched_at=version.read_at,
        artifact_sha256=version.document_sha256,
        source_version=f"mpzp-index:v{version.id}",
        confidence=0.5 if info.needs_review_served or version.extraction_method == "ocr" else 0.9,
        manual_review_required=bool(info.needs_review_served) or version.extraction_method == "ocr",
    )
    notice = WarningMessage(
        code="MPZP_INDEX_SERVED",
        message=(
            f"Parametry strefy odczytano z indeksu aktów (wersja {version.id}, odczyt {version.read_at:%Y-%m-%d}); "
            "każda wartość ma status przeglądu."
        ),
        severity="info",
        source_name="mpzp",
    )
    warnings = [notice]
    if any(item.get("code") == AMENDMENTS_READ for item in version.parse_warnings):
        warnings.append(
            WarningMessage(
                code=INDEX_AMENDMENTS_APPLIED,
                message=(
                    "Indeks przeczytał wszystkie uchwały zmieniające ten plan; wartości stref objętych zmianą pochodzą z nowego "
                    "brzmienia albo czekają na przegląd (oznaczenie przy wartości)."
                ),
                severity="info",
                source_name="mpzp",
            )
        )
    if version.unverified_since is not None:
        warnings.append(
            WarningMessage(
                code="MPZP_INDEX_UNVERIFIED",
                message=(
                    f"Wersja aktu w indeksie jest {verification_label(version.unverified_since)}: dokument źródłowy jest "
                    f"niedostępny od {version.consecutive_failures} kolejnych prób sprawdzenia. Wartości pochodzą z odczytu "
                    f"z {version.read_at:%Y-%m-%d} i nie zostały porównane z aktualnym tekstem."
                ),
                severity="warning",
                source_name="mpzp",
            )
        )
    return IndexRead(parsed=result, source=source, evidence=DocumentEvidenceContext(), info=info, warnings=warnings)


def _rebuild_zone(
    zone: IndexedZone, version: IndexedVersion, info: IndexReadInfo, policy: PublicationPolicy
) -> mpzp_schemas.MpzpZoneResult:
    parameters: list[mpzp_schemas.MpzpParameter] = []
    for value in zone.values:
        if not policy.is_published(value.review_status):
            info.hidden_values += 1
            continue
        parameter = _indexed_parameter(value, version)
        parameters.append(parameter)
        if value.review_status == "needs_review":
            info.needs_review_served += 1
        label = review_label(value.review_status)
        assert label is not None
        key = _value_key(parameter.name, parameter.normalized_value, parameter.raw_value, parameter.page_number, parameter.source_text)
        info.refs.setdefault(key, []).append(
            analyze_schemas.MpzpIndexRef(
                version_id=version.id,
                value_id=value.id,
                read_at=version.read_at,
                review_status=value.review_status,  # type: ignore[arg-type]
                review_label=label,
                document_sha256=version.document_sha256,
                unverified_since=version.unverified_since,
                verification_label=verification_label(version.unverified_since),
                review_carried_from=value.carried_from_value_id,
            )
        )
    # Pola strefy poza parametrami (dowód symbolu, kontrola odwołań MP-11 itd.) wracają z zapisanego ładunku — kontrakt stanu
    # parametrów liczy z nich to samo co przy odczycie w żądaniu.
    return mpzp_schemas.MpzpZoneResult.model_validate({**zone.zone_payload, "zone_symbol": zone.zone_symbol, "parameters": parameters})


def annotate_zone_with_index(zone: analyze_schemas.MpzpZoneResult, info: IndexReadInfo) -> analyze_schemas.MpzpZoneResult:
    """Dokłada ``index_ref`` do parametrów strefy oraz do wartości i ustaleń kontraktu (po ``parameter_index``)."""
    refs: list[analyze_schemas.MpzpIndexRef | None] = []
    parameters = []
    for evidence in zone.parameters:
        ref = info.take(_value_key(evidence.name, evidence.normalized_value, evidence.raw_value, evidence.page_number, evidence.evidence_text))
        refs.append(ref)
        parameters.append(evidence.model_copy(update={"index_ref": ref}))
    statuses = zone.parameter_statuses
    if statuses is not None:
        statuses = [
            status.model_copy(
                update={
                    "values": [
                        value.model_copy(update={"index_ref": _ref_at(refs, value.parameter_index)}) for value in status.values
                    ]
                }
            )
            for status in statuses
        ]
    provisions = zone.descriptive_provisions
    if provisions is not None:
        provisions = [item.model_copy(update={"index_ref": _ref_at(refs, item.parameter_index)}) for item in provisions]
    return zone.model_copy(update={"parameters": parameters, "parameter_statuses": statuses, "descriptive_provisions": provisions})


def _ref_at(refs: Sequence[analyze_schemas.MpzpIndexRef | None], index: int | None) -> analyze_schemas.MpzpIndexRef | None:
    return refs[index] if index is not None and 0 <= index < len(refs) else None


def enqueue_act(session: Session, spec: ActIndexSpec, reason: QueueReason, now: datetime | None = None) -> bool:
    """Wstawia akt do kolejki indeksowania (albo zwiększa licznik próśb); zwraca True, gdy wpis jest nowy."""
    return PostgresMpzpIndexRepository(session).enqueue(spec, reason, now or _now())


def serve_or_enqueue(
    session: Session, spec: ActIndexSpec, symbols: Sequence[str], *, policy: PublicationPolicy | None = None
) -> IndexRead | None:
    """Odczyt z indeksu; gdy go nie ma — ``None`` i wpis aktu do kolejki (tor w żądaniu działa bez zmian).

    Powód wpisu: akt nieznany (``not_in_index``), wersja unieważniona (``invalidated``) albo wersja aktywna bez symbolu, o który
    pyta analiza (``symbol_not_in_index``). Akt z aktywną wersją bez stref nie wraca do kolejki — ten sam parser da to samo.
    """
    read = read_indexed_act(session, spec.act_key, symbols, policy=policy)
    if read is not None:
        return read
    repo = PostgresMpzpIndexRepository(session)
    active = repo.active_version(spec.act_key)
    reason: QueueReason | None
    if active is None:
        reason = "invalidated" if repo.latest_version(spec.act_key) is not None else "not_in_index"
    else:
        reason = "symbol_not_in_index" if repo.zones(active.id) else None
    if reason is not None:
        enqueue_act(session, spec, reason)
    return None


def review_queue_entries(
    session: Session, *, limit: int = 50, offset: int = 0, teryt_prefix: str = "", sort: str = "default"
) -> list[Any]:
    """Wartości ``needs_review`` aktywnych wersji (kolejka przeglądu) — cienka warstwa dla CLI i API."""
    return PostgresMpzpIndexRepository(session).review_queue(limit=limit, offset=offset, teryt_prefix=teryt_prefix, sort=sort)


def review_counts(session: Session) -> dict[str, int]:
    return PostgresMpzpIndexRepository(session).review_counts()


def index_stats(session: Session) -> dict[str, Any]:
    """Statystyki eksploatacji indeksu: kolejki i dzierżawy, wersje niezweryfikowane, pominięte symbole, przeniesione przeglądy."""
    return PostgresMpzpIndexRepository(session).stats()


class ReviewTargetError(LookupError):
    """Wartość nie istnieje albo należy do wersji, która nie jest już aktywna."""


def review_value(
    session: Session,
    value_id: int,
    *,
    action: ReviewAction,
    actor: str,
    reason: str,
    correction: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Decyzja przeglądu jednej wartości (zatwierdź / odrzuć / popraw / otwórz ponownie) z zapisem w dzienniku.

    Wspólna dla API i CLI. Wartość z nieaktywnej wersji (unieważnionej po zmianie dokumentu) nie podlega przeglądowi:
    decyzja o tekście, którego już nie serwujemy, wprowadzałaby w błąd.
    """
    repo = PostgresMpzpIndexRepository(session)
    try:
        current = repo.value_for_review(value_id)
        if current is None:
            raise ReviewTargetError(f"Brak wartości {value_id} w indeksie.")
        status, value, version_status = current
        if version_status != "active":
            raise ReviewTargetError("Wersja aktu zawierająca tę wartość nie jest już aktywna (dokument się zmienił).")
        decision = decide_review(action, current_status=status, reason=reason, original_value=value, correction=correction)
        repo.apply_review(
            value_id, actor=actor, action=action, from_status=status, decision=decision, reason=reason.strip(), now=now or _now()
        )
    except (ReviewError, ReviewTargetError):
        session.rollback()
        raise
    return {"value_id": value_id, "from_status": status, "to_status": decision.to_status}


__all__ = [
    "IndexOutcome",
    "IndexRead",
    "IndexReadInfo",
    "ReviewError",
    "ReviewTargetError",
    "annotate_zone_with_index",
    "build_zones_to_store",
    "document_sha256",
    "drain_queue",
    "enqueue_act",
    "index_act",
    "index_stats",
    "read_indexed_act",
    "recheck_due",
    "review_counts",
    "review_queue_entries",
    "review_value",
    "serve_or_enqueue",
    "spec_from_analysis",
    "teryt_from_parcel_identifier",
]
