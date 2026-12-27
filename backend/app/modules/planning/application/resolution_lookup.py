"""Usługa szukania uchwały po numerze w wykazie Rejestru Urbanistycznego (Task 28.10, ADR-070).

Port ``RuActCatalog`` (wykaz gminy + dokumenty formalne aktu z pliku GML) jest implementowany w
``infrastructure/ru_act_catalog.py``; tu jest wyłącznie przebieg szukania: ranking wierszy, budżet pobrań i czasu,
dopasowanie i złożenie wyniku. Żaden błąd źródła nie wychodzi jako wyjątek — wraca jako wynik ``unavailable`` albo
``unknown`` z kodem przyczyny (nigdy „brak aktu”).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Protocol, runtime_checkable

from app.modules.planning.domain.resolution_lookup import (
    LookupStatus,
    CHANNEL_RU_BY_NUMBER,
    LOOKUP_COMMUNE_NOT_IN_RU,
    LOOKUP_DISABLED,
    LOOKUP_INTERNAL_ERROR,
    LOOKUP_LISTING_CONTRACT,
    LOOKUP_LISTING_INCOMPLETE,
    LOOKUP_LISTING_UNAVAILABLE,
    LOOKUP_NO_TERYT,
    LOOKUP_NUMBER_UNUSABLE,
    ActDocuments,
    LookupMatch,
    LookupQuery,
    RuListedAct,
    ResolutionLookupResult,
    is_plausible,
    match_documents,
    not_applicable,
    rank_listing,
    resolve_matches,
)
from app.modules.planning.domain.ru_mpzp_coverage import RuMpzpCoverage, candidate_terc6, municipality_state

logger = logging.getLogger(__name__)


class CatalogUnavailable(Exception):
    """Źródło nie odpowiedziało poprawnie (transport, 429, 5xx, limit rozmiaru) — wynik to ``unavailable``."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


