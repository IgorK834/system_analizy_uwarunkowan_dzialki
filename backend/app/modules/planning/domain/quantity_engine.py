"""Silnik ekstrakcji ilości z ustaleń planów miejscowych oparty na leksykonie (PV3-07).

Zastępuje rozproszone wzorce regex z ``mpzp_parser_numeric``, ``mpzp_parser_descriptive`` i
``rules`` jednym mechanizmem. Przebieg:

1. **Maskowanie szumu** — stopki stron, odwołania do przepisów i identyfikatory (symbole stref)
   zamieniane spacjami tej samej długości, więc zakresy znaków pozostają prawdziwe.
2. **Podział na klauzule po znacznikach list** (``§``, ``1.``, ``1)``, ``a)``, tiret). Klauzula
   podrzędna bez własnego rzeczownika dziedziczy rzeczownik z nagłówka klauzuli nadrzędnej
   (``wysokość budynków:`` → ``- usługowych – maksimum 12 m``).
3. **Rzeczowniki parametrów** (leksykon) i **atomy wartości**: liczba z jednostką, zakres
   ``od X do Y``/``X – Y``, liczba słowna, zapis podwójny ``0,50 (50%)``.
4. **Wiązanie** atomu z rzeczownikiem (najbliższy poprzedni, bez bariery zdania, w limicie
   odległości), wyznaczenie operatora (przymiotnik przy rzeczowniku, ``maksimum``/``minimum``,
   ``nie większą niż``, ``do N``), normalizacja (``quantity_normalization``) i wykluczenia.
5. **Zakres symboli**: ``w terenie 6.6.MW/U – maksimum 55%`` obowiązuje tylko dla wskazanej
   strefy; dla innej strefy wartość jest odrzucana (``dropped``).

Wynik niesie dla każdej wartości zakres znaków i strategię, flagi przeróbek zapisu oraz
rozpiętości tekstu kwalifikatorów (warunki dla PV3-08 — wartości alternatywne, np. ``dla
dachu płaskiego``). Silnik niczego nie zgaduje: bez rzeczownika i bez zgodnej jednostki
wartość nie powstaje.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import Final, Literal

from app.modules.planning.domain.quantity_lexicon import (
    BASE_CONFIDENCE,
    COMPOUND_STOREY_PATTERN,
    DELTA_CONTEXT,
    DEGREE_LETTER_PATTERN,
    OCR_DEGREE_GARBLE,
    FAMILY_BIO,
    FAMILY_HEIGHT,
    FAMILY_IGNORE,
    FAMILY_PARKING,
    FAMILY_RETAIL,
    FAMILY_ROOF,
    FAMILY_SETBACK,
    FAMILY_STOREYS,
    HEIGHT_OTHER_NOUN,
    LEXICON_VERSION,
    MARKER_PATTERN,
    MAX_GAP_FIRST,
    MAX_GAP_NEXT,
    METER_TRAILING_STOP,
    NEUTRALIZING_NOUNS,
    NOISE_PATTERNS,
    NOUN_PREFIX_MAX,
    NOUN_PREFIX_MIN,
    NOUN_PREFIX_WINDOW,
    NUMBER_WORD_STOREY_PATTERN,
    OP_DELTA,
    OP_EXACT,
    OP_GT,
    OP_LT,
    OP_MAX,
    OP_MIN,
    OP_RANGE,
    OPERATOR_BEFORE,
    OTHER_MEASURE_BEFORE,
    PARAMETER_FAMILIES,
    PARAMETER_ORDER,
    RANK_BULLET,
    RANK_LETTER,
    RANK_PARAGRAPH,
    RANK_POINT,
    RANK_SECTION,
    UNDERGROUND_FOLLOWING,
    UNIT_DEGREE,
    UNIT_METER,
    UNIT_NONE,
    UNIT_PERCENT,
    UNIT_PLACE,
    UNIT_REGEXES,
    UNIT_STOREY,
)
from app.modules.planning.domain.quantity_normalization import (
    NormalizedQuantity,
    engine_confidence,
    normalize_quantity,
)
from app.shared.numbers import (
    NUMBER_PATTERN,
    NUMBER_WORD_PATTERN,
    negative_sign_start,
    parse_number_prefix,
    parse_number_word,
    parse_polish_number,
)
from app.shared.zone_symbol import (
    ONE_LETTER_AFTER_MEMBER_RE,
    ONE_LETTER_CLOSES_RE,
    case_matters,
    split_symbol_range_token,
)

ENGINE_VERSION: Final[str] = f"quantity-engine/1.6+{LEXICON_VERSION}"

STRATEGY_ADJECTIVE: Final[str] = "adjective"
STRATEGY_MAX_MIN_NOUN: Final[str] = "max_min_noun"
STRATEGY_COMPARATIVE: Final[str] = "comparative"
STRATEGY_UP_TO: Final[str] = "up_to"
STRATEGY_RANGE_FROM_TO: Final[str] = "range_from_to"
STRATEGY_RANGE_DASH: Final[str] = "range_dash"
STRATEGY_EXACT_WORD: Final[str] = "exact_word"
STRATEGY_BARE: Final[str] = "bare"
STRATEGY_FRAME_SETBACK: Final[str] = "frame_setback"
STRATEGY_FRAME_PARKING: Final[str] = "frame_parking"
STRATEGY_FRAME_VALUE_FIRST: Final[str] = "frame_value_first"

_SCOPE_SYMBOL_CHARS: Final[re.Pattern[str]] = re.compile(r"^[0-9A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż._/\-+]+$")
_QUALIFIER_CAP: Final[int] = 220
_ABBREVIATIONS: Final[frozenset[str]] = frozenset(
    "ust pkt lit poz art nr np tzw max min ok ww zm tj tzn m pn itp itd szt godz ha pow dz ul al im ks "
    "św dr inż mgr wg tel r w".split()
)
_SENTENCE_END: Final[re.Pattern[str]] = re.compile(r"[.!?]\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ§])")
_PRIOR_ITEM_END: Final[re.Pattern[str]] = re.compile(r"[:;,.]\s*$")
_CONNECTOR_ONLY: Final[re.Pattern[str]] = re.compile(
    r"^[\s,;:–—\-]*(?:i|oraz|lub|albo|a|natomiast|przy\s+czym)?[\s,;:–—\-]*$", re.IGNORECASE
)
_BETWEEN_CONJUNCTION: Final[re.Pattern[str]] = re.compile(
    r"(?:,\s*)?(?:\ba\s+(?=dla|w\b|z\b|przy)|przy\s+czym|natomiast|\boraz\b|\blub\b|\balbo\b|"
    r"\bi\s+(?=dla|w\s+przypadku))",
    re.IGNORECASE,
)
# Tekst po wartości jest jej warunkiem tylko, gdy zaczyna się OD RAZU słowem wprowadzającym
# (``10,0 m w przypadku budynków…``, ``15 m dla zabudowy pierzejowej``). Po przecinku, średniku,
# dwukropku albo myślniku zaczyna się zwykle inne ustalenie (``do 30°, dla zabudowy frontowej –
# kalenica równolegle…``), a ``lub dachy płaskie`` to inna alternatywa, nie warunek tej wartości.
_POST_INTRODUCER: Final[re.Pattern[str]] = re.compile(
    r"\s+(?:w\s+przypadku|dla|przy|z\s+dach\w+|w\s+(?:strefie|strefach|pasie|odległości)|"
    r"na\s+(?:terenie|części)|od\s+strony|poza|pozostał\w+)\b",
    re.IGNORECASE,
)
_APPROXIMATE_BEFORE: Final[re.Pattern[str]] = re.compile(r"(?:\bok\.|około|\bca\b\.?)\s*$", re.IGNORECASE)
_RANGE_LEAD_BEFORE: Final[re.Pattern[str]] = re.compile(r"\bod\s+$", re.IGNORECASE)
# Zakres może być zawinięty w nowej linii (``od 30° do⏎50°``), więc separator toleruje białe znaki.
# Po separatorze może wystąpić liczba ujemna (``od 1 do -3``); sam separator nie przyjmuje znaku (``5 - -3``).
_RANGE_CONNECTOR: Final[re.Pattern[str]] = re.compile(r"\s*(?P<sep>[–—−-]|do)\s*(?=[-−]?\d)", re.IGNORECASE)
# Liczba nie jest wartością, gdy zamyka numer pozycji listy (``4)``): w tekście z OCR znaczniki
# list bywają w jednej linii z treścią.
_NUMBER_TOKEN: Final[re.Pattern[str]] = re.compile(
    rf"(?<![\wąćęłńóśźż.,])(?P<num>{NUMBER_PATTERN})(?!\d)(?!\s?\))"
)
_PARENTHESIZED_PERCENT: Final[re.Pattern[str]] = re.compile(
    rf"\s*\(\s*(?P<pct>{NUMBER_PATTERN})\s*%\s*\)"
)
# Zakres symboli: ``w terenie 6.6.MW/U``, ``dla terenów A, B``, ``w pozostałych terenach``. Tylko
# słowo „teren” wiąże klauzulę z symbolami stref; ``w strefie SWZ 22`` to podstrefa (warunek).
_SCOPE_ANYWHERE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:dla|w|na)\s+(?P<kind>(?:pozostał\w+\s+(?:teren\w*|obszar\w*|zakresie)|teren\w*))\b(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_SCOPE_FILLER: Final[re.Pattern[str]] = re.compile(
    r"^\s*(?:oznaczon\w*\s+(?:na\s+rysunku\s+planu\s+)?symbol\w*\s*:?\s*|symbol\w*\s*:?\s*|:)\s*",
    re.IGNORECASE,
)
_SCOPE_FROM_WORD: Final[re.Pattern[str]] = re.compile(r"\s*od\s+(?=\S)", re.IGNORECASE)
_SETBACK_FRAME: Final[re.Pattern[str]] = re.compile(
    rf"(?:w\s+odległo\w+|odległo\w+|lini\w+\s+zabudowy)\s*"
    rf"(?P<op>do|co\s+najmniej|nie\s+mniejszej\s+niż|minimum|min\.?)?\s*[:\-–—]?\s*"
    rf"(?P<num>{NUMBER_PATTERN})\s*m\b\.?\s+od\s+"
    rf"(?:tej\s+|tych\s+|wspomnian\w+\s+)?"
    rf"(?:granic\w+|lini\w+\s+rozgraniczając\w+|lini\w+\s+zabudowy|krawędzi|osi\b|pasa)",
    re.IGNORECASE,
)
# Odległość dotyczy tego, co stoi w zdaniu najbliżej przed nią: stacje, sieci, ogrodzenia itp. to nie zabudowa.
_BUILDING_LINE: Final[re.Pattern[str]] = re.compile(r"\blini\w+\s+zabudowy", re.IGNORECASE)
_SETBACK_SUBJECT: Final[re.Pattern[str]] = re.compile(
    r"\b(?:(?P<building>budyn\w*|zabudow\w*)|(?P<other>stacj\w*|transformator\w*|śmietnik\w*|odpad\w*|ogrodze\w*"
    r"|drzew\w*|zadrzewie\w*|tablic\w*|reklam\w*|słup\w*|maszt\w*|sieci\b|przewod\w*|rurociąg\w*|kontener\w*"
    r"|urządze\w*|zbiornik\w*|studni\w*|szamb\w*|miejsc\w*\s+(?:postojow|parkingow)\w*))",
    re.IGNORECASE,
)
# Podstawa wskaźnika parkingowego. Bez oznaczenia „do weryfikacji”: lokal (mieszkalny), budynek mieszkalny, sama powierzchnia.
_PARKING_EACH: Final[re.Pattern[str]] = re.compile(r"^(?:(?:każd\w+|rozpoczęt\w+|1|jeden|jedno)\s+)+", re.IGNORECASE)
_PARKING_FLAT: Final[re.Pattern[str]] = re.compile(
    r"(?:lokal\w*|mieszkani\w+)(?:\s+mieszkaln\w+)?(?:\s+(?:lub|albo)\s+mieszkani\w+)?(?:\s+w\s+budynku(?:\s+\w+)?)?", re.IGNORECASE
)
_PARKING_HOUSE: Final[re.Pattern[str]] = re.compile(
    r"(?:dom\w*|budynek(?=\s+(?:mieszkaln|jednorodzinn)))(?:\s+(?:mieszkaln\w+|jednorodzinn\w+))*", re.IGNORECASE
)
_PARKING_AREA: Final[re.Pattern[str]] = re.compile(r"(?P<area>\d[\d\s]*?)\s*m\s?[2²]", re.IGNORECASE)
_PARKING_PLAIN_AREA: Final[re.Pattern[str]] = re.compile(
    r"(?:\s+powierzchni(?:\s+(?:użytkowej|całkowitej|sprzedaży))?)?\s*", re.IGNORECASE
)
_PARKING_COUNT: Final[re.Pattern[str]] = re.compile(
    rf"(?P<count>\d+|(?:{NUMBER_WORD_PATTERN})\b)\s+(?P<what>\w+)", re.IGNORECASE
)
PARKING_BASE_FLAG: Final[str] = "parking_base_unverified"
# Adres wiersza gołym symbolem jest wątpliwy: wartość zostaje, ale wymaga weryfikacji.
ZONE_ROW_UNVERIFIED_FLAG: Final[str] = "zone_row_unverified"
# Kąt dachu z zakazu z wyjątkiem (``roof_lists.roof_angle_polarity``): wartość zostaje, ale wymaga weryfikacji.
ROOF_EXCEPTION_FLAG: Final[str] = "roof_prohibition_exception"


def _parking_unit(per: str) -> tuple[str, bool]:
    """Jednostka wskaźnika z podstawy zapisanej w zdaniu: ``(jednostka, czy wymaga weryfikacji)``."""
    base = _PARKING_EACH.sub("", " ".join(per.split()))
    if _PARKING_FLAT.fullmatch(base):
        return "miejsca/lokal", False
    if _PARKING_HOUSE.fullmatch(base):
        return "miejsca/budynek", False
    area = _PARKING_AREA.match(base)
    if area is not None:
        # Sama powierzchnia to obsługiwana podstawa; nazwany rodzaj obiektów zawęża wskaźnik.
        named_use = _PARKING_PLAIN_AREA.fullmatch(base[area.end() :]) is None
        return f"miejsca/{''.join(area['area'].split())} m2"[:30], named_use
    count = _PARKING_COUNT.match(base)
    if count is not None:
        return f"miejsca/{count['count']} {count['what']}"[:30], True
    return f"miejsca/{(base.split() or ['?'])[0]}"[:30], True


def _non_building_distance(masked: str, floor: int, match: re.Match[str]) -> bool:
    if _BUILDING_LINE.match(match.group(0)):
        return False
    sentence_start = floor
    for barrier in re.finditer(r";|[.!?]\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ§])", masked[floor : match.start()]):
        sentence_start = floor + barrier.end()
    before = masked[sentence_start : match.start()]
    if _BUILDING_LINE.search(before):
        return False
    subjects = list(_SETBACK_SUBJECT.finditer(before))
    return bool(subjects) and subjects[-1].group("other") is not None


_BIO_VALUE_FIRST: Final[re.Pattern[str]] = re.compile(
    rf"(?P<num>{NUMBER_PATTERN})[ \t]*%\s+(?:powierzchni\w*|teren\w*|działk\w*)(?:\s+\w+){{0,3}}?\s+"
    rf"biologicznie\s+czynn\w*",
    re.IGNORECASE,
)
_PARKING_FRAME: Final[re.Pattern[str]] = re.compile(
    rf"(?P<num>{NUMBER_PATTERN}|\b(?:{NUMBER_WORD_PATTERN})\b)\s*(?:miejsc\w*|stanowisk\w*)\s+"
    rf"(?:(?:parkingow\w*|postojow\w*|do\s+parkowania)\s+)?(?:dla\s+samochod\w+\s+)?na\s+"
    rf"(?P<per>(?:{NUMBER_PATTERN}\s+)?[a-ząćęłńóśźż²0-9\s]+?)(?=[,.;:]|$)",
    re.IGNORECASE,
)


# --- struktury danych -------------------------------------------------------------------


@dataclass(frozen=True)
class ClauseScope:
    """Ograniczenie klauzuli do wskazanych stref (``w terenie 6.6.MW/U``) albo „pozostałych”."""

    kind: str  # restrict | complement | unresolved
    symbols: tuple[str, ...]
    start: int
    end: int
    # Przedziały symboli (``MN.2 – MN.11``, ``1MN-U – 5MN-U``): pary końców, rozwijane przy porównaniu.
    ranges: tuple[tuple[str, str], ...] = ()
    # Lista stref ZA wartością dotyczy tylko swojej pozycji, nie pozycji podrzędnych.
    inherited_by_children: bool = True


@dataclass(frozen=True)
class Clause:
    """Klauzula: treść od znacznika listy do następnego znacznika."""

    index: int
    marker_start: int
    start: int
    end: int
    rank: int
    parent: int | None
    scope: ClauseScope | None = None


@dataclass(frozen=True)
class NounHit:
    family: str
    start: int
    end: int
    text: str
    op_hint: str | None
    inherited: bool = False


@dataclass(frozen=True)
class Atom:
    start: int
    end: int
    kind: str  # single | range
    numbers: tuple[float, ...]
    raw_numbers: tuple[str, ...]
    unit_kind: str
    unit_text: str = ""
    range_style: str | None = None
    parenthesized_percent: float | None = None
    degree_symbol: str | None = None
    number_word: bool = False
    approximate: bool = False


@dataclass(frozen=True)
class Qualifier:
    """Rozpiętość tekstu obok wartości (kandydat na warunek).

    ``role``: ``pre`` (przed wartością), ``post`` (po wartości), ``lead`` (człon klauzuli przed
    rzeczownikiem), ``clause`` (kwalifikator całej klauzuli dla kolejnych wartości), ``header``
    (nagłówek rodzica).
    """

    start: int
    end: int
    role: str


@dataclass(frozen=True)
class QuantityMatch:
    """Wartość z tekstu wraz z zakresem znaków, strategią i śladem dopasowania."""

    parameter: str
    family: str
    value: float
    unit: str | None
    raw_value: str
    start: int
    end: int
    operator: str
    strategy: str
    flags: tuple[str, ...]
    noun: str | None
    noun_start: int | None
    noun_end: int | None
    clause_start: int
    clause_end: int
    qualifiers: tuple[Qualifier, ...] = ()
    scope_symbols: tuple[str, ...] = ()
    scope_kind: str | None = None
    per_text: str | None = None

    @property
    def confidence(self) -> float:
        """Pewność silnika (przed kalibracją PV3-09): bazowa × kary za przeróbki zapisu."""
        return engine_confidence(self.flags)


@dataclass(frozen=True)
class DroppedQuantity:
    """Wartość rozpoznana, ale świadomie nieprzypisana (inna strefa, odległość, wykluczenie)."""

    start: int
    end: int
    reason: str
    raw_value: str


@dataclass
class QuantityExtraction:
    matches: list[QuantityMatch] = field(default_factory=list)
    dropped: list[DroppedQuantity] = field(default_factory=list)


# --- maskowanie i klauzule --------------------------------------------------------------


def mask_text(text: str) -> str:
    """Zastępuje szum (stopki, odwołania, identyfikatory) spacjami; zachowuje długość i nowe linie."""
    chars = list(text)
    for pattern in NOISE_PATTERNS:
        for match in pattern.finditer(text):
            for index in range(match.start(), match.end()):
                if chars[index] != "\n":
                    chars[index] = " "
    return "".join(chars)


def _has_sentence_barrier(gap: str) -> bool:
    for match in _SENTENCE_END.finditer(gap):
        token = re.search(r"([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+)$", gap[: match.start()])
        if token is not None and token.group(1).lower() in _ABBREVIATIONS:
            continue
        return True
    return False


def _previous_line_closes_item(text: str, position: int) -> bool:
    """Czy poprzednia niepusta linia kończy pozycję (``:;,.``) albo jest samym znacznikiem."""
    before = text[:position].rstrip("\n \t")
    line = before.rsplit("\n", 1)[-1]
    if not line.strip():
        return True
    if _PRIOR_ITEM_END.search(line):
        return True
    return MARKER_PATTERN.fullmatch(line.strip() + " ") is not None or bool(re.fullmatch(r"[-–—−•·᠆]", line.strip()))


def split_clauses(text: str) -> list[Clause]:
    """Dzieli tekst na klauzule po znacznikach list i wiąże każdą z klauzulą nadrzędną."""
    ranks = {
        "section": RANK_SECTION,
        "paragraph": RANK_PARAGRAPH,
        "point": RANK_POINT,
        "letter": RANK_LETTER,
        "bullet": RANK_BULLET,
    }
    markers: list[tuple[int, int, int]] = []
    for match in MARKER_PATTERN.finditer(text):
        kind = match.lastgroup or ""
        if kind == "bullet":
            tail = text[match.end() : match.end() + 12].lstrip(" \t\n")
            # ``– 0,3 (30%)`` w środku zawiniętego zdania to kontynuacja, nie tiret listy.
            if tail[:1].isdigit() and not _previous_line_closes_item(text, match.start()):
                continue
        # Powtórzone tiret (``--``) to zagnieżdżenie głębiej o poziom na każdy dodatkowy znak.
        depth = len(match.group("bullet")) - 1 if kind == "bullet" else 0
        markers.append((match.start(), match.end(), ranks[kind] + depth))

    spans: list[tuple[int, int, int, int]] = []  # (marker_start, content_start, end, rank)
    first_start = markers[0][0] if markers else len(text)
    if first_start > 0 or not markers:
        spans.append((0, 0, first_start if markers else len(text), -1))
    for position, (marker_start, content_start, rank) in enumerate(markers):
        end = markers[position + 1][0] if position + 1 < len(markers) else len(text)
        spans.append((marker_start, content_start, end, rank))

    clauses: list[Clause] = []
    stack: list[Clause] = []
    for index, (marker_start, content_start, end, rank) in enumerate(spans):
        while stack and stack[-1].rank >= rank:
            stack.pop()
        parent = stack[-1].index if stack else None
        clause = Clause(
            index=index,
            marker_start=marker_start,
            start=content_start,
            end=end,
            rank=rank,
            parent=parent,
        )
        clauses.append(clause)
        if rank >= 0:  # tekst przed pierwszym znacznikiem nie jest nagłówkiem niczego
            stack.append(clause)
    return clauses


def _is_symbol_token(token: str) -> bool:
    if not _SCOPE_SYMBOL_CHARS.match(token):
        return False
    if token.islower():
        return False
    uppercase = sum(1 for char in token if char.isupper())
    # Same cyfry (``22``, ``0,01``) to liczba, nie symbol; symbol ma literę wielką i drugą wielką
    # albo cyfrę (``MN``, ``1U``, ``230_U``).
    return uppercase >= 2 or (uppercase >= 1 and any(char.isdigit() for char in token))


# Symbol jednoliterowy (``W``, ``C``) wygląda jak przyimek albo znacznik listy, więc jest członem listy tylko, gdy to
# żądana strefa, stoi wielką literą po „symbol…” albo po innym członie listy (przecinek, „i”, „oraz”) i sam domyka
# człon. Ustalenie należy do jednego wywołania ``extract_quantities``.
_ONE_LETTER_TARGET: ContextVar[str | None] = ContextVar("quantity_one_letter_target", default=None)
_ONE_LETTER_AFTER_WORD: Final[re.Pattern[str]] = re.compile(r"\bsymbol\w*\s*:?\s*$", re.IGNORECASE)


def _is_one_letter_member(rest: str, start: int, end: int, listed: bool) -> bool:
    """Czy litera w ``rest[start:end]`` (kropkę końcową pomija wołający) jest żądaną strefą w liście stref."""
    target = _ONE_LETTER_TARGET.get()
    token = rest[start:end].rstrip(".")
    if target is None or len(token) != 1 or not token.isupper() or token.casefold() != target:
        return False
    before = rest[:start]
    introduced = ONE_LETTER_AFTER_MEMBER_RE.search(before) if listed else _ONE_LETTER_AFTER_WORD.search(before)
    return introduced is not None and ONE_LETTER_CLOSES_RE.match(rest, start + 1) is not None


_SYMBOL_SEPARATOR: Final[re.Pattern[str]] = re.compile(
    r"\s*(?P<sep>,|\boraz\b|\blub\b|\bi\b|[–—−-]|\bdo\b)\s*(?=\S)", re.IGNORECASE
)
_SYMBOL_TOKEN: Final[re.Pattern[str]] = re.compile(r"\s*(?P<tok>[^\s,;:()]+)")


def _parse_symbol_list(
    rest: str, cursor: int, accepts: Callable[[str], bool] = _is_symbol_token
) -> tuple[list[str], list[tuple[str, str]], int]:
    """Lista symboli stref od ``cursor``: ``(symbole, przedziały, koniec)``; ``accepts`` — co jest symbolem."""
    symbols: list[str] = []
    ranges: list[tuple[str, str]] = []
    while cursor < len(rest):
        token_match = _SYMBOL_TOKEN.match(rest, cursor)
        if token_match is None:
            break
        token = token_match.group("tok").rstrip(".")
        token_end = token_match.end()
        if token.endswith("-") and (broken := _SYMBOL_TOKEN.match(rest, token_end)) is not None:
            # Przedział przełamany na łączniku (``1PU-`` / ``6PU`` w następnym wierszu) to jeden zapis.
            joined = token + broken.group("tok").rstrip(".")
            if "\n" in rest[token_end : broken.start("tok")] and split_symbol_range_token(joined) is not None:
                token, token_end = joined, broken.end()
        one_letter = accepts is _is_symbol_token and _is_one_letter_member(
            rest, token_match.start("tok"), token_end, bool(symbols or ranges)
        )
        if not accepts(token) and not one_letter:
            break
        cursor = token_end
        separator = _SYMBOL_SEPARATOR.match(rest, cursor)
        following = _SYMBOL_TOKEN.match(rest, separator.end()) if separator is not None else None
        follower = following.group("tok").rstrip(".") if following is not None else ""
        hyphen_range = split_symbol_range_token(token)
        if hyphen_range is not None:  # ``1MNU-20MNU`` bez odstępów: jeden token, ale przedział stref
            ranges.append(hyphen_range)
            if separator is None or following is None or not (
                accepts(follower)
                or (accepts is _is_symbol_token and _is_one_letter_member(rest, following.start("tok"), following.end(), True))
            ):
                break
            cursor = separator.end()
            continue
        if (
            separator is not None
            and following is not None
            and accepts(follower)
            and separator.group("sep").lower() in {"–", "—", "−", "-", "do"}
        ):
            ranges.append((token, follower))  # ``MN.2 – MN.11``: przedział, rozwijany przy porównaniu
            cursor = following.end()
            separator = _SYMBOL_SEPARATOR.match(rest, cursor)
            following = _SYMBOL_TOKEN.match(rest, separator.end()) if separator is not None else None
            if separator is None or following is None or not (
                accepts(following.group("tok").rstrip("."))
                or (accepts is _is_symbol_token and _is_one_letter_member(rest, following.start("tok"), following.end(), True))
            ):
                break
            cursor = separator.end()
            continue
        symbols.append(token)
        if separator is None or following is None or not (
            accepts(follower)
            or (accepts is _is_symbol_token and _is_one_letter_member(rest, following.start("tok"), following.end(), True))
        ):
            break
        cursor = separator.end()
    return symbols, ranges, cursor


_DESCRIPTION_THEN_DASH: Final[re.Pattern[str]] = re.compile(r"\s[–—-]\s+")


# Lista stref bywa zapisana w kilku członach: ``dla terenu 1MN i terenu 2MN``, ``…, terenów 3MN``,
# ``… oraz na terenie 4MN``.
_ZONE_LIST_LEAD: Final[re.Pattern[str]] = re.compile(
    r"\b(?:dla|w|na)\s+(?:pozostał\w+\s+(?:teren\w*|obszar\w*|zakresie)|teren\w*)", re.IGNORECASE
)
_LIST_CONJUNCTION: Final[re.Pattern[str]] = re.compile(r"\s*(?:i|oraz|a\s+także)\s*", re.IGNORECASE)
_LIST_CONTINUATION: Final[re.Pattern[str]] = re.compile(
    r"\s*(?:,(?:\s*(?:i|oraz|a\s+także)\b)?|\bi\b|\boraz\b|\ba\s+także\b)\s*teren\w*\s+(?:(?:oznaczon\w*\s+)?(?:(?:o\s+)?symbol\w*\s*:?\s*))?",
    re.IGNORECASE,
)
# ``… odpowiednio 9 m i 12 m``: liczby należą do kolejnych stref, a nie wszystkie do każdej.
_RESPECTIVELY: Final[re.Pattern[str]] = re.compile(r"\bodpowiednio\b", re.IGNORECASE)


# ``dla terenu 22MN, dla terenu 35MN:`` — człon po przecinku z powtórzonym przyimkiem. Sam przecinek oddziela też
# osobne zapisy, więc lista powstaje tylko, gdy po ostatnim członie jest wyraźne domknięcie, a przed pierwszym nie stoi
# wartość (w ``9 m dla terenu 22MN, dla terenu 35MN: 12 m`` drugi człon otwiera własny zapis).
_REPEATED_JOINT: Final[re.Pattern[str]] = re.compile(r"\s*,\s*(?:(?:i|oraz|a\s+także)\s+)?", re.IGNORECASE)
_LEAD_WORD: Final[re.Pattern[str]] = re.compile(r"(?P<word>dla|w|na)\s+teren\w*", re.IGNORECASE)
_REPEATED_LIST_CLOSER: Final[re.Pattern[str]] = re.compile(
    r"[ \t]*(?:\n\s*)?(?::|[–—]|-(?=\s)|;|\.(?!\d)|ustala\s+się\b|$)|[ \t]*\n\s*(?:\d{1,2}[.)]|[a-z]\)|[•᠆])\s",
    re.IGNORECASE,
)
_QUANTITY_BEFORE: Final[re.Pattern[str]] = re.compile(r"\d\s*(?:%|°|º|m2\b|m²|m\b|ha\b)")


def _join_repeated(text: str, scope: ClauseScope, limit: int) -> ClauseScope:
    """Dopina człony ``, dla terenu X`` do listy, która zaczyna się tym samym przyimkiem; inaczej lista bez zmian."""
    first = _LEAD_WORD.match(text, scope.start)
    if first is None:
        return scope
    # Początek pozycji, w której stoi lista: ostatni znacznik listy, średnik albo koniec zdania (w oknie przed listą).
    before = text[max(0, scope.start - 300) : scope.start]
    cuts = [m.end() for pattern in (MARKER_PATTERN, _SENTENCE_END) for m in pattern.finditer(before)]
    if _QUANTITY_BEFORE.search(before, max(0, before.rfind(";"), *cuts)):
        return scope
    joined = scope
    while True:
        joint = _REPEATED_JOINT.match(text, joined.end, limit) or _LIST_CONJUNCTION.match(text, joined.end, limit)
        if joint is None:
            break
        lead = _LEAD_WORD.match(text, joint.end(), limit)
        if lead is None or lead["word"].lower() != first["word"].lower():
            break
        other = _detect_list(text, joint.end(), limit)
        if other is None or other.start != joint.end() or other.kind != "restrict":
            break
        joined = replace(
            joined, symbols=joined.symbols + other.symbols, ranges=joined.ranges + other.ranges, end=other.end
        )
    return joined if joined is not scope and _REPEATED_LIST_CLOSER.match(text, joined.end) else scope


def _join_list(text: str, scope: ClauseScope, limit: int) -> ClauseScope:
    """Dopina do listy stref jej dalsze człony łączone spójnikiem albo przecinkiem, najdalej do ``limit``."""
    while scope.kind == "restrict":
        if (more := _LIST_CONTINUATION.match(text, scope.end, limit)) is not None:
            symbols, ranges, cursor = _parse_symbol_list(text[:limit], more.end())
        elif (
            (joint := _LIST_CONJUNCTION.match(text, scope.end, limit)) is not None
            and _ZONE_LIST_LEAD.match(text, joint.end(), limit) is not None
            and (other := _detect_list(text, joint.end(), limit)) is not None
            and other.start == joint.end()
            and other.kind == "restrict"
        ):
            symbols, ranges, cursor = list(other.symbols), list(other.ranges), other.end
        elif (repeated := _join_repeated(text, scope, limit)) is not scope:
            scope = repeated
            continue
        else:
            break
        if not symbols and not ranges:
            break
        scope = replace(scope, symbols=scope.symbols + tuple(symbols), ranges=scope.ranges + tuple(ranges), end=cursor)
    return scope


# --- wiersze adresowane gołym symbolem ----------------------------------------------------
# ``dla MW.14: 18 m``, ``w MW.1 – 38 m``, ``MW.2, MW.3: …``. Goły symbol jest ryzykowniejszy niż „teren X”, więc
# token jest symbolem tylko, gdy ma litery i cyfry w tej samej postaci co symbol żądanej strefy. Listy czyta ten
# sam kod (``_parse_symbol_list``); strefy z symbolem bez cyfr (``MN``) nie korzystają z tej ścieżki.

_UPPER: Final[str] = "A-ZĄĆĘŁŃÓŚŹŻ"
_LETTERS: Final[str] = "A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż"
_BARE_SYMBOL_FORMS: Final[tuple[re.Pattern[str], ...]] = (
    # numer przed literami: ``1MN``, ``7U``, ``6.6.MW/U``, ``22KD-D``
    re.compile(
        rf"\d{{1,3}}(?:\.\d{{1,3}})*\.?[{_UPPER}][{_LETTERS}]{{0,5}}(?:[./_-][{_LETTERS}]{{1,5}})*(?:\.?\d{{1,3}})?"
    ),
    # litery, kropka, numer: ``MW.2``, ``Uk.1``, ``MW/U.69`` (bez numeracji rzymskiej ``II.2``)
    re.compile(
        rf"(?![IVXL]{{2,}}\.)[{_UPPER}][{_LETTERS}]{{0,5}}(?:[./_-][{_UPPER}][{_LETTERS}]{{0,5}})*"
        rf"\.\d{{1,3}}[A-Za-z]?(?:\.\d{{1,3}})*"
    ),
    # litery i numer bez kropki: ``MN1``, ``A1MN``
    re.compile(rf"[{_UPPER}]{{1,6}}\d{{1,3}}[{_UPPER}]{{0,4}}"),
)
_ZONE_WORD_HEAD: Final[re.Pattern[str]] = re.compile(r"(?:dla|w|na)\s+(?:teren|pozosta)", re.IGNORECASE)
# Zapisy o kształcie symbolu, które nim nie są (arkusze, sieci i technologie).
_NOT_SYMBOLS: Final[frozenset[str]] = frozenset("A0 A1 A2 A3 A4 M2 M3 2D 3D 4G 5G".split())
_BARE_LEAD: Final[re.Pattern[str]] = re.compile(r"\b(?:dla|w|na)(?:\s+|\s*:\s*)(?=\S)", re.IGNORECASE)
_ROW_START: Final[re.Pattern[str]] = re.compile(r"[;,:]\s*|\n[ \t]*")
# Koniec wartości przed przecinkiem (``38 m,``, ``30%,``), nie koniec symbolu (``1Up,``).
_VALUE_END: Final[re.Pattern[str]] = re.compile(r"(?:%|°|º|(?<![\w.])\d+(?:,\d+)?(?:\s*(?:m2|m²|m|ha))?)\s*$")
_ROW_TERMINATOR: Final[re.Pattern[str]] = re.compile(r"\s*[:–—-]")
_ADDRESS_JOINT: Final[re.Pattern[str]] = re.compile(
    r"\s*(?:,(?:\s*(?:i|oraz|a\s+także)\b)?|\bi\b|\boraz\b|\ba\s+także\b)\s*", re.IGNORECASE
)
# Lista urwana na tokenie, który może być symbolem w innej postaci (``MW.1 i ZP``).
_ADDRESS_GOES_ON: Final[re.Pattern[str]] = re.compile(
    r"\s*(?:,|\bi\b|\boraz\b|\blub\b|\ba\s+także\b)\s*(?:(?:dla|w|na)\s+)?(?P<tok>[^\s,;:()]+)"
)
# Między adresem a wartością zaczyna się zapis o czymś innym.
_OTHER_ADDRESSEE: Final[re.Pattern[str]] = re.compile(r";|pozostał|\breszt|\binn(?:e|y|a|ych|ym)\b", re.IGNORECASE)
# Teren jako sąsiad, punkt odniesienia albo wzór, a nie adresat (w tej samej pozycji przed symbolem).
_ROW_RELATION: Final[re.Pattern[str]] = re.compile(r"\bod\b(?!\s+\d)|\bjak\b|analogiczn|wzdłuż", re.IGNORECASE)
# To samo w nagłówku nadrzędnym: ``linie zabudowy od dróg:`` i pod nim ``a) KDD.1 – 6 m``.
_HEADER_RELATION: Final[re.Pattern[str]] = re.compile(
    r"\bod\s+(?:strony|lini|granic|dr[óo]g|ulic|teren|krawędzi|osi)|odległoś", re.IGNORECASE
)
_ADDRESS_END: Final[re.Pattern[str]] = re.compile(r"\s*(?:[,;.)]|\n|$)")


def is_bare_symbol(token: str) -> bool:
    """Czy token ma postać symbolu strefy z literami i cyfrą (którakolwiek z trzech postaci)."""
    return token not in _NOT_SYMBOLS and any(form.fullmatch(token) for form in _BARE_SYMBOL_FORMS)


def _symbol_form(symbol: str) -> re.Pattern[str] | None:
    compact = symbol.strip().rstrip(".")
    return next((form for form in _BARE_SYMBOL_FORMS if form.fullmatch(compact)), None)


def _bare_token(form: re.Pattern[str]) -> Callable[[str], bool]:
    def accepts(token: str) -> bool:
        ends = split_symbol_range_token(token) or (token,)
        return all(form.fullmatch(end) is not None and end not in _NOT_SYMBOLS for end in ends)

    return accepts


def _bare_addresses(text: str, start: int, end: int, form: re.Pattern[str]) -> list[ClauseScope]:
    """Adresy gołym symbolem w ``[start, end)``: po „dla/w/na” albo na początku wiersza przed „:”/myślnikiem."""
    accepts = _bare_token(form)
    positions = {(match.start(), match.end(), True) for match in _BARE_LEAD.finditer(text, start, end)}
    positions.add((start, start, False))
    for match in _ROW_START.finditer(text, start, end):
        if match.group(0)[0] == "\n" and not _previous_line_closes_item(text, match.start() + 1):
            continue
        # Po przecinku wiersz zaczyna się dopiero za wartością; inaczej to dalszy ciąg wyliczenia symboli.
        before = text[start : match.start() + 1].rstrip().rstrip()
        if before.endswith(",") and _VALUE_END.search(before[:-1]) is None:
            continue
        positions.add((match.end(), match.end(), False))
    found: list[ClauseScope] = []
    for lead, cursor, has_preposition in sorted(positions):
        if found and lead < found[-1].end:
            continue
        symbols, ranges, stop = _parse_symbol_list(text[:end], cursor, accepts)
        if not symbols and not ranges:
            continue
        if not has_preposition:
            if _ROW_TERMINATOR.match(text, stop, end) is None:
                continue
            while cursor < stop and text[cursor].isspace():
                cursor += 1
            lead = cursor
        found.append(ClauseScope("restrict", tuple(symbols), lead, stop, tuple(ranges)))
    if not found:
        return found
    words = _word_lists(text, start, end)
    return [a for a in found if not any(a.start < w.end and w.start < a.end for w in words)]


def _addresses(text: str, start: int, end: int, form: re.Pattern[str]) -> list[ClauseScope]:
    """Wszystkie adresy w ``[start, end)``, gdy jest wśród nich goły symbol (inaczej pusta lista)."""
    bare = _bare_addresses(text, start, end, form)
    if not bare:
        return []
    merged: list[ClauseScope] = []
    for scope in sorted([*bare, *_word_lists(text, start, end)], key=lambda item: (item.start, -item.end)):
        if merged and scope.start < merged[-1].end:
            continue
        previous = merged[-1] if merged else None
        if previous is not None and previous.kind == scope.kind == "restrict" and _ADDRESS_JOINT.fullmatch(
            text, previous.end, scope.start
        ):
            merged[-1] = replace(
                previous,
                symbols=previous.symbols + scope.symbols,
                ranges=previous.ranges + scope.ranges,
                end=scope.end,
            )
        else:
            merged.append(scope)
    return merged


def _clean_address(text: str, clauses: list[Clause], clause: Clause, address: ClauseScope, value_start: int) -> bool:
    """Czy adres jednoznacznie obejmuje wartość od ``value_start`` — tylko wtedy wolno ją odrzucić."""
    low, _high = _item_bounds(text, clause, address.start)
    prefix = text[low : address.start]
    if _ROW_RELATION.search(prefix) or _RELATION_WORDS.search(prefix) or _SCOPE_EXCEPTION.search(prefix):
        return False
    for ancestor in _header_clauses(text, clauses, clause):
        header = text[ancestor.start : ancestor.end]
        if _HEADER_RELATION.search(header) or _SCOPE_EXCEPTION.search(header):
            return False
    goes_on = _ADDRESS_GOES_ON.match(text, address.end, clause.end)
    if goes_on is not None and _is_symbol_token(goes_on["tok"].rstrip(".")):
        return False
    between = text[address.end : max(address.end, value_start)]
    return _OTHER_ADDRESSEE.search(between) is None and not _has_sentence_barrier(between)


def _detect_scope(
    text: str, start: int, end: int, prefix_end: int | None = None, window: int = 320, *, join: bool = True
) -> ClauseScope | None:
    """Zakres symboli klauzuli (``_detect_list``) razem z dopisanymi członami listy."""
    scope = _detect_list(text, start, end, prefix_end, window)
    if scope is None or not join:
        return scope
    limit = min(end, start + window)
    if prefix_end is not None:
        limit = min(limit, max(prefix_end, start))
    return _join_list(text, scope, limit)


def _detect_list(text: str, start: int, end: int, prefix_end: int | None = None, window: int = 320) -> ClauseScope | None:
    """Zakres symboli w prefiksie klauzuli: ``w terenie 6.6.MW/U -``, ``dla terenu MN.2:``.

    ``prefix_end`` to początek pierwszej wartości klauzuli — zakres szukany jest przed nią, bo
    po wartości symbole są objaśnieniem (``60% powierzchni działki … w terenie 230_U``).
    """
    region_end = min(end, start + window)
    if prefix_end is not None:
        region_end = min(region_end, max(prefix_end, start))
    region = text[start:region_end]
    match = _SCOPE_ANYWHERE.search(region)
    if match is None:
        return None
    kind_word = match.group("kind").lower()
    rest = match.group("rest")
    rest_offset = start + match.start("rest")
    if kind_word.startswith("pozosta"):
        return ClauseScope("complement", (), start + match.start(), rest_offset)
    filler = _SCOPE_FILLER.match(rest)
    list_start = filler.end() if filler else 0
    from_word = _SCOPE_FROM_WORD.match(rest, list_start)  # ``w terenach od A2 do A4 - …``: przedział z „od”
    symbols, ranges, cursor = _parse_symbol_list(rest, from_word.end() if from_word else list_start)
    if not symbols and not ranges:
        # ``w Terenie zabudowy mieszkaniowej jednorodzinnej - MN.1:``: opis terenu, myślnik, symbole.
        for dash in _DESCRIPTION_THEN_DASH.finditer(rest[:140]):
            symbols, ranges, cursor = _parse_symbol_list(rest, dash.end())
            if symbols or ranges:
                break
    if not symbols and not ranges:
        return None
    return ClauseScope("restrict", tuple(symbols), start + match.start(), rest_offset + cursor, tuple(ranges))


_SCOPE_AFTER_VALUE: Final[re.Pattern[str]] = re.compile(r"\b(?:dla|w|na)\s+teren\w*", re.IGNORECASE)
_SCOPE_EXCEPTION: Final[re.Pattern[str]] = re.compile(r"wyj[ąa]t|wyłącz|z\s+zastrzeż|poza\s+teren", re.IGNORECASE)


def _detect_postfix_scope(text: str, clause: Clause, atoms: list[Atom]) -> ClauseScope | None:
    """Pozycja listy ``- 55% na terenach: 1MN, 2MN…``: lista stref stoi ZA wartością.

    Zakres powstaje tylko w pozycji punktu, litery albo tiretu z jedną wartością danego rodzaju, gdy lista
    następuje bezpośrednio po wartości albo zamyka pozycję. Objaśnienie typu ``60% powierzchni działki na
    terenie X`` w zwykłym zdaniu nie ogranicza wartości.
    """
    if clause.rank < RANK_POINT or not atoms:
        return None
    value = atoms[0]
    if sum(atom.unit_kind == value.unit_kind for atom in atoms) != 1:
        return None
    for match in _SCOPE_AFTER_VALUE.finditer(text, value.end, clause.end):
        if _SCOPE_EXCEPTION.search(text, max(clause.start, value.start - 60), match.start()):
            return None
        rest = text[match.end() : clause.end]
        filler = _SCOPE_FILLER.match(rest)
        list_start = filler.end() if filler else 0
        from_word = _SCOPE_FROM_WORD.match(rest, list_start)
        symbols, ranges, cursor = _parse_symbol_list(rest, from_word.end() if from_word else list_start)
        if not symbols and not ranges:
            continue
        adjacent = not text[value.end : match.start()].strip(" \t\n,")
        scope = ClauseScope("restrict", tuple(symbols), match.start(), match.end() + cursor, tuple(ranges), False)
        if not _RESPECTIVELY.search(text, clause.start, clause.end):
            scope = _join_list(text, scope, clause.end)
        closes = not text[scope.end : clause.end].strip(" \t\n,;.")
        if adjacent or closes:
            return scope
    return None


_SYMBOL_HEADER: Final[re.Pattern[str]] = re.compile(r"\bsymbol\w*", re.IGNORECASE)


def _detect_symbol_prefix(text: str, clause: Clause, clauses: list[Clause]) -> ClauseScope | None:
    """Pozycja listy typu ``MN – 60 % powierzchni działki`` pod nagłówkiem „oznaczonych … symbolami:”.

    Sam symbol na początku klauzuli to zakres tylko wtedy, gdy nagłówek wyraźnie wylicza symbole
    (inaczej ``MN – tereny zabudowy mieszkaniowej`` byłoby definicją, nie ograniczeniem wartości).
    """
    head = text[clause.start : min(clause.end, clause.start + 160)]
    symbols, ranges, cursor = _parse_symbol_list(head, 0)
    if not symbols and not ranges:
        return None
    after = re.match(r"\s*[–—:-]\s*(?=\S)", head[cursor:])
    if after is None:
        return None
    for ancestor in _ancestors(clauses, clause):
        header = text[ancestor.start : min(ancestor.end, ancestor.start + 400)]
        colon = header.find(":")
        if _SYMBOL_HEADER.search(header[: colon if colon != -1 else len(header)]) is not None:
            return ClauseScope("restrict", tuple(symbols), clause.start, clause.start + cursor, tuple(ranges))
    return None


# --- rzeczowniki ------------------------------------------------------------------------


def _compile_noun_patterns() -> tuple[tuple[str, re.Pattern[str]], ...]:
    patterns: list[tuple[str, re.Pattern[str]]] = []
    for family, spec in PARAMETER_FAMILIES.items():
        for noun in spec.nouns:
            patterns.append((family, re.compile(noun, re.IGNORECASE)))
    for noun in (HEIGHT_OTHER_NOUN, *NEUTRALIZING_NOUNS):
        patterns.append((FAMILY_IGNORE, re.compile(noun, re.IGNORECASE)))
    return tuple(patterns)


_NOUN_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = _compile_noun_patterns()


def _prefix_hint(masked: str, noun_start: int, floor: int) -> str | None:
    window = masked[max(floor, noun_start - NOUN_PREFIX_WINDOW) : noun_start]
    cut = max(window.rfind(":"), window.rfind(";"), window.rfind("\n\n"))
    digit = re.search(r"\d(?!.*\d)", window)
    if digit is not None:
        cut = max(cut, digit.end())
    window = window[cut + 1 :] if cut >= 0 else window
    has_max = NOUN_PREFIX_MAX.search(window) is not None
    has_min = NOUN_PREFIX_MIN.search(window) is not None
    if has_max == has_min:
        return None
    return OP_MAX if has_max else OP_MIN


def find_nouns(masked: str, start: int, end: int, families: Collection[str] | None = None) -> list[NounHit]:
    """Rzeczowniki parametrów w ``[start, end)`` bez nakładania; dłuższe i konkretne wygrywają."""
    candidates: list[NounHit] = []
    for family, pattern in _NOUN_PATTERNS:
        for match in pattern.finditer(masked, start, end):
            candidates.append(
                NounHit(family, match.start(), match.end(), match.group(0), _prefix_hint(masked, match.start(), start))
            )
    candidates.sort(key=lambda hit: (hit.start, -(hit.end - hit.start), hit.family == FAMILY_IGNORE))
    chosen: list[NounHit] = []
    for hit in candidates:
        if chosen and hit.start < chosen[-1].end:
            continue
        chosen.append(hit)
    if families is not None:
        wanted = set(families)
        chosen = [hit for hit in chosen if hit.family in wanted or hit.family == FAMILY_IGNORE]
    return chosen


# --- atomy wartości ---------------------------------------------------------------------


def _detect_unit(masked: str, position: int, limit: int) -> tuple[str, str, int, str | None]:
    """Jednostka po liczbie: ``(rodzaj, tekst, koniec, znak_stopnia)``; spacja opcjonalna."""
    rest = masked[position:limit]
    space = 1 if rest[:1] in {" ", "\u00a0"} else 0
    for kind, regex in UNIT_REGEXES:
        match = regex.match(rest, space)
        if match is not None:
            symbol = match.group(0) if kind == UNIT_DEGREE else None
            if symbol is not None and symbol not in {"°", "º", "˚"}:
                symbol = "stopni"
            return kind, match.group(0), position + match.end(), symbol
    letter = DEGREE_LETTER_PATTERN.match(rest, 0)
    if letter is not None:
        return UNIT_DEGREE, "o", position + letter.end(), "o"
    garble = OCR_DEGREE_GARBLE.match(rest, 0)
    if garble is not None:
        return UNIT_DEGREE, garble.group(0), position + garble.end(), "garble"
    return UNIT_NONE, "", position, None


_BARE_NUMBER_WORD: Final[re.Pattern[str]] = re.compile(
    rf"(?<![\wąćęłńóśźż])(?P<word>{NUMBER_WORD_PATTERN})(?![\wąćęłńóśźż])", re.IGNORECASE
)
_INLINE_LIST_NUMBER: Final[re.Pattern[str]] = re.compile(r"\.\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])")


def _is_inline_list_number(masked: str, match: re.Match[str], start: int) -> bool:
    """``5. W zakresie…`` w jednej linii z poprzednim zdaniem: numer ustępu, nie wartość."""
    raw = match.group("num")
    if not raw.isdigit() or len(raw) > 2:
        return False
    if _INLINE_LIST_NUMBER.match(masked, match.end()) is None:
        return False
    before = masked[max(start, match.start() - 3) : match.start()].rstrip(" \t")
    return before == "" or before[-1] in ".;:!?"


def find_atoms(masked: str, start: int, end: int) -> list[Atom]:
    """Atomy wartości w ``[start, end)``: liczby z jednostką, zakresy, liczby słowne."""
    atoms: list[Atom] = []
    cursor = start
    while True:
        match = _NUMBER_TOKEN.search(masked, cursor, end)
        if match is None:
            break
        raw = match.group("num")
        try:
            number = parse_polish_number(raw)
        except ValueError:
            cursor = match.end()
            continue
        if _is_inline_list_number(masked, match, start):
            cursor = match.end()
            continue
        # Znak minus należy do liczby (``-5 m``, ``−20%``, ``od -2 do 3``); myślnik zakresu (``5-10``) nie.
        sign_at = negative_sign_start(masked, match.start())
        if sign_at is not None and sign_at >= start:
            number = -number
            raw = masked[sign_at : match.start()] + raw
            lead_start = sign_at
        else:
            lead_start = match.start()
        unit_kind, unit_text, atom_end, symbol = _detect_unit(masked, match.end(), end)
        raw_numbers = [raw]
        numbers = [number]
        range_style: str | None = None
        connector = _RANGE_CONNECTOR.match(masked, atom_end)
        if connector is not None and match.end() <= atom_end:
            sep = connector.group("sep").lower()
            lead_in = _RANGE_LEAD_BEFORE.search(masked[max(start, lead_start - 24) : lead_start]) is not None
            if sep != "do" or lead_in:
                second_sign = connector.end() if masked.startswith(("-", "\u2212"), connector.end()) else None
                second = _NUMBER_TOKEN.match(masked, connector.end() + (1 if second_sign is not None else 0), end)
                if second is not None:
                    second_kind, second_text, second_end, second_symbol = _detect_unit(masked, second.end(), end)
                    compatible = unit_kind == second_kind or UNIT_NONE in (unit_kind, second_kind)
                    if compatible:
                        try:
                            second_number = parse_polish_number(second.group("num"))
                        except ValueError:
                            numbers = [number]
                        else:
                            numbers.append(-second_number if second_sign is not None else second_number)
                            raw_numbers.append(("-" if second_sign is not None else "") + second.group("num"))
                            if unit_kind == UNIT_NONE:
                                unit_kind, unit_text, symbol = second_kind, second_text, second_symbol
                            atom_end = second_end
                            range_style = "from_to" if sep == "do" else "dash"
        atom_start = lead_start
        if range_style == "from_to":
            # ``od 30° do 45°``: zapis surowy zakresu zaczyna się od ``od``.
            window_start = max(start, lead_start - 24)
            lead = _RANGE_LEAD_BEFORE.search(masked[window_start:lead_start])
            if lead is not None:
                atom_start = window_start + lead.start()
        parenthesized: float | None = None
        if len(numbers) == 1 and unit_kind == UNIT_NONE:
            paren = _PARENTHESIZED_PERCENT.match(masked, atom_end)
            if paren is not None:
                try:
                    parenthesized = parse_polish_number(paren.group("pct"))
                except ValueError:
                    parenthesized = None
                else:
                    atom_end = paren.end()
        approximate = _APPROXIMATE_BEFORE.search(masked[max(start, lead_start - 8) : lead_start]) is not None
        atoms.append(
            Atom(
                start=atom_start,
                end=atom_end,
                kind="range" if len(numbers) == 2 else "single",
                numbers=tuple(numbers),
                raw_numbers=tuple(raw_numbers),
                unit_kind=unit_kind,
                unit_text=unit_text,
                range_style=range_style,
                parenthesized_percent=parenthesized,
                degree_symbol=symbol,
                approximate=approximate,
            )
        )
        cursor = max(atom_end, match.end())
    for word_match in NUMBER_WORD_STOREY_PATTERN.finditer(masked, start, end):
        value = parse_number_word(word_match.group("word"))
        if value is not None:
            atoms.append(
                Atom(
                    start=word_match.start(),
                    end=word_match.end(),
                    kind="single",
                    numbers=(float(value),),
                    raw_numbers=(word_match.group(0),),
                    unit_kind=UNIT_STOREY,
                    unit_text=word_match.group("unit"),
                    number_word=True,
                )
            )
    for bare_word in _BARE_NUMBER_WORD.finditer(masked, start, end):
        value = parse_number_word(bare_word.group("word"))
        if value is not None:
            atoms.append(
                Atom(
                    start=bare_word.start(),
                    end=bare_word.end(),
                    kind="single",
                    numbers=(float(value),),
                    raw_numbers=(bare_word.group(0),),
                    unit_kind=UNIT_NONE,
                    number_word=True,
                )
            )
    for compound in COMPOUND_STOREY_PATTERN.finditer(masked, start, end):
        value = parse_number_prefix(compound.group("word"))
        if value is not None:
            atoms.append(
                Atom(
                    start=compound.start(),
                    end=compound.end(),
                    kind="single",
                    numbers=(float(value),),
                    raw_numbers=(compound.group(0),),
                    unit_kind=UNIT_STOREY,
                    unit_text="",
                    number_word=True,
                )
            )
    atoms.sort(key=lambda atom: (atom.start, -atom.end))  # przy tym samym początku wygrywa dłuższy atom
    unique: list[Atom] = []
    for atom in atoms:
        if unique and atom.start < unique[-1].end:
            continue
        unique.append(atom)
    return unique


# --- ramki jednostkowe: odsunięcie od granicy i miejsca postojowe -----------------------


@dataclass(frozen=True)
class Frame:
    parameter: str
    family: str
    value: float
    unit: str | None
    start: int
    end: int
    strategy: str
    operator: str
    flags: tuple[str, ...]
    per_text: str | None = None
    location_only: bool = False


def _is_negative_number(masked: str, number_start: int, floor: int) -> bool:
    """Czy liczba zaczynająca się w ``number_start`` ma przed sobą znak minus (ramki nie przyjmują ujemnych)."""
    sign_at = negative_sign_start(masked, number_start)
    return sign_at is not None and sign_at >= floor


def _find_frames(masked: str, start: int, end: int) -> list[Frame]:
    frames: list[Frame] = []
    for match in _SETBACK_FRAME.finditer(masked, start, end):
        if _is_negative_number(masked, match.start("num"), start):
            continue
        try:
            number = parse_polish_number(match.group("num"))
        except ValueError:
            continue
        op_word = (match.group("op") or "").lower()
        # ``w odległości do 4,0 m od tej granicy`` to strefa obowiązywania innego limitu, nie odsunięcie.
        location_only = op_word == "do" or _non_building_distance(masked, start, match)
        normalized = normalize_quantity(FAMILY_SETBACK, number, unit_kind=UNIT_METER, raw_number=match.group("num"))
        if normalized is None:
            continue
        frames.append(
            Frame(
                parameter="setback_m",
                family=FAMILY_SETBACK,
                value=normalized.value,
                unit="m",
                start=match.start(),
                end=match.end(),
                strategy=STRATEGY_FRAME_SETBACK,
                operator=OP_MIN if op_word and not location_only else OP_EXACT,
                flags=normalized.flags,
                location_only=location_only,
            )
        )
    for match in _PARKING_FRAME.finditer(masked, start, end):
        if _is_negative_number(masked, match.start("num"), start):
            continue
        raw = match.group("num")
        number = parse_number_word(raw) if not raw[:1].isdigit() else None
        if number is None:
            try:
                number = parse_polish_number(raw)
            except ValueError:
                continue
        normalized = normalize_quantity(FAMILY_PARKING, float(number), unit_kind=UNIT_PLACE, raw_number=raw)
        if normalized is None:
            continue
        per_text = " ".join(match.group("per").split())
        unit, unverified = _parking_unit(per_text)
        flags = (
            *normalized.flags,
            *(("number_word",) if not raw[:1].isdigit() else ()),
            *((PARKING_BASE_FLAG,) if unverified else ()),
        )
        frames.append(
            Frame(
                parameter="parking_minimum",
                family=FAMILY_PARKING,
                value=normalized.value,
                unit=unit,
                start=match.start(),
                end=match.end(),
                strategy=STRATEGY_FRAME_PARKING,
                operator=OP_MIN,
                flags=flags,
                per_text=per_text,
            )
        )
    for match in _BIO_VALUE_FIRST.finditer(masked, start, end):
        number_start = match.start("num")
        if _is_negative_number(masked, number_start, start):
            continue
        percent_end = masked.index("%", match.end("num")) + 1
        op_found = _operator_before(masked, number_start, start)
        operator = op_found[0] if op_found else OP_MIN
        if operator != OP_MIN and operator != OP_EXACT:
            continue  # ``do 30% powierzchni biologicznie czynnej`` nie jest minimum
        try:
            number = parse_polish_number(match.group("num"))
        except ValueError:
            continue
        normalized = normalize_quantity(FAMILY_BIO, number, unit_kind=UNIT_PERCENT, raw_number=match.group("num"))
        if normalized is None:
            continue
        frames.append(
            Frame(
                parameter="min_biologically_active_percent",
                family=FAMILY_BIO,
                value=normalized.value,
                unit="percent",
                start=op_found[1] if op_found else number_start,
                end=percent_end,
                strategy=STRATEGY_FRAME_VALUE_FIRST,
                operator=OP_MIN,
                flags=normalized.flags,
            )
        )
    frames.sort(key=lambda frame: frame.start)
    return frames


# --- operator wartości ------------------------------------------------------------------


def _operator_before(masked: str, atom_start: int, floor: int) -> tuple[str, int, str] | None:
    window_start = max(floor, atom_start - 48)
    window = masked[window_start:atom_start]
    best: tuple[str, int, str] | None = None
    for operator, regex in OPERATOR_BEFORE:
        match = regex.search(window)
        # Najdalej na lewo = najdłuższe dopasowanie: ``nie większą niż`` wygrywa z ``większą niż``.
        if match is not None and (best is None or window_start + match.start() < best[1]):
            word = match.group(0).strip(" :-–—,")
            best = (operator, window_start + match.start(), word)
    return best


def _operator_strategy(word: str) -> str:
    lowered = word.lower()
    if re.search(r"niż|przekrac|nieprzekrac", lowered):
        return STRATEGY_COMPARATIVE
    if lowered == "do":
        return STRATEGY_UP_TO
    if lowered.startswith(("maksimum", "minimum", "max", "min")) and not lowered.startswith(("maksymaln", "minimaln")):
        return STRATEGY_MAX_MIN_NOUN
    if lowered.startswith(("maksymaln", "minimaln")):
        return STRATEGY_ADJECTIVE
    return STRATEGY_EXACT_WORD


# --- wiązanie ---------------------------------------------------------------------------


def _clean_span(text: str, start: int, end: int) -> tuple[int, int]:
    """Obcina separatory i spójniki z brzegów rozpiętości (nie zmienia treści wewnątrz)."""
    segment = text[start:end]
    lead = re.match(r"[\s:–—\-,;]*(?:(?:a|i|oraz|lub|albo|natomiast|przy\s+czym)\b[\s:–—\-,;]*)?", segment, re.IGNORECASE)
    start += lead.end() if lead else 0
    trail = re.search(r"[\s:–—\-,;]*(?:\b(?:a|i|oraz|lub|albo)\b[\s:–—\-,;]*)?$", text[start:end], re.IGNORECASE)
    if trail is not None and trail.start() > 0:
        end = start + trail.start()
    return start, max(start, end)


def _cap_pre(text: str, start: int, end: int) -> tuple[int, int]:
    """Skraca kwalifikator PRZED wartością do ostatniego zdania i ``_QUALIFIER_CAP`` znaków."""
    start = max(start, end - _QUALIFIER_CAP)
    barrier = None
    # Granica zdania wymaga wielkiej litery po kropce, więc patrzymy o jeden znak za ``end``.
    for match in _SENTENCE_END.finditer(text, start, min(len(text), end + 1)):
        token = re.search(r"([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+)$", text[start : match.start()])
        if token is None or token.group(1).lower() not in _ABBREVIATIONS:
            barrier = match.end()
    return (min(barrier, end) if barrier is not None else start), end


def _cap_post(text: str, start: int, end: int) -> tuple[int, int]:
    end = min(end, start + _QUALIFIER_CAP)
    for match in _SENTENCE_END.finditer(text, start, end):
        token = re.search(r"([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+)$", text[start : match.start()])
        if token is None or token.group(1).lower() not in _ABBREVIATIONS:
            end = match.start() + 1
            break
    semicolon = text.find(";", start, end)
    if semicolon != -1:
        end = semicolon
    return start, end


@dataclass
class _Bound:
    atom: Atom
    noun: NounHit
    clause: Clause
    family: str
    op: str | None
    op_start: int | None
    op_word: str | None
    pre_floor: int
    gap_connector: bool
    extra_flags: tuple[str, ...] = ()


def _resolve_family(noun_family: str, atom: Atom) -> str | None:
    """Rodzina wartości dla pary rzeczownik–jednostka; ``None`` = niezgodne."""
    if noun_family in (FAMILY_HEIGHT, FAMILY_STOREYS):
        if atom.unit_kind == UNIT_STOREY:
            return FAMILY_STOREYS
        if atom.unit_kind == UNIT_METER:
            return FAMILY_HEIGHT
        if atom.unit_kind == UNIT_NONE and noun_family == FAMILY_STOREYS:
            return FAMILY_STOREYS
        return None
    spec = PARAMETER_FAMILIES.get(noun_family)
    if spec is None or atom.unit_kind not in spec.accepted_units:
        return None
    if atom.number_word and atom.unit_kind == UNIT_NONE:
        return None  # liczba słowna bez jednostki (``jednej działce``) to wartość tylko dla kondygnacji
    return noun_family


def _build_matches(
    text: str,
    bound: _Bound,
    *,
    clause_start: int,
    pre_span: tuple[int, int],
    post_span: tuple[int, int],
    header_spans: tuple[tuple[int, int], ...],
    scope: ClauseScope | None,
    extra_qualifiers: tuple[Qualifier, ...] = (),
) -> list[QuantityMatch]:
    atom, noun, family = bound.atom, bound.noun, bound.family
    if any(number < 0 for number in atom.numbers):
        # Żadna rodzina parametrów planu (wysokość, kondygnacje, procenty, intensywność, kąt, odsunięcie,
        # miejsca) nie ma wartości ujemnych: zapis ``-5 m`` albo ``od -2 do 3`` nie może zostać odczytany
        # jako 5 ani jako jednostronne ``do 3``. Atom zajmuje swój zakres, więc jego liczb nikt nie dopasuje ponownie.
        return []
    spec = PARAMETER_FAMILIES[family]
    flags: list[str] = []
    if noun.inherited:
        flags.append("inherited_noun")
    if atom.number_word:
        flags.append("number_word")
    if atom.approximate:
        flags.append("approximate")
    flags.extend(bound.extra_flags)

    if atom.kind == "range":
        operators: list[str] = [OP_MIN, OP_MAX]
        strategy = STRATEGY_RANGE_FROM_TO if atom.range_style == "from_to" else STRATEGY_RANGE_DASH
        if atom.range_style == "dash":
            flags.append("range_dash")
        values = list(atom.numbers)
    else:
        explicit = bound.op
        operator = explicit or noun.op_hint or spec.default_operator
        if explicit is None and noun.op_hint is None and spec.implied_operator_flag:
            flags.append("operator_implied")
        if explicit is not None:
            strategy = _operator_strategy(bound.op_word or "")
        elif noun.op_hint is not None:
            strategy = STRATEGY_ADJECTIVE
        else:
            strategy = STRATEGY_BARE
        # Roof angle bez kierunku to wartość stała: obie granice równe tej samej liczbie.
        operators = [OP_MIN, OP_MAX] if (family == FAMILY_ROOF and operator == OP_EXACT) else [operator]
        values = [atom.numbers[0]] * len(operators)

    end = atom.end
    start = bound.op_start if bound.op_start is not None else atom.start
    raw_value = " ".join(text[start:end].split())
    results: list[QuantityMatch] = []
    for operator, number in zip(operators, values):
        parameter = spec.names.get(operator)
        if parameter is None:
            continue
        raw_number = atom.raw_numbers[0 if operator != OP_MAX or atom.kind == "single" else 1]
        normalized: NormalizedQuantity | None = normalize_quantity(
            family,
            number,
            unit_kind=atom.unit_kind,
            raw_number=raw_number,
            parenthesized_percent=atom.parenthesized_percent,
            degree_symbol=atom.degree_symbol,
        )
        if normalized is None:
            continue
        results.append(
            QuantityMatch(
                parameter=parameter,
                family=family,
                value=normalized.value,
                unit=spec.unit,
                raw_value=raw_value,
                start=start,
                end=end,
                operator=(OP_RANGE if atom.kind == "range" else operator),
                strategy=strategy,
                flags=tuple(dict.fromkeys([*flags, *normalized.flags])),
                noun=noun.text if noun.text else None,
                noun_start=noun.start,
                noun_end=noun.end,
                clause_start=clause_start,
                clause_end=bound.clause.end,
                qualifiers=(
                    *((Qualifier(*pre_span, "pre"),) if pre_span[1] > pre_span[0] else ()),
                    *((Qualifier(*post_span, "post"),) if post_span[1] > post_span[0] else ()),
                    *extra_qualifiers,
                    *(Qualifier(h_start, h_end, "header") for h_start, h_end in header_spans),
                ),
                scope_symbols=scope.symbols if scope is not None else (),
                scope_kind=scope.kind if scope is not None else None,
            )
        )
    return results


def _ancestors(clauses: list[Clause], clause: Clause) -> list[Clause]:
    chain: list[Clause] = []
    parent = clause.parent
    while parent is not None:
        chain.append(clauses[parent])
        parent = clauses[parent].parent
    return chain


def _effective_scope(clauses: list[Clause], clause: Clause) -> tuple[ClauseScope | None, Clause | None]:
    for candidate in (clause, *_ancestors(clauses, clause)):
        if candidate.scope is not None and (candidate is clause or candidate.scope.inherited_by_children):
            return candidate.scope, candidate
    return None, None


def _header_end(masked: str, clause: Clause, first_atom_start: int | None) -> int:
    colon = masked.find(":", clause.start, clause.end)
    candidates = [clause.end]
    if colon != -1:
        candidates.append(colon + 1)
    if first_atom_start is not None:
        candidates.append(first_atom_start)
    return min(candidates)


def extract_quantities(
    text: str,
    *,
    target_symbol: str | None = None,
    families: Collection[str] | None = None,
) -> QuantityExtraction:
    """Wydobywa ilości z tekstu ustaleń; ``target_symbol`` ogranicza wartości do tej strefy.

    Bez ``target_symbol`` wartości z klauzul ograniczonych do symboli (``w terenie X``) zostają
    z zapisanym ``scope_symbols``; z nim — wartości przypisane do INNYCH stref trafiają do
    ``dropped`` (``other_zone``). ``families`` zawęża wynik do wybranych rodzin parametrów.
    """
    target = "".join((target_symbol or "").split())
    token = _ONE_LETTER_TARGET.set(target.casefold() if len(target) == 1 and target.isalpha() else None)
    try:
        return _extract(text, target_symbol, families)
    finally:
        _ONE_LETTER_TARGET.reset(token)


def _extract(text: str, target_symbol: str | None, families: Collection[str] | None) -> QuantityExtraction:
    masked = mask_text(text)
    clauses = split_clauses(text)
    result = QuantityExtraction()
    wanted = set(families) if families is not None else None

    per_clause_nouns: dict[int, list[NounHit]] = {}
    per_clause_atoms: dict[int, list[Atom]] = {}
    for clause in clauses:
        per_clause_nouns[clause.index] = find_nouns(masked, clause.start, clause.end, None)
        per_clause_atoms[clause.index] = find_atoms(masked, clause.start, clause.end)
    scoped: list[Clause] = []
    for clause in clauses:
        first_atom = per_clause_atoms[clause.index][0].start if per_clause_atoms[clause.index] else None
        scope = _detect_scope(
            text, clause.start, clause.end, first_atom, join=_RESPECTIVELY.search(text, clause.start, clause.end) is None
        )
        if scope is None:
            scope = _detect_symbol_prefix(text, clause, scoped + [clause])
        if scope is None:
            scope = _detect_postfix_scope(text, clause, per_clause_atoms[clause.index])
        scoped.append(replace(clause, scope=scope))
    clauses = scoped

    all_matches: list[tuple[QuantityMatch, Clause]] = []
    for clause in clauses:
        for match in _extract_clause(text, masked, clauses, clause, per_clause_nouns, per_clause_atoms, result):
            all_matches.append((match, clause))

    kept = _apply_zone_scope(text, clauses, all_matches, target_symbol, result, per_clause_atoms)
    kept = _allowed_roof_angles(text, kept, result)
    for match in kept:
        if wanted is None or match.family in wanted:
            result.matches.append(match)
    order = {name: index for index, name in enumerate(PARAMETER_ORDER)}
    result.matches.sort(key=lambda m: (order.get(m.parameter, len(order)), m.start, m.end))
    return result


def _allowed_roof_angles(text: str, matches: list[QuantityMatch], result: QuantityExtraction) -> list[QuantityMatch]:
    """Bez kątów dachów zakazanych; zakaz z wyjątkiem zostaje do weryfikacji."""
    # Import w funkcji: ``roof_lists`` korzysta z ``split_clauses`` tego modułu.
    from app.modules.planning.domain.roof_lists import roof_angle_polarity

    kept: list[QuantityMatch] = []
    for match in matches:
        if match.family != FAMILY_ROOF:
            kept.append(match)
            continue
        polarity = roof_angle_polarity(text, match.start, match.end)
        if polarity == "excluded":
            result.dropped.append(DroppedQuantity(match.start, match.end, "prohibited_roof", match.raw_value))
        elif polarity == "exception":
            kept.append(replace(match, flags=(*match.flags, ROOF_EXCEPTION_FLAG)))
        else:
            kept.append(match)
    return kept


def _inherited_noun(
    clauses: list[Clause],
    clause: Clause,
    nouns: dict[int, list[NounHit]],
    atoms_by_clause: dict[int, list[Atom]],
    text: str,
) -> tuple[NounHit | None, Clause | None]:
    candidates = _ancestors(clauses, clause)
    preamble = clauses[0] if clauses and clauses[0].rank == -1 and clause.rank >= 0 else None
    if preamble is not None and not candidates and text[preamble.start : preamble.end].rstrip().endswith(":"):
        # Nagłówek bez znacznika listy (``wysokość zabudowy:`` w pierwszej linii) też dziedziczy dalej.
        candidates = [preamble]
    for ancestor in candidates:
        own = nouns[ancestor.index]
        if not own:
            continue
        atoms = atoms_by_clause[ancestor.index]
        first_atom = atoms[0].start if atoms else None
        header = [hit for hit in own if first_atom is None or hit.start < first_atom]
        if header:
            hit = header[-1]
            return (
                NounHit(hit.family, clause.start, clause.start, hit.text, hit.op_hint, inherited=True),
                ancestor,
            )
    return None, None


def _extract_clause(
    text: str,
    masked: str,
    clauses: list[Clause],
    clause: Clause,
    per_clause_nouns: dict[int, list[NounHit]],
    per_clause_atoms: dict[int, list[Atom]],
    result: QuantityExtraction,
) -> list[QuantityMatch]:
    own_nouns = per_clause_nouns[clause.index]
    frames = _find_frames(masked, clause.start, clause.end)
    atoms = [
        atom
        for atom in per_clause_atoms[clause.index]
        if not any(frame.start <= atom.start < frame.end for frame in frames)
    ]
    if not own_nouns and not frames and not atoms:
        return []

    inherited: NounHit | None = None
    inherited_from: Clause | None = None
    needs_inheritance = bool(atoms) and (not own_nouns or atoms[0].start < own_nouns[0].start)
    if needs_inheritance:
        inherited, inherited_from = _inherited_noun(clauses, clause, per_clause_nouns, per_clause_atoms, text)

    scope, _scope_clause = _effective_scope(clauses, clause)
    # Nagłówki wpływające na wartość: klauzula, z której odziedziczono rzeczownik, i bezpośredni
    # rodzic (``dla budynków gospodarczych i garażowych:``). Wyższych przodków (opis całego § albo
    # przeznaczenia terenu) nie bierzemy: to cel strefy, nie warunek wartości.
    header_clauses: list[Clause] = []
    if inherited_from is not None:
        header_clauses.append(inherited_from)
    if clause.parent is not None and clauses[clause.parent] not in header_clauses:
        header_clauses.append(clauses[clause.parent])
    header_spans: tuple[tuple[int, int], ...] = tuple(
        span
        for span in (
            _clean_span(text, *_cap_pre(text, header.start, _header_end(masked, header, None)))
            for header in header_clauses
        )
        if span[1] > span[0]
    )

    events: list[tuple[int, str, object]] = []
    for hit in own_nouns:
        events.append((hit.start, "noun", hit))
    for atom in atoms:
        events.append((atom.start, "atom", atom))
    for frame in frames:
        events.append((frame.start, "frame", frame))
    events.sort(key=lambda item: (item[0], {"noun": 0, "frame": 1, "atom": 2}[item[1]]))

    delta_context = DELTA_CONTEXT.search(masked, clause.start, _header_end(masked, clause, None)) is not None or any(
        DELTA_CONTEXT.search(masked, ancestor.start, _header_end(masked, ancestor, None)) is not None
        for ancestor in _ancestors(clauses, clause)
    )

    current: NounHit | None = inherited
    anchor_end = clause.start
    bound_count = 0
    skipped_since_anchor = 0
    bounds: list[_Bound] = []
    pre_floor = clause.start
    emitted: list[QuantityMatch] = []

    for _position, kind, payload in events:
        if kind == "noun":
            current = payload  # type: ignore[assignment]
            anchor_end = current.end  # type: ignore[union-attr]
            bound_count = 0
            skipped_since_anchor = 0
            pre_floor = anchor_end
            continue
        if kind == "frame":
            frame: Frame = payload  # type: ignore[assignment]
            if frame.location_only:
                result.dropped.append(DroppedQuantity(frame.start, frame.end, "location_distance", text[frame.start : frame.end]))
                continue
            emitted.append(
                QuantityMatch(
                    parameter=frame.parameter,
                    family=frame.family,
                    value=frame.value,
                    unit=frame.unit,
                    raw_value=" ".join(text[frame.start : frame.end].split()),
                    start=frame.start,
                    end=frame.end,
                    operator=frame.operator,
                    strategy=frame.strategy,
                    flags=frame.flags,
                    noun=None,
                    noun_start=None,
                    noun_end=None,
                    clause_start=clause.start,
                    clause_end=clause.end,
                    qualifiers=(
                        *(
                            (Qualifier(lead[0], lead[1], "lead"),)
                            if (lead := _clean_span(text, *_cap_pre(text, clause.start, frame.start)))[1] > lead[0]
                            else ()
                        ),
                        *(Qualifier(start, end, "header") for start, end in header_spans),
                    ),
                    scope_symbols=scope.symbols if scope is not None else (),
                    scope_kind=scope.kind if scope is not None else None,
                    per_text=frame.per_text,
                )
            )
            continue

        atom: Atom = payload  # type: ignore[assignment]
        if delta_context:
            result.dropped.append(DroppedQuantity(atom.start, atom.end, "delta_context", text[atom.start : atom.end]))
            continue
        if current is not None:
            gap = masked[anchor_end : atom.start]
            limit = MAX_GAP_FIRST if bound_count == 0 else MAX_GAP_NEXT
            if len(gap) > limit or _has_sentence_barrier(gap):
                current = None  # rzeczownik za daleko albo w poprzednim zdaniu
        if atom.unit_kind == UNIT_STOREY and (
            current is None or current.family not in (FAMILY_HEIGHT, FAMILY_STOREYS, FAMILY_IGNORE)
        ):
            # ``do trzech kondygnacji``, ``jednokondygnacyjne`` mają jednostkę w sobie: liczba kondygnacji
            # jest parametrem bez osobnego rzeczownika, o ile jest operator albo to przymiotnik złożony.
            storey_op = _operator_before(masked, atom.start, clause.start)
            if (storey_op is not None and storey_op[0] in {OP_MAX, OP_MIN, OP_EXACT}) or atom.unit_text == "":
                if not UNDERGROUND_FOLLOWING.match(masked, atom.end):
                    bounds.append(
                        _Bound(
                            atom=atom,
                            noun=NounHit(FAMILY_STOREYS, atom.start, atom.start, "", None),
                            clause=clause,
                            family=FAMILY_STOREYS,
                            op=storey_op[0] if storey_op else None,
                            op_start=storey_op[1] if storey_op else None,
                            op_word=storey_op[2] if storey_op else None,
                            pre_floor=clause.start,
                            gap_connector=True,
                            extra_flags=() if storey_op is not None else ("noun_implied",),
                        )
                    )
            continue
        if current is None:
            continue
        gap = masked[anchor_end : atom.start]
        if current.family == FAMILY_IGNORE:
            result.dropped.append(DroppedQuantity(atom.start, atom.end, "excluded_noun", text[atom.start : atom.end]))
            anchor_end = atom.end
            bound_count += 1
            continue
        family = _resolve_family(current.family, atom)
        if family is None:
            skipped_since_anchor += 1
            continue
        if atom.unit_kind == UNIT_METER and METER_TRAILING_STOP.match(masked, atom.end):
            skipped_since_anchor += 1
            continue
        if OTHER_MEASURE_BEFORE.search(masked[max(clause.start, atom.start - 40) : atom.start]):
            skipped_since_anchor += 1
            continue
        if atom.unit_kind == UNIT_STOREY and UNDERGROUND_FOLLOWING.match(masked, atom.end):
            skipped_since_anchor += 1
            continue
        op_found = _operator_before(masked, atom.start, max(pre_floor, anchor_end if bound_count else pre_floor))
        if op_found is not None and op_found[0] == OP_GT and family == FAMILY_RETAIL:
            # ``zakaz obiektów handlowych o powierzchni sprzedaży powyżej 2000 m²``: próg zakazu to limit.
            op_found = (OP_MAX, op_found[1], op_found[2])
        if op_found is not None and op_found[0] in {OP_GT, OP_LT, OP_DELTA}:
            reason = "delta" if op_found[0] == OP_DELTA else "threshold"
            result.dropped.append(DroppedQuantity(atom.start, atom.end, reason, text[atom.start : atom.end]))
            skipped_since_anchor += 1
            continue
        connector = bool(_CONNECTOR_ONLY.match(gap)) if bound_count else True
        if atom.unit_kind == UNIT_NONE and atom.kind == "single":
            if skipped_since_anchor and op_found is None:
                continue
            if bound_count and op_found is None and not connector:
                continue
        elif atom.unit_kind == UNIT_NONE and atom.kind == "range" and skipped_since_anchor and op_found is None:
            continue
        if atom.kind == "range":
            op_found = None
        bound = _Bound(
            atom=atom,
            noun=current,
            clause=clause,
            family=family,
            op=op_found[0] if op_found else None,
            op_start=op_found[1] if op_found else None,
            op_word=op_found[2] if op_found else None,
            pre_floor=anchor_end,
            gap_connector=connector,
        )
        bounds.append(bound)
        bound_count += 1
        anchor_end = atom.end
        pre_floor = atom.end

    emitted.extend(
        _matches_for_bounds(text, bounds, clause, header_spans, scope, [position for position, _k, _p in events])
    )
    return emitted


def _matches_for_bounds(
    text: str,
    bounds: list[_Bound],
    clause: Clause,
    header_spans: tuple[tuple[int, int], ...],
    scope: ClauseScope | None,
    event_starts: list[int],
) -> list[QuantityMatch]:
    matches: list[QuantityMatch] = []
    first_pre: tuple[int, int] = (0, 0)
    lead_span: tuple[int, int] = (0, 0)
    for index, bound in enumerate(bounds):
        atom_start = bound.op_start if bound.op_start is not None else bound.atom.start
        previous = bounds[index - 1] if index else None
        following = bounds[index + 1] if index + 1 < len(bounds) else None

        pre_start = previous.atom.end if previous is not None else (bound.noun.end if not bound.noun.inherited else clause.start)
        pre_end = atom_start
        if previous is not None and pre_end > pre_start:
            between = text[pre_start:pre_end]
            conjunction = _BETWEEN_CONJUNCTION.search(between)
            if conjunction is not None:
                pre_start = pre_start + conjunction.end()
            elif not re.search(r"[:–—\-]\s*$", between):
                pre_start = pre_end  # bez separatora przed wartością tekst należy do poprzedniej wartości
            else:
                comma = between.find(",")
                if comma != -1:
                    pre_start = pre_start + comma + 1
        pre_span = _clean_span(text, *_cap_pre(text, pre_start, pre_end))
        if index == 0:
            first_pre = pre_span
            if not bound.noun.inherited and bound.noun.start > clause.start:
                lead_span = _clean_span(text, *_cap_pre(text, clause.start, bound.noun.start))

        post_start = bound.atom.end
        post_end = min([clause.end, *(e for e in event_starts if e >= post_start)]) if following is None else clause.end
        if _POST_INTRODUCER.match(text, post_start) is None:
            post_end = post_start  # tekst po wartości nie jest jej warunkiem
        elif following is not None:
            next_start = following.op_start if following.op_start is not None else following.atom.start
            between = text[post_start:next_start]
            conjunction = _BETWEEN_CONJUNCTION.search(between)
            if conjunction is not None:
                post_end = post_start + conjunction.start()
            elif re.search(r"[:–—\-]\s*$", between):
                comma = between.find(",")
                post_end = post_start + (comma if comma != -1 else 0)
            else:
                post_end = next_start
        post_span = _cap_post(text, *_clean_span(text, post_start, post_end))

        # Człon przed rzeczownikiem (``dla budynków mieszkalnych: wysokość …``) i tekst przed pierwszą
        # wartością dotyczą całej klauzuli, więc kolejne wartości dostają je jako kwalifikatory „clause”.
        shared = (first_pre, lead_span) if index else ()
        extra = tuple(
            Qualifier(span[0], span[1], "clause") for span in shared if span[1] > span[0]
        ) + (
            (Qualifier(lead_span[0], lead_span[1], "lead"),) if index == 0 and lead_span[1] > lead_span[0] else ()
        )
        matches.extend(
            _build_matches(
                text,
                bound,
                clause_start=clause.start,
                pre_span=pre_span,
                post_span=post_span,
                header_spans=header_spans,
                scope=scope,
                extra_qualifiers=extra,
            )
        )
    return matches


# --- zakres strefy ----------------------------------------------------------------------


def _symbol_key(symbol: str) -> str:
    """Klucz porównania symboli: bez odstępów i kropek, wielkości liter oraz pomyłek OCR.

    Porównanie służy do ODRZUCANIA wartości innych stref, więc ma być wyrozumiałe: pomyłka OCR
    (``AIMN`` zamiast ``A1MN``) nie może usunąć wartości z własnej sekcji strefy.
    """
    key = re.sub(r"[\s.]", "", symbol)
    if not case_matters(key):
        key = key.upper()
    return key.translate(str.maketrans({"I": "1", "L": "1", "O": "0"}))


_ORDINAL: Final[re.Pattern[str]] = re.compile(r"^(?P<pre>.*?)(?P<num>\d+)(?P<suf>\D*)$")


def _range_contains(first: str, last: str, target: str) -> bool | None:
    """Czy przedział symboli (``MN.2 – MN.11``, ``1MN-U – 5MN-U``, ``1.4.MW/U – 1.9.MW/U``) obejmuje cel.

    Symbol rozkłada się na przedrostek, ostatni numer i przyrostek; przedział ma oba końce z tym samym
    przedrostkiem i przyrostkiem. Cel o innym przedrostku albo przyrostku jest poza przedziałem (``6.6.MW/U`` nie
    leży w ``1.4.MW/U – 1.9.MW/U``); ``None`` = końce przedziału nie tworzą rodziny, więc nie wiadomo.
    """
    fold = str if case_matters(target) else str.upper
    a, b, t = (fold(re.sub(r"\s", "", item)) for item in (first, last, target))
    ma, mb, mt = (_ORDINAL.match(item) for item in (a, b, t))
    if ma and mb and (ma["pre"] or ma["suf"]) and (ma["pre"], ma["suf"]) == (mb["pre"], mb["suf"]):
        if mt and (mt["pre"], mt["suf"]) == (ma["pre"], ma["suf"]):
            return int(ma["num"]) <= int(mt["num"]) <= int(mb["num"])
        return False
    return None


def symbol_key(symbol: str) -> str:
    """Publiczny klucz porównania symboli (``_symbol_key``)."""
    return _symbol_key(symbol)


def range_contains(first: str, last: str, target: str) -> bool | None:
    """Publiczne porównanie przedziału symboli (``_range_contains``)."""
    return _range_contains(first, last, target)


def _scope_mentions(scope: ClauseScope, target: str) -> bool | None:
    """Czy zakres klauzuli obejmuje strefę docelową: ``True``/``False``; ``None`` = nie da się rozstrzygnąć."""
    key = _symbol_key(target)
    if key in {_symbol_key(symbol) for symbol in scope.symbols}:
        return True
    verdicts = [_range_contains(first, last, target) for first, last in scope.ranges]
    if any(verdict is True for verdict in verdicts):
        return True
    if any(verdict is None for verdict in verdicts):
        return None
    return False


def _zone_verdict(
    scope: ClauseScope, sibling_mentions: Sequence[bool | None], target: str
) -> Literal["keep", "unverified", "other_zone", "residual_unresolved"]:
    """Czy zapis objęty zakresem ``scope`` dotyczy strefy ``target``.

    ``sibling_mentions`` rozstrzyga „pozostałe tereny”: to wyniki porównania list stref z rodzeństwa.
    ``unverified`` — przedziału symboli nie da się porównać ze strefą.
    """
    if scope.kind == "restrict":
        verdict = _scope_mentions(scope, target)
        if verdict is None:
            return "unverified"
        return "keep" if verdict else "other_zone"
    if any(verdict is True for verdict in sibling_mentions):
        return "other_zone"
    # MP-09: zbioru resztowego nie znamy (jedno z rodzeństwa nie daje się porównać ze strefą) — nie zgadujemy.
    if any(verdict is None for verdict in sibling_mentions):
        return "residual_unresolved"
    return "keep"


def _apply_zone_scope(
    text: str,
    clauses: list[Clause],
    matches: list[tuple[QuantityMatch, Clause]],
    target_symbol: str | None,
    result: QuantityExtraction,
    atoms: dict[int, list[Atom]],
) -> list[QuantityMatch]:
    """Odrzuca wartości przypisane do innych stref; „pozostałe tereny” rozstrzyga po rodzeństwie."""
    if target_symbol is None:
        return [match for match, _clause in matches]
    form = _symbol_form(target_symbol)
    rows: dict[int, list[ClauseScope]] = (
        {clause.index: _addresses(text, clause.start, clause.end, form) for clause in clauses} if form is not None else {}
    )
    # Rodzeństwo = klauzule o tym samym rodzicu; „pozostałych terenach” obowiązuje, gdy żadne
    # z rodzeństwa nie wymienia strefy docelowej (a żadne nie jest nierozstrzygalne).
    sibling_mentions: dict[int | None, list[bool | None]] = {}
    for clause in clauses:
        for listed in rows.get(clause.index) or ([clause.scope] if clause.scope is not None else []):
            if listed.kind == "restrict":
                sibling_mentions.setdefault(clause.parent, []).append(_scope_mentions(listed, target_symbol))
    symbol = target_symbol
    listed_mentions: dict[int | None, list[bool | None]] = {}
    for clause in clauses:
        if clause.scope is not None and clause.scope.kind == "restrict":
            listed_mentions.setdefault(clause.parent, []).append(_scope_mentions(clause.scope, target_symbol))

    def keep_unverified(match: QuantityMatch, clause: Clause) -> None:
        """Wartość przy wątpliwym wierszu zostaje do weryfikacji, chyba że i bez wierszy należy do innych stref."""
        scope, scope_clause = _effective_scope(clauses, clause)
        if scope is not None:
            siblings = listed_mentions.get((scope_clause or clause).parent, [])
            verdict = _zone_verdict(scope, siblings, symbol)
            if verdict in ("other_zone", "residual_unresolved"):
                result.dropped.append(DroppedQuantity(match.start, match.end, verdict, match.raw_value))
                return
        kept.append(replace(match, flags=(*match.flags, ZONE_ROW_UNVERIFIED_FLAG)))

    spans_by_clause: dict[int, set[tuple[int, int]]] = {}
    for match, clause in matches:
        spans_by_clause.setdefault(clause.index, set()).add((match.start, match.end))
    pairs = {
        index: _paired_values(text, clauses[index], spans, target_symbol) for index, spans in spans_by_clause.items()
    }

    kept: list[QuantityMatch] = []
    for match, clause in matches:
        if (paired := pairs[clause.index].get((match.start, match.end))) is not None:
            paired_address, mentions = paired
            if paired_address is None:
                kept.append(replace(match, flags=(*match.flags, ZONE_ROW_UNVERIFIED_FLAG)))
                continue
            verdict = _zone_verdict(paired_address, [*sibling_mentions.get(clause.parent, []), *mentions], target_symbol)
            if verdict in ("other_zone", "residual_unresolved"):
                result.dropped.append(DroppedQuantity(match.start, match.end, verdict, match.raw_value))
            elif verdict == "unverified":
                kept.append(replace(match, flags=(*match.flags, ZONE_ROW_UNVERIFIED_FLAG)))
            else:
                kept.append(match)
            continue
        address: ClauseScope | None
        owner: Clause | None
        address, owner, clean = _row_address(text, clauses, clause, match, rows, atoms)
        if address is None and owner is None:
            scope, scope_clause = _effective_scope(clauses, clause)
            if scope is None:
                kept.append(match)
                continue
            address, owner, clean = scope, scope_clause or clause, True
        owner = owner or clause
        if address is None:  # są adresy wierszy, ale żaden nie stoi przy tej wartości
            named = any(_scope_mentions(s, target_symbol) for s in rows[clause.index] if s.kind == "restrict")
            if named:
                kept.append(match)
            else:
                keep_unverified(match, clause)
            continue
        verdict = _zone_verdict(address, sibling_mentions.get(owner.parent, []), target_symbol)
        if verdict not in ("other_zone", "residual_unresolved"):
            kept.append(match)  # True albo nierozstrzygalny przedział: nie odrzucamy
        elif clean:
            result.dropped.append(DroppedQuantity(match.start, match.end, verdict, match.raw_value))
        else:
            keep_unverified(match, clause)
    return kept


# --- kilka stref z własnymi wartościami w jednym zdaniu ------------------------------------
# ``dla terenu 22MN 9 m, dla terenu 35MN 12 m`` i ``9 m dla terenu 22MN, 12 m dla terenu 35MN``: każda strefa dostaje
# tylko swoją wartość. Układ musi być czysty (same pary w jednej kolejności); zapis mieszany zostaje do weryfikacji.

_PAIR_BREAK: Final[str] = r"(?:[,;]|\b(?:a|i|oraz|natomiast|zaś)\b)"
_PAIR_BEFORE_ADDRESS: Final[re.Pattern[str]] = re.compile(rf"{_PAIR_BREAK}\s*(?:(?:a|i|oraz|natomiast|zaś)\s+)?$")
_PAIR_BETWEEN: Final[re.Pattern[str]] = re.compile(_PAIR_BREAK)
_PAIR_ADJACENT: Final[re.Pattern[str]] = re.compile(r"\s*(?:[–—-]\s*)?")
_PAIR_NOT_ADDRESSEE: Final[re.Pattern[str]] = re.compile(r"(?:\bjak|analogiczn\w*|wzdłuż|\bod|wyjątkiem|\bpoza)\s*$", re.IGNORECASE)
_PAIR_OTHER: Final[re.Pattern[str]] = re.compile(r"pozostał|\breszt|\binn(?:e|y|a|ej|ych|ym)\b", re.IGNORECASE)


def _sentence_spans(text: str, clause: Clause) -> list[tuple[int, int]]:
    cuts = [clause.start]
    for match in _SENTENCE_END.finditer(text, clause.start, clause.end):
        word = re.search(r"([^\W\d_]+)$", text[clause.start : match.start()])
        if word is None or word.group(1).lower() not in _ABBREVIATIONS:
            cuts.append(match.end())
    return list(zip(cuts, [*cuts[1:], clause.end]))


def _paired_values(
    text: str, clause: Clause, spans: Collection[tuple[int, int]], target: str
) -> dict[tuple[int, int], tuple[ClauseScope | None, list[bool | None]]]:
    """Adres każdej wartości w zdaniu z kilkoma adresami: ``zakres wartości → (adres, porównania adresów zdania)``.

    Adres ``None`` = przypisanie niejasne (tylko gdy któryś adres zdania wymienia strefę). Wartości spoza słownika
    zostają przy dotychczasowym przypisaniu.
    """
    found: dict[tuple[int, int], tuple[ClauseScope | None, list[bool | None]]] = {}
    if len(spans) < 2:
        return found
    addresses = _zone_lists(text, clause.start, clause.end, target)
    for low, high in _sentence_spans(text, clause):
        own = [a for a in addresses if low <= a.start < high]
        values = sorted(
            (s, e) for s, e in spans if low <= s < high and not any(a.start <= s < a.end for a in own)
        )
        if (
            len(own) < 2
            or len(values) < 2
            or _RESPECTIVELY.search(text, low, high)
            or any(_PAIR_NOT_ADDRESSEE.search(text, low, a.start) for a in own)
        ):
            continue
        mentions = [_scope_mentions(a, target) for a in own if a.kind == "restrict"]
        leading = [v for v in values if v[0] < own[0].start]
        trailing = values[len(leading) :]
        adjacent = [
            any(v[1] <= a.start and _PAIR_ADJACENT.fullmatch(text, v[1], a.start) for v in values) for a in own
        ]
        owners: dict[tuple[int, int], ClauseScope] = {}
        if (
            len(values) == len(own)
            and all(v[1] <= a.start and _PAIR_ADJACENT.fullmatch(text, v[1], a.start) for v, a in zip(values, own))
            and all(_PAIR_BETWEEN.search(text, a.end, v[0]) for a, v in zip(own, values[1:]))
        ):
            owners = dict(zip(values, own))
        elif not any(_PAIR_ADJACENT.fullmatch(text, v[1], own[0].start) for v in leading):
            owners = {v: [a for a in own if a.end <= v[0]][-1] for v in trailing}
            separated = all(
                _PAIR_BEFORE_ADDRESS.search(text, previous[1], a.start)
                for a in own[1:]
                for previous in [max((v for v in trailing if v[1] <= a.start), default=None)]
                if previous is not None
            )
            if separated and len({a.start for a in owners.values()}) < 2:
                continue  # wartości ma tylko jeden adres: dotychczasowe przypisanie
            if not separated:
                owners = {}
        if not owners:
            if any(adjacent) and any(verdict is not False for verdict in mentions):
                found.update({v: (None, mentions) for v in values})
            continue
        for value, address in owners.items():
            if address.end <= value[0] and _PAIR_OTHER.search(text, address.end, value[0]):
                if any(verdict is not False for verdict in mentions):
                    found[value] = (None, mentions)
                    continue
            found[value] = (address, mentions)
    return found


def _row_address(
    text: str,
    clauses: list[Clause],
    clause: Clause,
    match: QuantityMatch,
    rows: dict[int, list[ClauseScope]],
    atoms: dict[int, list[Atom]],
) -> tuple[ClauseScope | None, Clause | None, bool]:
    """Adres wiersza rządzący wartością: ``(adres, klauzula adresu, czy jednoznaczny)``.

    ``(None, None, …)`` — nie ma adresów gołym symbolem (zostaje dotychczasowe przypisanie);
    ``(None, klauzula, …)`` — są, ale żaden nie obejmuje tej wartości.
    """
    own = rows.get(clause.index)
    if own:
        ends = [atom.end for atom in atoms[clause.index]]
        after_value = [
            any(end <= address.start and not text[end : address.start].strip() for end in ends) for address in own
        ]
        respectively = _RESPECTIVELY.search(text, clause.start, clause.end) is not None
        if after_value[0]:  # zapis „9 m dla MW.1, 12 m dla MW.2”: adres stoi za wartością
            address = next(
                (a for a in own if a.start >= match.end and not text[match.end : a.start].strip()), None
            )
            if address is None:
                return None, clause, False
            item_low, _high = _item_bounds(text, clause, match.start)
            clean = (
                clause.rank >= RANK_POINT
                and not respectively
                and not _ROW_RELATION.search(text, item_low, match.start)
                and _clean_address(text, clauses, clause, replace(address, start=item_low), address.end)
            )
            return address, clause, clean
        governing = [address for address in own if address.start <= match.start]
        if not governing:
            return None, clause, False
        address = governing[-1]
        mixed = any(
            follows and _ADDRESS_END.match(text, a.end, clause.end) is not None
            for a, follows in zip(own, after_value)
        )
        clean = not respectively and not mixed and _clean_address(text, clauses, clause, address, match.start)
        return address, clause, clean
    if clause.scope is not None:
        return None, None, False
    for ancestor in _header_clauses(text, clauses, clause):
        found = rows.get(ancestor.index)
        if not found:
            if ancestor.scope is not None and ancestor.scope.inherited_by_children:
                break
            continue
        address = found[-1]
        # Wiersz innej strefy bez znacznika listy między nagłówkiem a pozycją przejmuje dalsze pozycje.
        interrupted = any(
            rows.get(between.index) and not any(a.start > rows[between.index][-1].end for a in atoms[between.index])
            for between in clauses[ancestor.index + 1 : clause.index]
        )
        clean = (
            len(found) == 1
            and not interrupted
            and not any(a.start > address.start for a in atoms[ancestor.index])
            and _clean_address(text, clauses, ancestor, address, ancestor.end)
        )
        return address, ancestor, clean
    return None, None, False


# --- przypisanie zapisów opisowych do stref -----------------------------------------------
# Zapis opisowy (dach, zakaz, dopuszczenie…) nie ma liczby, więc listę stref wiąże się z nim po położeniu w pozycji
# tekstu. Listy czyta ten sam kod co przy wartościach liczbowych (``_detect_scope``, ``_zone_verdict``).

ZoneAttribution = Literal["keep", "review", "other_zone"]

# Granica pozycji wewnątrz klauzuli: średnik, koniec zdania albo litera listy zapisana w tym samym wierszu.
_ITEM_BREAK: Final[re.Pattern[str]] = re.compile(r";|(?<=[,:])\s+(?=[a-z]\)\s)")
_MEMBER_PUNCTUATION: Final[re.Pattern[str]] = re.compile(r"[,:]|\s[–—-]\s")
_STATEMENT_TRIGGER: Final[re.Pattern[str]] = re.compile(r"\b(?:zakaz\w*|nakaz\w*|dopuszcz\w+|możliwość)", re.IGNORECASE)
# Teren wymieniony jako sąsiad, dojazd albo wyjątek nie musi być adresatem zapisu.
_RELATION_WORDS: Final[re.Pattern[str]] = re.compile(
    r"dojazd|dojści|dostęp|zjazd|wjazd|obsług|włącz|sąsied|przyleg|od\s+strony|granic|przez\s+teren|\bpoza\b|\bna\s+teren(?:y)?\b",
    re.IGNORECASE,
)
_DIGIT_SYMBOL: Final[re.Pattern[str]] = re.compile(
    r"(?<![\w.])(?=[\w./]*\d)(?:\d+(?:\.\d+)*[A-ZĄĆĘŁŃÓŚŹŻ][\w./-]*|[A-ZĄĆĘŁŃÓŚŹŻ]{1,6}\.?\d+[\w./-]*)"
)
_ZONE_WORD: Final[re.Pattern[str]] = re.compile(r"teren|symbol|obszar", re.IGNORECASE)
_LEADING_SYMBOL: Final[re.Pattern[str]] = re.compile(r"\s*(?:[a-z]\)\s*)?(?P<symbol>\S+)\s*[–—:-]\s")


def _item_bounds(text: str, clause: Clause, position: int) -> tuple[int, int]:
    """Pozycja tekstu zawierająca ``position``: klauzula przycięta średnikami, zdaniami i literami list."""
    cuts = [match.end() for match in _ITEM_BREAK.finditer(text, clause.start, clause.end)]
    for match in _SENTENCE_END.finditer(text, clause.start, clause.end):
        word = re.search(r"([^\W\d_]+)$", text[clause.start : match.start()])
        if word is None or word.group(1).lower() not in _ABBREVIATIONS:
            cuts.append(match.end())
    low = max([clause.start, *(cut for cut in cuts if cut <= position)])
    high = min([clause.end, *(cut for cut in cuts if cut > position)])
    return low, high


def _word_lists(text: str, start: int, end: int) -> list[ClauseScope]:
    """Listy ze słowem „teren” w ``[start, end)``; człony dopisane spójnikiem należą do tej samej listy."""
    lists: list[ClauseScope] = []
    for lead in _ZONE_LIST_LEAD.finditer(text, start, end):
        if lists and lead.start() < lists[-1].end:
            continue
        scope = _detect_scope(text, lead.start(), end, window=end - lead.start())
        if scope is not None and scope.start == lead.start():
            lists.append(scope)
    return lists


def _zone_lists(text: str, start: int, end: int, target: str, bare_rows: bool = True) -> list[ClauseScope]:
    """Listy stref w ``[start, end)``, razem z adresami gołym symbolem (``w MW.1``)."""
    form = _symbol_form(target) if bare_rows else None
    addresses = _addresses(text, start, end, form) if form is not None else []
    return addresses or _word_lists(text, start, end)


def _header_clauses(text: str, clauses: list[Clause], clause: Clause) -> list[Clause]:
    chain = _ancestors(clauses, clause)
    preamble = clauses[0]
    if not chain and preamble.rank == -1 and clause.rank >= 0 and text[preamble.start : preamble.end].rstrip().endswith(":"):
        chain = [preamble]
    return chain


def _sibling_mentions(
    text: str, clauses: list[Clause], parent: int | None, target: str, bare_rows: bool = True
) -> list[bool | None]:
    """Porównania list stref z klauzul o wspólnym rodzicu — rozstrzygają „pozostałe tereny”."""
    return [
        _scope_mentions(scope, target)
        for clause in clauses
        if clause.parent == parent
        for scope in _zone_lists(text, clause.start, clause.end, target, bare_rows)
        if scope.kind == "restrict"
    ]


def _names_foreign_symbol(item: str, target: str) -> bool:
    """Czy pozycja wymienia symbol innej strefy, którego nie dało się związać z zapisem."""
    leading = _LEADING_SYMBOL.match(item)
    candidates = [match.group(0).rstrip(".-/") for match in _DIGIT_SYMBOL.finditer(item)]
    if _ZONE_WORD.search(item) is None:
        candidates = [leading["symbol"]] if leading is not None and leading["symbol"] in candidates else []
    target_key = _symbol_key(target)
    # Zapis skrócony (``L1/2`` dla strefy ``1KDL1/2``) to nadal ta strefa.
    return bool(candidates) and not any(
        _symbol_key(candidate) == target_key
        or (candidate[0].isalpha() and target_key.endswith(_symbol_key(candidate)))
        for candidate in candidates
    )


def _comparable_symbol(target: str, listed: str) -> bool:
    """Czy brak symbolu na liście coś znaczy: parser listy nie czyta symboli jednoliterowych ani złożonych."""
    if not _is_symbol_token(target) or re.search(r"[\s,()]", target):
        return False
    key = _symbol_key(target)
    return all(_symbol_key(token) != key for token in re.split(r"[\s,;:]+", listed))


def attribute_to_zone(
    text: str,
    spans: Sequence[tuple[int, int]],
    target_symbol: str,
    *,
    statements: bool,
) -> list[ZoneAttribution]:
    """Czy zapisy opisowe w ``spans`` (wszystkie tego samego rodzaju) dotyczą strefy ``target_symbol``.

    ``statements`` — zapis jest całym zdaniem (zakaz, dopuszczenie…), więc lista stref może stać w jego środku;
    w przeciwnym razie zapis jest samą wartością (rodzaj dachu). ``other_zone`` wynika tylko z jednoznacznego
    przypisania do innych stref; każda wątpliwość daje ``review`` (wartość zostaje do weryfikacji).
    """
    attributed = _attribute_spans(text, spans, target_symbol, statements=statements, bare_rows=True)
    if "review" not in attributed:
        return attributed
    # Wiersz z gołym symbolem może tylko zawęzić przypisanie: wątpliwość co do takiego wiersza nie przywraca wartości,
    # którą bez niego jednoznacznie przypisano innym strefom.
    without_rows = _attribute_spans(text, spans, target_symbol, statements=statements, bare_rows=False)
    return [
        "other_zone" if new == "review" and old == "other_zone" else new
        for new, old in zip(attributed, without_rows)
    ]


def _attribute_spans(
    text: str,
    spans: Sequence[tuple[int, int]],
    target_symbol: str,
    *,
    statements: bool,
    bare_rows: bool,
) -> list[ZoneAttribution]:
    clauses = split_clauses(text)
    form = _symbol_form(target_symbol) if bare_rows else None
    results: list[ZoneAttribution] = []
    for start, end in spans:
        clause = next((c for c in reversed(clauses) if c.marker_start <= start), clauses[0])
        low, high = _item_bounds(text, clause, max(start, clause.start))
        lists = _zone_lists(text, low, high, target_symbol, bare_rows)
        bare = bool(form is not None and _bare_addresses(text, low, high, form))
        scope_parent = clause.parent

        def gap_is_clean(left: int, right: int) -> bool:
            gap = text[left:right]
            if _MEMBER_PUNCTUATION.search(gap) or (statements and _STATEMENT_TRIGGER.search(gap)):
                return False
            return not any(left <= other_start < right for other_start, _ in spans)

        inside = [scope for scope in lists if statements and start <= scope.start < end]
        after = next((scope for scope in lists if scope.start >= (start if statements else end)), None)
        before = next((scope for scope in reversed(lists) if scope.end <= start), None)
        chosen: list[ClauseScope] = inside
        certain = True
        if not chosen and after is not None and gap_is_clean(end, after.start):
            chosen = [after]
        # Lista przed zapisem jest jego, o ile nie zamyka wcześniejszego zapisu (``płaski dla terenu 1MN, …``).
        if not chosen and before is not None and not any(
            other_end <= before.start and gap_is_clean(other_end, before.start)
            for other_start, other_end in spans
            if other_start >= low
        ):
            chosen = [before]
            certain = "," not in text[before.end : start]
        if not chosen and after is not None and before is None and not (statements and _STATEMENT_TRIGGER.search(text, end, after.start)):
            chosen, certain = [after], False

        if not chosen:
            header = _detect_symbol_prefix(text, clause, clauses)
            if header is None:
                for ancestor in _header_clauses(text, clauses, clause):
                    rows = _addresses(text, ancestor.start, ancestor.end, form) if form is not None else []
                    if rows:
                        header, scope_parent, bare = rows[-1], ancestor.parent, True
                        ends_header = not text[header.end : ancestor.end].strip(" \t\n:")
                        certain = len(rows) == 1 and (ends_header or text[ancestor.start : ancestor.end].rstrip().endswith(":"))
                        break
                    header = _detect_scope(text, ancestor.start, ancestor.end, window=ancestor.end - ancestor.start)
                    if header is not None:
                        scope_parent = ancestor.parent
                        # Nagłówek przypisuje swoje pozycje, gdy je zapowiada dwukropkiem.
                        certain = text[ancestor.start : ancestor.end].rstrip().endswith(":")
                        break
            chosen = [header] if header is not None else []

        if not chosen:
            results.append("review" if _names_foreign_symbol(text[low:high], target_symbol) else "keep")
            continue
        siblings = _sibling_mentions(text, clauses, scope_parent, target_symbol, bare_rows)
        verdicts = {_zone_verdict(scope, siblings, target_symbol) for scope in chosen}
        if "keep" in verdicts:
            results.append("keep")
        elif verdicts != {"other_zone"}:
            results.append("review")
        else:
            context = text[min(low, chosen[0].start) : max(end, chosen[0].start)]
            unsure = (
                not certain
                or not _comparable_symbol(target_symbol, text[chosen[0].start : chosen[0].end])
                or _SCOPE_EXCEPTION.search(context) is not None
                or _RELATION_WORDS.search(context) is not None
            )
            if bare and not unsure:
                owner = next(c for c in reversed(clauses) if c.marker_start <= chosen[0].start)
                unsure = not _clean_address(text, clauses, owner, chosen[0], chosen[0].end) or (
                    # ``22MN – dach płaski`` bez „dla/w/na” i bez dwukropka może być też objaśnieniem z legendy.
                    _BARE_LEAD.match(text, chosen[0].start) is None
                    and _ZONE_WORD_HEAD.match(text, chosen[0].start) is None
                    and text[chosen[0].end :].lstrip()[:1] != ":"
                )
            results.append("review" if unsure else "other_zone")
    return results


def find_quantities(
    text: str,
    *,
    target_symbol: str | None = None,
    families: Collection[str] | None = None,
) -> list[QuantityMatch]:
    """Skrót: lista wartości bez informacji o odrzuconych."""
    return extract_quantities(text, target_symbol=target_symbol, families=families).matches


__all__ = [
    "BASE_CONFIDENCE",
    "ENGINE_VERSION",
    "ROOF_EXCEPTION_FLAG",
    "ZONE_ROW_UNVERIFIED_FLAG",
    "is_bare_symbol",
    "range_contains",
    "symbol_key",
    "Atom",
    "Clause",
    "ClauseScope",
    "DroppedQuantity",
    "NounHit",
    "Qualifier",
    "QuantityExtraction",
    "QuantityMatch",
    "extract_quantities",
    "find_atoms",
    "find_nouns",
    "find_quantities",
    "mask_text",
    "split_clauses",
]
