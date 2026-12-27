"""Szukanie uchwały po numerze, gdy KIMPZP wskazuje plan bez linku do tekstu (Task 28.10, ADR-070).

Czysta logika (bez HTTP, bazy i zegara): normalizacja numeru uchwały (cyfry rzymskie i arabskie, ``/`` i ``_`` jako
separatory, rok dwu- i czterocyfrowy), ranking wierszy wykazu RU gminy, dopasowanie numeru do dokumentów formalnych
aktów i wynik z dowodem. Kontrakt źródła (``docs/data_sources/ru_contracts.md``, „Strona aktu RU”):

* wykaz RU (``POST /api/public/published/query``) **nie zawiera numeru uchwały** — tylko tytuł planu, status i daty;
* numer jest w ``DokumentFormalny`` wewnątrz pliku GML aktu (``GET /api/public/published/{id}/download``), a adres
  tekstu w ``lacze``; ``publishedActId`` nie prowadzi do strony z dokumentem (strona RU to powłoka aplikacji);
* link ``https://rejestr-urbanistyczny.gov.pl/repository/<uuid>`` wskazuje dokument w repozytorium RU: sam adres to
  powłoka aplikacji, a plik pobiera ``mpzp_fetch`` z publicznego API repozytorium (ADR-077). Pozostałe strony aplikacji RU
  nie są dokumentem.

Reguły (AU-101, ADR-070):

* dopasowanie jest po numerze **w obrębie gminy** z wykazu; role dokumentu wyznaczają, czy numer opisuje tekst aktu
  (``uchwala``, ``zmienia``), czy tylko jego uchylenie albo przystąpienie (te nie są tekstem i nie dają dopasowania);
* ≥ 2 różne akty z tym samym numerem → ``ambiguous``, nigdy wybór pierwszego;
* ``no_match`` wyłącznie po przejrzeniu **wszystkich** wierszy wykazu bez błędów; częściowy przegląd to ``unknown``,
  błąd źródła to ``unavailable`` — żaden z nich nie jest „brakiem aktu”, a brak aktu w RU nie jest „brakiem planu”.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Final, Literal
from urllib.parse import urlsplit

from app.modules.planning.domain.kimpzp_discovery import fold_text, normalize_resolution_number
from app.modules.planning.domain.mpzp_acts import (
    RuDocumentRecord,
    is_unreadable_ru_link,
    pick_text_link,
)

LOOKUP_RULE_VERSION: Final[str] = "mpzp-resolution-lookup/1.0"

LookupChannel = Literal["ru_by_number", "gazette_by_number"]
CHANNEL_RU_BY_NUMBER: Final[LookupChannel] = "ru_by_number"
CHANNEL_GAZETTE_BY_NUMBER: Final[LookupChannel] = "gazette_by_number"
LookupStatus = Literal["found", "ambiguous", "no_match", "no_coverage", "unavailable", "unknown", "not_applicable"]
DocumentRole = Literal["adopting", "amending", "unspecified", "commencement", "repealing", "other"]

# --- kody przyczyn ---------------------------------------------------------------------------------------------
LOOKUP_MATCHED: Final[str] = "MPZP_LOOKUP_MATCHED"
LOOKUP_AMBIGUOUS: Final[str] = "MPZP_LOOKUP_AMBIGUOUS"
LOOKUP_NUMBER_NOT_IN_RU: Final[str] = "MPZP_LOOKUP_NUMBER_NOT_IN_RU"
LOOKUP_COMMUNE_NOT_IN_RU: Final[str] = "MPZP_LOOKUP_COMMUNE_NOT_IN_RU"
LOOKUP_NUMBER_IS_COMMENCEMENT_ONLY: Final[str] = "MPZP_LOOKUP_NUMBER_IS_COMMENCEMENT_ONLY"
LOOKUP_LISTING_UNAVAILABLE: Final[str] = "MPZP_LOOKUP_LISTING_UNAVAILABLE"
LOOKUP_LISTING_CONTRACT: Final[str] = "MPZP_LOOKUP_LISTING_CONTRACT_CHANGED"
LOOKUP_LISTING_INCOMPLETE: Final[str] = "MPZP_LOOKUP_LISTING_INCOMPLETE"
LOOKUP_DOCUMENT_UNAVAILABLE: Final[str] = "MPZP_LOOKUP_DOCUMENT_UNAVAILABLE"
LOOKUP_SCAN_INCOMPLETE: Final[str] = "MPZP_LOOKUP_SCAN_INCOMPLETE"
LOOKUP_PARTIAL_SCAN: Final[str] = "MPZP_LOOKUP_PARTIAL_SCAN"
LOOKUP_LINK_MISSING: Final[str] = "MPZP_LOOKUP_LINK_MISSING"
LOOKUP_LINK_NOT_A_DOCUMENT: Final[str] = "MPZP_LOOKUP_LINK_NOT_A_DOCUMENT"
LOOKUP_LINK_UNSUPPORTED: Final[str] = "MPZP_LOOKUP_LINK_UNSUPPORTED"
LOOKUP_NUMBER_UNUSABLE: Final[str] = "MPZP_LOOKUP_NUMBER_UNUSABLE"
LOOKUP_DISABLED: Final[str] = "MPZP_LOOKUP_DISABLED"
LOOKUP_NO_TERYT: Final[str] = "MPZP_LOOKUP_NO_TERYT"
LOOKUP_INTERNAL_ERROR: Final[str] = "MPZP_LOOKUP_INTERNAL_ERROR"
GAZETTE_LOOKUP_NOT_PERMITTED: Final[str] = "MPZP_GAZETTE_LOOKUP_NOT_PERMITTED"


_ROMAN = re.compile(r"^(?=[IVXLCDM])M{0,4}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})$")
_ROMAN_VALUES: Final[dict[str, int]] = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_SEPARATORS = re.compile(r"[/_\\]+")

_MONTHS: Final[dict[str, int]] = {
    "stycznia": 1, "lutego": 2, "marca": 3, "kwietnia": 4, "maja": 5, "czerwca": 6,
    "lipca": 7, "sierpnia": 8, "wrzesnia": 9, "pazdziernika": 10, "listopada": 11, "grudnia": 12,
}
_TITLE_DATE = re.compile(r"z\s+dnia\s+(\d{1,2})\s+([a-ząćęłńóśźż]+)\s+(\d{4})", re.IGNORECASE)
_TITLE_STOPWORDS: Final[frozenset[str]] = frozenset(
    {"miejscowy", "miejscowego", "plan", "planu", "zagospodarowania", "przestrzennego", "przestrzennym", "gminy",
     "miasta", "dla", "obszaru", "terenu", "terenow", "rejonie", "rejonu", "ulicy", "ulic", "oraz", "czesci", "zmiana",
     "granicy", "uchwala", "uchwaly", "sprawie", "uchwalenia", "obreb", "obrebu", "ewidencyjnej", "ewidencyjnego"}
)

# Role dokumentu formalnego RU (relacja do aktu): tylko te mogą być tekstem opisującym akt.
_TEXT_ROLES: Final[frozenset[str]] = frozenset({"adopting", "amending", "unspecified"})
_ROLE_BY_RELATION: Final[dict[str, DocumentRole]] = {
    "uchwala": "adopting",
    "zmienia": "amending",
    "przystapienie": "commencement",
    "uchyla": "repealing",
    "uniewaznia": "repealing",
}
_ROLE_RANK: Final[dict[str, int]] = {"adopting": 0, "amending": 1, "unspecified": 2}


# --- numer uchwały ----------------------------------------------------------------------------------------------


def _roman_to_int(text: str) -> int | None:
    upper = text.upper()
    if not _ROMAN.match(upper):
        return None
    total = 0
    for index, char in enumerate(upper):
        value = _ROMAN_VALUES[char]
        total += -value if index + 1 < len(upper) and _ROMAN_VALUES[upper[index + 1]] > value else value
    return total


def _component(text: str) -> str:
    cleaned = text.strip().casefold().rstrip(".")
    if cleaned.isdigit():
        return str(int(cleaned))
    roman = _roman_to_int(cleaned)
    return str(roman) if roman is not None else cleaned


def _expand_year(component: str) -> str:
    if component.isdigit() and len(component) <= 2:
        year = int(component)
        return str(2000 + year if year < 50 else 1900 + year)
    return component


def number_key(value: str | None) -> tuple[str, ...] | None:
    """Klucz porównania numeru uchwały albo ``None``, gdy tekst nie jest numerem.

    ``XLI/366/09`` i ``41/366/2009`` mają ten sam klucz (rzymskie = arabskie, rok 2- i 4-cyfrowy), ``XXI_232_20`` także.
    Numer musi mieć co najmniej dwa człony; ostatni człon liczbowy jest rokiem.
    """
    if not value:
        return None
    normalized = normalize_resolution_number(_SEPARATORS.sub("/", value.strip()))
    if normalized is None:
        return None
    parts = [part for part in normalized.split("/") if part]
    if len(parts) < 2:
        return None
    components = [_component(part) for part in parts]
    components[-1] = _expand_year(components[-1])
    return tuple(components)


def number_year(key: tuple[str, ...] | None) -> int | None:
    """Rok z ostatniego członu klucza (cztery cyfry), jeśli jest liczbą w rozsądnym zakresie."""
    if not key:
        return None
    last = key[-1]
    if last.isdigit() and len(last) == 4 and 1950 <= int(last) <= 2100:
        return int(last)
    return None


def adopted_on_from_title(title: str | None) -> date | None:
    """Data uchwalenia z tytułu dokumentu („… z dnia 31 marca 2026 r. w sprawie …”)."""
    if not title:
        return None
    match = _TITLE_DATE.search(title)
    if match is None:
        return None
    month = _MONTHS.get(fold_text(match.group(2)))
    if month is None:
        return None
    try:
        return date(int(match.group(3)), month, int(match.group(1)))
    except ValueError:
        return None


def title_tokens(value: str | None) -> frozenset[str]:
    return frozenset(
        token for token in re.findall(r"[a-z0-9]{4,}", fold_text(value or "")) if token not in _TITLE_STOPWORDS
    )


def title_similarity(left: str | None, right: str | None) -> float:
    """Udział wspólnych istotnych słów (0–1); puste tytuły dają 0."""
    a, b = title_tokens(left), title_tokens(right)
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


# --- adres tekstu -----------------------------------------------------------------------------------------------


def classify_link(url: str | None, *, repository_downloads: bool = False) -> tuple[str | None, str | None]:
    """(adres użyteczny jako tekst, kod problemu). Adres RU-powłoki albo nie-HTTP(S) nie jest dokumentem."""
    if not url or not url.strip():
        return None, LOOKUP_LINK_MISSING
    candidate = url.strip()
    parts = urlsplit(candidate)
    if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
        return None, LOOKUP_LINK_UNSUPPORTED
    if is_unreadable_ru_link(candidate, repository_downloads):
        return None, LOOKUP_LINK_NOT_A_DOCUMENT
    return candidate, None


@dataclass(frozen=True)
class RuListedAct:
    """Wiersz wykazu RU gminy (odpowiednik ``RuPublishedAct`` modułu importów, bez zależności między modułami)."""

    published_act_id: int
    terc: str
    title: str | None
    status_text: str | None
    legal_status: str
    valid_from: date | None
    publish_date: date | None
    commune: str | None


# --- zapytanie, dowód, wynik ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class LookupQuery:
    """Dane z KIMPZP, po których szukamy uchwały (numer jest wymagany, reszta to wskazówki do rankingu i pewności)."""

    resolution_number: str
    teryt: str | None
    act_name: str | None = None
    resolution_date: date | None = None
    parcel_identifier: str | None = None
    # Akty, które RU wskazuje dla identyfikatora działki (wykaz z ``parcelIdentifier``): tylko kolejność przeglądu,
    # numer nadal musi się zgadzać w dokumencie formalnym.
    priority_act_ids: frozenset[int] = frozenset()

    @property
    def key(self) -> tuple[str, ...] | None:
        return number_key(self.resolution_number)


@dataclass(frozen=True)
class ActDocuments:
    """Dokumenty formalne jednego aktu z pliku GML (``DokumentFormalny``) i dane pobrania."""

    published_act_id: int
    act_identifier: str | None
    documents: tuple[RuDocumentRecord, ...]
    url: str
    sha256: str | None = None
    fetched_at: datetime | None = None
    size_bytes: int | None = None


@dataclass(frozen=True)
class LookupMatch:
    """Dopasowanie: akt z wykazu RU i jego dokument o szukanym numerze (dowód: numer, data, gmina, tytuł)."""

    published_act_id: int
    act_identifier: str | None
    act_title: str | None
    act_status: str | None
    act_valid_from: date | None
    commune: str | None
    terc: str
    document_identifier: str
    document_title: str | None
    document_number: str | None
    document_role: DocumentRole
    adopted_on: date | None
    published_on: date | None
    journal: str | None
    link: str | None
    link_issue: str | None
    gml_url: str
    gml_sha256: str | None
    fetched_at: datetime | None
    # Strona aplikacji RU do ręcznego otwarcia, gdy dokument nie ma pliku do pobrania.
    page_url: str | None = None


@dataclass(frozen=True)
class ResolutionLookupResult:
    """Wynik szukania uchwały po numerze w jednym kanale (RU albo dziennik urzędowy)."""

    status: LookupStatus
    reason_code: str
    channel: LookupChannel
    query_number: str | None
    teryt: str | None
    message: str
    matches: tuple[LookupMatch, ...] = ()
    document_url: str | None = None
    confidence: float | None = None
    listed_acts: int = 0
    examined_acts: int = 0
    downloaded_acts: int = 0
    reason_codes: tuple[str, ...] = ()
    listing_url: str | None = None
    listing_fetched_at: datetime | None = None
    rule_version: str = LOOKUP_RULE_VERSION
    attempts: tuple[tuple[str, str, str], ...] = field(default=())

    @property
    def found(self) -> bool:
        return self.status == "found"

    @property
    def selected(self) -> LookupMatch | None:
        return self.matches[0] if self.status == "found" and self.matches else None

    @property
    def confidence_label(self) -> Literal["high", "medium", "low"] | None:
        if self.confidence is None:
            return None
        return "high" if self.confidence >= 0.85 else "medium" if self.confidence >= 0.6 else "low"


def not_applicable(query_number: str | None, teryt: str | None, code: str, message: str) -> ResolutionLookupResult:
    return ResolutionLookupResult(
        status="not_applicable", reason_code=code, channel=CHANNEL_RU_BY_NUMBER, query_number=query_number,
        teryt=teryt, message=message, reason_codes=(code,),
    )


def gazette_attempt(query_number: str | None, teryt: str | None, journal: str | None = None) -> ResolutionLookupResult:
    """Kanał ``gazette_by_number``: niedostępny do czasu zgody wydawcy (Task 28.6, rejestr decyzji pkt 14).

    Dziennik urzędowy nie jest przeszukiwany (ani listy, ani adresy nielinkowane publicznie). Dozwolone są wyłącznie
    adresy publicznie podlinkowane przez RU albo KIMPZP — te trafiają do pipeline'u dokumentu jak każdy inny link.
    """
    reference = f" Odwołanie z RU: {journal}." if journal else ""
    return ResolutionLookupResult(
        status="unavailable",
        reason_code=GAZETTE_LOOKUP_NOT_PERMITTED,
        channel=CHANNEL_GAZETTE_BY_NUMBER,
        query_number=query_number,
        teryt=teryt,
        message=(
            "Dziennik urzędowy województwa nie jest przeszukiwany po numerze uchwały: wydawca nie potwierdził warunków "
            "ponownego wykorzystania (Task 28.6), a pobieranie jest dozwolone tylko dla adresów publicznie podlinkowanych."
            + reference
        ),
        reason_codes=(GAZETTE_LOOKUP_NOT_PERMITTED,),
    )


# --- ranking wykazu ---------------------------------------------------------------------------------------------


def rank_listing(rows: Iterable[RuListedAct], query: LookupQuery) -> list[RuListedAct]:
    """Kolejność przeglądu wierszy wykazu: najpierw najbardziej prawdopodobne (stabilnie, deterministycznie).

    Ranking tylko porządkuje; nie wyklucza żadnego wiersza (wykaz nie zawiera numeru, więc każdy wiersz może go mieć).
    """
    year = number_year(query.key)

    def score(row: RuListedAct) -> float:
        value = 3.0 * title_similarity(row.title, query.act_name)
        if row.published_act_id in query.priority_act_ids:
            value += 6.0
        if year is not None:
            if row.valid_from is None:
                value += 0.5
            elif row.valid_from.year in {year, year + 1}:
                value += 2.0
            elif year < row.valid_from.year <= year + 3:
                value += 0.75
        if query.resolution_date is not None and row.valid_from is not None:
            delta = (row.valid_from - query.resolution_date).days
            if 0 <= delta <= 400:
                value += 2.0
        if row.legal_status == "binding":
            value += 0.5
        elif row.legal_status in {"project", "in_progress"}:
            value -= 1.0
        return value

    unique = {row.published_act_id: row for row in rows}
    return sorted(unique.values(), key=lambda row: (-score(row), row.published_act_id))


def is_plausible(row: RuListedAct, query: LookupQuery) -> bool:
    """Czy wiersz ma sygnał z rankingu (rok, data albo tytuł) — tylko takie wiersze są domykane po znalezieniu trafienia."""
    year = number_year(query.key)
    if row.published_act_id in query.priority_act_ids or title_similarity(row.title, query.act_name) >= 0.6:
        return True
    if year is not None and row.valid_from is not None and row.valid_from.year in {year, year + 1}:
        return True
    if query.resolution_date is not None and row.valid_from is not None:
        return 0 <= (row.valid_from - query.resolution_date).days <= 400
    return False


# --- dopasowanie ------------------------------------------------------------------------------------------------


def _role_of(document: RuDocumentRecord, act_identifier: str | None) -> DocumentRole:
    if not document.relations:
        return "unspecified"
    own = [relation for relation, path in document.relations if act_identifier and path == act_identifier]
    relations = own or ([] if act_identifier else [relation for relation, _path in document.relations])
    if not relations:
        return "other"
    roles = [_ROLE_BY_RELATION.get(relation, "other") for relation in relations]
    return min(roles, key=lambda role: _ROLE_RANK.get(role, 9))


def match_documents(
    query: LookupQuery, act: RuListedAct, documents: ActDocuments,
    *,
    repository_downloads: bool = False,
) -> tuple[LookupMatch | None, bool]:
    """Najlepsze dopasowanie numeru w dokumentach aktu oraz znacznik „numer tylko w uchwale o przystąpieniu”."""
    key = query.key
    if key is None:
        return None, False
    best: LookupMatch | None = None
    commencement_only = False
    for document in documents.documents:
        if number_key(document.number) != key and number_key(
            document.title and _number_in_title(document.title)
        ) != key:
            continue
        role = _role_of(document, documents.act_identifier)
        if role == "commencement":
            commencement_only = True
            continue
        if role not in _TEXT_ROLES:
            continue
        link = pick_text_link(
            [item for item in document.links if classify_link(item, repository_downloads=repository_downloads)[0]],
            repository_downloads,
        )
        first = document.links[0] if document.links else None
        link_issue = None if link else classify_link(first, repository_downloads=repository_downloads)[1]
        match = LookupMatch(
            published_act_id=act.published_act_id,
            act_identifier=documents.act_identifier,
            act_title=act.title,
            act_status=act.status_text,
            act_valid_from=act.valid_from,
            commune=act.commune,
            terc=act.terc,
            document_identifier=document.identifier,
            document_title=document.title,
            document_number=document.number,
            document_role=role,
            adopted_on=adopted_on_from_title(document.title),
            published_on=document.document_date,
            journal=document.journal,
            link=link,
            link_issue=None if link else link_issue,
            page_url=first if link_issue == LOOKUP_LINK_NOT_A_DOCUMENT else None,
            gml_url=documents.url,
            gml_sha256=documents.sha256,
            fetched_at=documents.fetched_at,
        )
        if best is None or _ROLE_RANK[match.document_role] < _ROLE_RANK[best.document_role]:
            best = match
    return best, commencement_only and best is None


def _number_in_title(title: str) -> str | None:
    from app.modules.planning.domain.kimpzp_discovery import resolution_number_from_text

    return resolution_number_from_text(title)


def confidence_for(match: LookupMatch, query: LookupQuery, *, complete_scan: bool) -> float:
    """Pewność dopasowania 0–1: numer w obrębie gminy daje 0,7; zgodna data uchwalenia i tytuł dodają, rozbieżna odejmuje."""
    value = 0.7
    if query.resolution_date is not None and match.adopted_on is not None:
        value += 0.15 if query.resolution_date == match.adopted_on else -0.25
    if query.act_name and title_similarity(match.act_title, query.act_name) >= 0.6:
        value += 0.1
    if match.link is None:
        value -= 0.1
    if not complete_scan:
        value -= 0.2
    return round(max(0.05, min(value, 0.95)), 2)


def _short(match: LookupMatch) -> str:
    date_text = match.adopted_on.isoformat() if match.adopted_on else "data nieustalona"
    return f"{match.document_number or '?'} z {date_text} (akt RU {match.published_act_id}: {match.act_title or 'bez tytułu'})"


def resolve_matches(
    query: LookupQuery,
    matches: Sequence[LookupMatch],
    *,
    commencement_only: bool,
    listed: int,
    examined: int,
    downloaded: int,
    errors: int,
    listing_complete: bool,
    listing_url: str | None,
    listing_fetched_at: datetime | None,
    teryt: str | None,
) -> ResolutionLookupResult:
    """Składa wynik z dopasowań i liczników przeglądu (zasady ``no_match``/``unknown``/``unavailable`` z nagłówka modułu)."""
    complete_scan = listing_complete and examined >= listed and errors == 0
    base: dict[str, Any] = {
        "channel": CHANNEL_RU_BY_NUMBER, "query_number": query.resolution_number, "teryt": teryt,
        "listed_acts": listed, "examined_acts": examined, "downloaded_acts": downloaded,
        "listing_url": listing_url, "listing_fetched_at": listing_fetched_at,
    }
    if len(matches) >= 2:
        ordered = tuple(sorted(matches, key=lambda item: item.published_act_id))
        return ResolutionLookupResult(
            status="ambiguous", reason_code=LOOKUP_AMBIGUOUS, matches=ordered,
            reason_codes=(LOOKUP_AMBIGUOUS,),
            message=(
                f"Numer {query.resolution_number} występuje w {len(ordered)} aktach RU tej gminy: "
                + "; ".join(_short(item) for item in ordered)
                + ". System nie wybiera dokumentu automatycznie — wskaż właściwy akt."
            ),
            **base,
        )
    if len(matches) == 1:
        match = matches[0]
        codes = [LOOKUP_MATCHED]
        if not complete_scan:
            codes.append(LOOKUP_PARTIAL_SCAN)
        if match.link_issue:
            codes.append(match.link_issue)
        confidence = confidence_for(match, query, complete_scan=complete_scan)
        text = f"Znaleziono uchwałę {_short(match)} w wykazie Rejestru Urbanistycznego po numerze."
        if match.link:
            text += " Adres tekstu pochodzi z dokumentu formalnego RU."
        elif match.link_issue == LOOKUP_LINK_NOT_A_DOCUMENT:
            text += " RU podaje tylko stronę swojej aplikacji (powłoka, nie plik) — tekstu nie można pobrać."
            if match.page_url:
                text += f" Dokument można otworzyć ręcznie: {match.page_url}"
        else:
            text += " Dokument formalny w RU nie ma adresu tekstu uchwały."
        if not complete_scan:
            text += f" Przejrzano {examined} z {listed} aktów gminy, więc nie wykluczono drugiego aktu o tym numerze."
        return ResolutionLookupResult(
            status="found", reason_code=codes[-1] if match.link_issue else LOOKUP_MATCHED, matches=(match,),
            document_url=match.link, confidence=confidence, reason_codes=tuple(codes), message=text, **base,
        )
    # brak dopasowań
    if not listing_complete:
        return ResolutionLookupResult(
            status="unknown", reason_code=LOOKUP_LISTING_INCOMPLETE, reason_codes=(LOOKUP_LISTING_INCOMPLETE,),
            message="Wykaz RU gminy jest niekompletny (brak stron albo rozbieżna liczba aktów) — brak numeru nie jest dowodem.",
            **base,
        )
    if errors:
        return ResolutionLookupResult(
            status="unavailable", reason_code=LOOKUP_DOCUMENT_UNAVAILABLE, reason_codes=(LOOKUP_DOCUMENT_UNAVAILABLE,),
            message=(
                f"Nie udało się pobrać {errors} z {listed} aktów RU gminy; numer {query.resolution_number} nie został "
                "znaleziony w pozostałych, ale to nie jest dowód, że uchwały nie ma w RU."
            ),
            **base,
        )
    if examined < listed:
        return ResolutionLookupResult(
            status="unknown", reason_code=LOOKUP_SCAN_INCOMPLETE, reason_codes=(LOOKUP_SCAN_INCOMPLETE,),
            message=(
                f"Przejrzano {examined} z {listed} aktów RU gminy (limit pobrań jednego szukania); numeru "
                f"{query.resolution_number} nie znaleziono w przejrzanych. Kolejne szukanie kontynuuje przegląd z pamięci podręcznej."
            ),
            **base,
        )
    if commencement_only:
        return ResolutionLookupResult(
            status="no_match", reason_code=LOOKUP_NUMBER_IS_COMMENCEMENT_ONLY,
            reason_codes=(LOOKUP_NUMBER_IS_COMMENCEMENT_ONLY,),
            message=(
                f"Numer {query.resolution_number} w RU opisuje tylko uchwałę o przystąpieniu do sporządzenia planu, "
                "a nie tekst planu; to nie jest dowód, że plan nie obowiązuje."
            ),
            **base,
        )
    return ResolutionLookupResult(
        status="no_match", reason_code=LOOKUP_NUMBER_NOT_IN_RU, reason_codes=(LOOKUP_NUMBER_NOT_IN_RU,),
        message=(
            f"W wykazie RU gminy ({listed} akt(ów) MPZP) żaden dokument nie ma numeru {query.resolution_number}. "
            "To nie jest dowód braku planu — gmina mogła nie przekazać tej uchwały do Rejestru Urbanistycznego."
        ),
        **base,
    )