class CatalogContractError(Exception):
    """Odpowiedź ma inny kształt niż kontrakt (HTML zamiast JSON/GML, zmiana schematu) — wynik to ``unknown``."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class CatalogListing:
    """Wiersze wykazu MPZP jednej gminy RU z oceną kompletności."""

    acts: tuple[RuListedAct, ...]
    complete: bool
    url: str
    fetched_at: datetime
    incomplete_reason: str | None = None


@runtime_checkable
class RuActCatalog(Protocol):
    """Wykaz aktów MPZP gminy i dokumenty formalne aktu (blokujące wywołania sieciowe, z pamięcią podręczną)."""

    def list_commune_acts(self, terc6: str) -> CatalogListing:
        """Bieżące wersje aktów MPZP gminy; ``CatalogUnavailable``/``CatalogContractError`` przy błędzie źródła."""

    def parcel_act_ids(self, parcel_identifier: str) -> frozenset[int]:
        """Identyfikatory aktów, które RU wskazuje dla działki (kolejność przeglądu); błąd źródła podnosi wyjątek katalogu."""

    def cached_documents(self, published_act_id: int) -> ActDocuments | None:
        """Dokumenty aktu z pamięci podręcznej (bez ruchu sieciowego) albo ``None``."""

    def fetch_act_documents(self, act: RuListedAct) -> ActDocuments:
        """Pobiera plik GML aktu i zwraca jego dokumenty formalne (jedno żądanie)."""


@dataclass(frozen=True)
class LookupLimits:
    max_downloads: int = 12
    budget_seconds: float = 45.0


class ResolutionLookupService:
    """Szuka uchwały po numerze w RU (kanał ``ru_by_number``); stan przeglądu gminy zostaje w pamięci katalogu."""

    def __init__(
        self,
        catalog: RuActCatalog,
        *,
        limits: LookupLimits | None = None,
        coverage: Callable[[], RuMpzpCoverage | None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], date] = date.today,
        repository_downloads: bool = False,
    ) -> None:
        self._catalog = catalog
        self._limits = limits or LookupLimits()
        self._coverage = coverage
        self._clock = clock
        self._today = today
        self._repository_downloads = repository_downloads

    def lookup(self, query: LookupQuery) -> ResolutionLookupResult:
        try:
            return self._lookup(query)
        except Exception as exc:  # noqa: BLE001 - błąd wewnętrzny to „nie ustalono”, nigdy „brak aktu”
            logger.exception("resolution_lookup_internal_error", extra={"error": type(exc).__name__})
            return ResolutionLookupResult(
                status="unknown", reason_code=LOOKUP_INTERNAL_ERROR, channel=CHANNEL_RU_BY_NUMBER,
                query_number=query.resolution_number, teryt=query.teryt, reason_codes=(LOOKUP_INTERNAL_ERROR,),
                message="Szukanie uchwały po numerze w RU zakończyło się błędem wewnętrznym; wynik nie jest ustalony.",
            )

    # --- przebieg ------------------------------------------------------------------------------------------

    def _lookup(self, query: LookupQuery) -> ResolutionLookupResult:
        key = query.key
        if key is None:
            return not_applicable(
                query.resolution_number, query.teryt, LOOKUP_NUMBER_UNUSABLE,
                "Numer uchwały nie ma postaci pozwalającej na szukanie (wymagane co najmniej dwa człony, np. XLI/366/09).",
            )
        codes = candidate_terc6(query.teryt)
        if not codes:
            return not_applicable(
                query.resolution_number, query.teryt, LOOKUP_NO_TERYT,
                "Brak kodu TERYT gminy działki — nie wiadomo, w którym wykazie RU szukać uchwały.",
            )
        absent = self._absent_from_snapshot(query, codes)
        if absent is not None:
            return absent
        rows: dict[int, RuListedAct] = {}
        listing_complete = True
        listing_url: str | None = None
        listing_fetched_at: datetime | None = None
        for code in codes:
            try:
                listing = self._catalog.list_commune_acts(code)
            except CatalogUnavailable as exc:
                return self._failure(query, "unavailable", LOOKUP_LISTING_UNAVAILABLE, exc)
            except CatalogContractError as exc:
                return self._failure(query, "unknown", LOOKUP_LISTING_CONTRACT, exc)
            listing_complete = listing_complete and listing.complete
            listing_url = listing_url or listing.url
            listing_fetched_at = listing_fetched_at or listing.fetched_at
            rows.update({act.published_act_id: act for act in listing.acts})
        if not rows:
            status: LookupStatus
            status, code = ("no_coverage", LOOKUP_COMMUNE_NOT_IN_RU) if listing_complete else ("unknown", LOOKUP_LISTING_INCOMPLETE)
            return ResolutionLookupResult(
                status=status, reason_code=code, channel=CHANNEL_RU_BY_NUMBER, query_number=query.resolution_number,
                teryt=query.teryt, reason_codes=(code,), listing_url=listing_url, listing_fetched_at=listing_fetched_at,
                message=(
                    "Wykaz RU nie zawiera żadnego aktu MPZP tej gminy — uchwały nie da się tu znaleźć, ale to nie jest dowód "
                    "braku planu (gmina mogła nie przekazać planów do Rejestru Urbanistycznego)."
                    if listing_complete
                    else "Wykaz RU tej gminy jest niekompletny — nie ustalono, czy gmina ma w nim akty."
                ),
            )
        return self._scan(query, list(rows.values()), listing_complete, listing_url, listing_fetched_at)

    def _scan(
        self,
        query: LookupQuery,
        rows: list[RuListedAct],
        listing_complete: bool,
        listing_url: str | None,
        listing_fetched_at: datetime | None,
    ) -> ResolutionLookupResult:
        query = self._with_priority(query, len(rows))
        ranked = rank_listing(rows, query)
        deadline = self._clock() + self._limits.budget_seconds
        matches: list[LookupMatch] = []
        commencement_only = False
        examined = downloaded = errors = 0
        for act in ranked:
            documents = self._catalog.cached_documents(act.published_act_id)
            if documents is None:
                over_budget = downloaded >= self._limits.max_downloads or self._clock() >= deadline
                if over_budget or (matches and not is_plausible(act, query)):
                    continue
                downloaded += 1
                try:
                    documents = self._catalog.fetch_act_documents(act)
                except (CatalogUnavailable, CatalogContractError) as exc:
                    errors += 1
                    logger.warning("resolution_lookup_document_failed", extra={"act": act.published_act_id, "code": exc.code})
                    continue
            examined += 1
            match, only_commencement = match_documents(
                query, act, documents, repository_downloads=self._repository_downloads
            )
            if match is not None:
                matches.append(match)
            commencement_only = commencement_only or only_commencement
        return resolve_matches(
            query,
            matches,
            commencement_only=commencement_only and not matches,
            listed=len(ranked),
            examined=examined,
            downloaded=downloaded,
            errors=errors,
            listing_complete=listing_complete,
            listing_url=listing_url,
            listing_fetched_at=listing_fetched_at,
            teryt=query.teryt,
        )

    def _with_priority(self, query: LookupQuery, listed: int) -> LookupQuery:
        """Przy długim wykazie (więcej aktów niż limit pobrań) kolejność ustala też wskazanie RU dla działki (best effort)."""
        if not query.parcel_identifier or listed <= self._limits.max_downloads:
            return query
        try:
            return replace(query, priority_act_ids=self._catalog.parcel_act_ids(query.parcel_identifier))
        except (CatalogUnavailable, CatalogContractError) as exc:
            logger.info("resolution_lookup_parcel_priority_skipped", extra={"code": exc.code})
            return query

    def _absent_from_snapshot(self, query: LookupQuery, codes: tuple[str, ...]) -> ResolutionLookupResult | None:
        """Gmina nieobecna w kompletnym i świeżym wykazie gmin RU (ADR-038 § 5): bez żądania sieciowego."""
        if self._coverage is None:
            return None
        decision = municipality_state(self._coverage(), query.teryt, self._today())
        if decision.state != "not_publishing":
            return None
        return ResolutionLookupResult(
            status="no_coverage", reason_code=LOOKUP_COMMUNE_NOT_IN_RU, channel=CHANNEL_RU_BY_NUMBER,
            query_number=query.resolution_number, teryt=query.teryt, reason_codes=(LOOKUP_COMMUNE_NOT_IN_RU,),
            message=(
                f"Gmina ({', '.join(codes)}) nie występuje w kompletnym wykazie gmin zasilających Rejestr Urbanistyczny "
                f"(stan {decision.as_of}) — uchwały nie szukano w RU. To nie jest dowód braku planu."
            ),
        )

    @staticmethod
    def _failure(
        query: LookupQuery, status: str, code: str, exc: CatalogUnavailable | CatalogContractError
    ) -> ResolutionLookupResult:
        return ResolutionLookupResult(
            status=status,  # type: ignore[arg-type]
            reason_code=code, channel=CHANNEL_RU_BY_NUMBER, query_number=query.resolution_number, teryt=query.teryt,
            reason_codes=(code, exc.code) if exc.code != code else (code,),
            message=(
                "Wykaz Rejestru Urbanistycznego jest chwilowo niedostępny — uchwały po numerze nie sprawdzono; to nie jest "
                "dowód, że jej tam nie ma."
                if status == "unavailable"
                else "Odpowiedź wykazu Rejestru Urbanistycznego ma nieoczekiwany kształt (zmiana kontraktu) — uchwały po numerze nie sprawdzono."
            ),
        )


def disabled_result(query: LookupQuery) -> ResolutionLookupResult:
    return not_applicable(
        query.resolution_number, query.teryt, LOOKUP_DISABLED,
        "Szukanie uchwały po numerze w RU jest wyłączone w konfiguracji.",
    )
