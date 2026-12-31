"""Przepisy ogólne planu: ustalenia liczbowe zapisane dla CAŁEGO planu, bez przypisania do strefy.

Osobna ścieżka obok wartości stref — nic stąd nie trafia do parametrów strefy. Obejmuje trzy rodzaje: miejsca
parkingowe, powierzchnię sprzedaży i odległość od granicy lub linii. Wartości czyta ten sam silnik co wartości
stref (``quantity_engine``); tu zapada wyłącznie decyzja, czy zapis dotyczy całego planu. Kilka zapisów norm
parkingowych, których silnik nie czyta („2 miejsca dla każdego mieszkania”, „1 miejsce /50 m2”), rozpoznaje ten moduł,
żeby wartości stref się nie zmieniły.

Norma parkingowa ma też ``parking_for`` — czego dotyczy (samochody, rowery, pojazdy z kartą parkingową) — czytane
wyłącznie z pozycji i zdań nadrzędnych; gdy tekst tego nie mówi, ``not_stated``, nigdy domyślnie samochody.

Kilka norm w jednym zdaniu („… na 10 łóżek lub 10 miejsc na 1000 m2”) daje osobne pozycje z tym samym cytatem; warianty
połączone „lub”/„albo” mają wspólne ``alternative_group`` i się nie sumują. Udział („4 % liczby miejsc”, tylko dla miejsc
na kartę parkingową) i proporcja („1 na 5 stanowisk”) mają ``share_of``. Z tabel czytany jest wyłącznie układ, w którym
każdy wiersz tekstu to „numer, kategoria, liczba, jednostka odniesienia” pod nagłówkiem z jedną kolumną liczby miejsc.

Zapis jest przyjęty tylko wtedy, gdy pozycja i wszystkie zdania nadrzędne („§”, ust., pkt, lit.) nie nazywają strefy,
nie mówią o wybranych terenach, obszarach, strefach ani rysunku planu, a pozycja nie leży w sekcji wprowadzającej
strefę, w ustaleniach szczegółowych, definicjach, uzasadnieniu ani załączniku. Przy wątpliwości zapis jest pomijany
i zliczany z powodem (``SKIP_*``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Final, Literal

from app.modules.planning.domain.quantity_engine import Clause, QuantityMatch, extract_quantities, split_clauses
from app.modules.planning.domain.quantity_lexicon import FAMILY_PARKING, FAMILY_RETAIL, FAMILY_SETBACK, RANK_PARAGRAPH, RANK_SECTION
from app.modules.planning.domain.zone_blocks import DocumentStructureView
from app.modules.planning.domain.zone_scope import zone_introducing_spans
from app.shared.numbers import NUMBER_WORD_PATTERN, parse_number_word, parse_polish_number
from app.shared.zone_symbol import ZoneSymbolDictionary

ProvisionKind = Literal["parking", "retail_sales_area", "boundary_distance"]
ProvisionBound = Literal["min", "max", "range", "unspecified"]
ParkingFor = Literal["car", "bicycle", "parking_card", "not_stated"]

SKIP_ZONE_NAMED: Final[str] = "zone_named"
SKIP_AREA_LIMITED: Final[str] = "area_limited"
SKIP_ZONE_SECTION: Final[str] = "zone_section"
SKIP_NOT_GENERAL_PART: Final[str] = "definition_or_appendix"
SKIP_NO_PARAGRAPH: Final[str] = "no_paragraph"
SKIP_BASIS_UNREADABLE: Final[str] = "basis_unreadable"
SKIP_QUOTE_UNCLEAR: Final[str] = "quote_unclear"

_KINDS: Final[dict[str, ProvisionKind]] = {
    FAMILY_PARKING: "parking",
    FAMILY_RETAIL: "retail_sales_area",
    FAMILY_SETBACK: "boundary_distance",
}
_QUOTE_LIMIT: Final[int] = 700
_CONTEXT_LIMIT: Final[int] = 300

# Nagłówki i stopki stron: zastępowane nową linią i spacjami (ta sama długość), żeby pozycja listy po stopce zaczynała wiersz.
_PAGE_NOISE: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"Dziennik\s+Urzędow\w+\s+[^\n–—]{0,90}?[–—]\s*\d+\s*[–—]\s*Poz\.\s*\d+\.?", re.IGNORECASE),
    re.compile(r"\bId:\s*[0-9A-Za-z-]{16,}\.?(?:\s+Podpisany)?(?:\s+Strona\s+\d+(?:\s+z\s+\d+)?)?"),
    re.compile(r"^[ \t]*Strona\s+\d+(?:\s+z\s+\d+)?[ \t]*$", re.IGNORECASE | re.MULTILINE),
    re.compile(r"—{4,}|[–—_=]{8,}"),
)
_HEADING: Final[re.Pattern[str]] = re.compile(r"^[ \t]*(?:Rozdział|ROZDZIAŁ|Dział|DZIAŁ)\s+[\dIVXLC]+\b", re.MULTILINE)
_DETAILED_HEADING: Final[re.Pattern[str]] = re.compile(r"ustaleni\w*\s+szczegółow", re.IGNORECASE)
_APPENDIX: Final[re.Pattern[str]] = re.compile(
    r"^[ \t]*(?:UZASADNIENIE|Uzasadnienie)[ \t]*$|^[ \t]*Załącznik\w*\s+(?:nr|Nr)\s*\d+[a-z]?\s+do\s+uchwały", re.MULTILINE
)
_SECTION_MARK: Final[re.Pattern[str]] = re.compile(r"^[ \t]*§\s*\d+", re.MULTILINE)
_DEFINITIONS: Final[re.Pattern[str]] = re.compile(
    r"\bilekroć\b|należy\s+przez\s+to\s+rozumieć|otrzymuj\w*\s+brzmienie|wprowadza\s+się\s+(?:następujące\s+)?zmiany", re.IGNORECASE
)
# „§ 13. 1. Ustala się…”: tekst po numerze to pierwszy ustęp, a nie zdanie wprowadzające dla pozostałych ustępów.
_INLINE_FIRST_PARAGRAPH: Final[re.Pattern[str]] = re.compile(r"^\s*§\s*\d+[a-z]?\.?\s*1\.\s")

# Zwroty mówiące o całym planie, działce albo inwestycji (nie ograniczają do wybranych terenów).
_PLAN_WIDE_PHRASES: Final[tuple[re.Pattern[str], ...]] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"obszar\w*\s+(?:objęt\w+\s+(?:niniejszym\s+)?(?:planem|ustaleniami\s+planu|opracowaniem)|planu(?:\s+miejscowego)?)",
        r"teren\w*\s+objęt\w+\s+(?:niniejszym\s+)?planem",
        r"(?:(?:na|w\s+granicach)\s+)?(?:teren\w+\s+)?(?:własn\w+\s+)?(?:działk\w*|działek|nieruchomości|inwestycji)\b",
        r"(?:zagospodarowani|użytkowani|ukształtowani|wyposażeni)\w*(?:\s+(?:i|oraz)\s+\w+)?\s+teren(?:u|ów)\b"
        r"(?!\s+(?:oznaczon|wyznaczon|zabudow|komunikacj|zieleni|usług|sportu|dróg|rolnicz|lasów|produkc))",
        r"(?:powierzchni|poziom)\w*\s+teren\w*",
        r"(?:wszystkich\s+)?teren\w+\s+wyznaczon\w+\s+(?:w\s+planie|planem)",
    )
)
_AREA_WORDS: Final[re.Pattern[str]] = re.compile(
    r"\b(?:teren\w*|obszar\w*|stref\w*|jednost\w+\s+(?:planistyczn|terenow)\w*|kwartał\w*|rysunk\w*|oznaczon\w*)",
    re.IGNORECASE,
)
_SYMBOL_WORD: Final[re.Pattern[str]] = re.compile(r"\bsymbol\w*", re.IGNORECASE)

_SENTENCE_BREAK: Final[re.Pattern[str]] = re.compile(r"[.;]\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ§])")
_ABBREVIATION_END: Final[re.Pattern[str]] = re.compile(r"\b(?:min|max|maks|ok|pow|ust|pkt|lit|np|tzw|poz|art|nr|r|m)$", re.IGNORECASE)

_NUM: Final[str] = r"\d+(?:,\d+)?"
_PLACE: Final[str] = r"(?:miejsc\w*|stanowisk\w*)"
_MIN_MAX_PAIR: Final[re.Pattern[str]] = re.compile(
    rf"\bmin(?:\.|imum)?\s*(?P<low>{_NUM})\s*(?:i|oraz|,)\s*(?:max|maks)(?:\.|imum|ymalnie)?\s*(?P<high>{_NUM})\s+{_PLACE}", re.IGNORECASE
)
# „5-10 miejsc”, „od 5 do 10 miejsc”. Myślnik ze spacjami łączy zakres tylko na początku pozycji albo po dwukropku — w innym
# miejscu rozdziela opis od wartości („w pkt 2 – 20 miejsc”, „2 000 m 2 – 25 miejsc”).
_DASH_PAIR: Final[re.Pattern[str]] = re.compile(rf"(?<![\d,])(?P<low>{_NUM})[-–—](?P<high>{_NUM})\s+{_PLACE}", re.IGNORECASE)
_WORDED_PAIR: Final[re.Pattern[str]] = re.compile(
    rf"(?:^|:\s*)(?P<low>{_NUM})\s+[-–—]\s+(?P<high>{_NUM})\s+{_PLACE}|\bod\s+(?P<from>{_NUM})\s+do\s+(?P<to>{_NUM})\s+{_PLACE}",
    re.IGNORECASE,
)
_MAXIMUM: Final[re.Pattern[str]] = re.compile(r"\b(?:max\b|maks\w*|nie\s+więcej\s+niż|nie\s+większ\w+\s+niż|nie\s+przekracza\w*)", re.IGNORECASE)
_MINIMUM: Final[re.Pattern[str]] = re.compile(r"\b(?:min\b|minim\w*|co\s+najmniej|nie\s+mniej\w*|nie\s+mniejsz\w+)", re.IGNORECASE)
_PARKING_VALUE: Final[re.Pattern[str]] = re.compile(
    rf"(?<![\d,]){_NUM}\s+{_PLACE}(?:\s+(?:postojow\w+|parkingow\w+|do\s+parkowania))?(?:\s+dla\s+\w+(?:\s+\w+)?)??\s+(?P<basis>na\s.+)$",
    re.IGNORECASE | re.DOTALL,
)
# Zapisy bez „N miejsc na …” w postaci, którą czyta silnik: „dla każdego mieszkania”, „/50 m2”, „- na każde 200 m²”,
# „(w tym miejsce garażowe) na działkę”, „przypadające na jeden budynek”, sklejone „na100”. Podstawa musi być liczbą
# albo lokalem, mieszkaniem, budynkiem, domem czy działką — inaczej zapis jest pomijany.
_UNITS_OF_USE: Final[str] = r"(?:lokal\w*|mieszka[nń]\w*|budyn\w*|dom(?:u|ek|ku)?\b|segment\w*)"
_EACH: Final[str] = r"(?:(?:każd\w+|rozpoczęt\w+|jeden|jedn\w+)\s+)*"
_OTHER_FORM: Final[str] = (
    rf"(?<![\w,.])(?P<num>{_NUM}|(?:{NUMBER_WORD_PATTERN})\b)\s+{_PLACE}"
    r"(?:\s+(?:postojow\w+|parkingow\w+|do\s+parkowania|przypadając\w+))*"
    r"(?:\s*\([^()\n]{0,60}\))?"
    r"(?:\s+rowerow\w+)?"
    r"(?:\s+dla\s+(?:samochod\w+(?:\s+osobow\w+)?|rower\w+|osób\s+niepełnospraw\w+|"
    r"pojazd\w+\s+zaopatrzon\w+\s+w\s+kart\w+\s+parkingow\w+))?"
    r"(?:\s*[-–—])?\s*"
    rf"(?P<basis>(?:na\s*{_EACH}(?:\d|{_UNITS_OF_USE}|działk\w*)|/\s*{_EACH}(?:\d|{_UNITS_OF_USE})|"
    rf"dla\s+każd\w+\s+{_UNITS_OF_USE}))"
)
# Do wyszukiwania (kilka pozycji w jednym zdaniu) i do odczytu pozycji, gdzie podstawa sięga jej końca.
_PARKING_OTHER_START: Final[re.Pattern[str]] = re.compile(_OTHER_FORM, re.IGNORECASE)
_PARKING_OTHER: Final[re.Pattern[str]] = re.compile(_OTHER_FORM[:-1] + r".*)$", re.IGNORECASE | re.DOTALL)
# „miejsc postojowych dla …: w liczbie nie mniejszej niż 1 na każde 5 miejsc …” — rzeczownik stoi tylko przed liczbą.
_PARKING_COUNT_ONLY: Final[re.Pattern[str]] = re.compile(
    rf"{_PLACE}\s+(?:postojow|parkingow)\w+(?:\s+(?P<use>dla\s+[^.;:]{{1,80}}?))?\s*:\s*w\s+liczbie\s+"
    rf"(?:nie\s+mniej\w*\s+niż\s+)?(?P<num>\d+)\s+(?P<basis>na\s+każd\w+\s+\d+\s+{_PLACE}[^.;]*)",
    re.IGNORECASE,
)

# Czego dotyczy norma. Rodzaj pojazdu liczy się, gdy stoi przy miejscu postojowym („stanowisk dla rowerów”) albo otwiera
# pozycję („dla rowerów:”); samo słowo („salony samochodowe”) nie czyni normy samochodową.
_PARKED: Final[str] = (
    r"(?:miejsc\w*|stanowisk\w*|parking\w*|parkowani\w*|parkowania|postoj\w*|garaż\w*)"
    r"(?:\s+(?:postojow\w+|parkingow\w+|przeznaczon\w+|do|na|dla|parkowania|parkowanie|postoju|potrzeb))*\s+"
)
_LEADING_FOR: Final[str] = r"(?:^|:\s*)(?:(?:\d{1,2}[.)]|[a-z]\)|[-–—•᠆])\s*)*dla\s+"


def _anchored(vehicle: str) -> re.Pattern[str]:
    return re.compile(rf"(?:{_PARKED}|{_LEADING_FOR})(?:pojazd\w+\s+)?{vehicle}", re.IGNORECASE)


_PARKING_FOR: Final[tuple[tuple[ParkingFor, re.Pattern[str]], ...]] = (
    ("car", _anchored(r"samochod\w+")),
    ("bicycle", _anchored(r"rower\w+")),
    ("parking_card", re.compile(rf"kart\w+\s+parkingow\w+|{_PARKED}(?:pojazd\w+\s+)?(?:osób\s+)?niepełnospraw\w+", re.IGNORECASE)),
)
# Słowa, których pojawienie się bez rozpoznanego zwrotu odbiera pewność: wynik to ``not_stated``, a nie rodzaj z góry.
_VEHICLE_WORDS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("bicycle", re.compile(r"rower", re.IGNORECASE)),
    ("parking_card", re.compile(r"kart\w+\s+parkingow|niepełnospraw", re.IGNORECASE)),
    ("other", re.compile(r"autobus|autokar|motocykl|motorower|ciężarow", re.IGNORECASE)),
)
# „w tym … z kartą parkingową” to część miejsc, a nie przedmiot normy.
_SUBSET: Final[re.Pattern[str]] = re.compile(
    r"\b(?:w\s+tym|wliczając|włącznie\s+z|z\s+uwzględnieniem|niezależnie\s+od|oprócz|z\s+wyłączeniem)\b[^,;:()]*", re.IGNORECASE
)
# Granice członów, gdy jedna pozycja podaje kilka norm („… na lokal oraz 1 stanowisko dla rowerów na …”).
_PART_BREAK: Final[re.Pattern[str]] = re.compile(r"[;,]\s+|\s+(?:oraz|lub|a\s+także|i(?=\s+(?:co\s+najmniej\s+|min\w*\.?\s+)?\d))\s+", re.IGNORECASE)
_STATED_VALUE: Final[re.Pattern[str]] = re.compile(rf"(?<![\d,])(?<!na )(?<!każde )(?<!każdych ){_NUM}\s+{_PLACE}", re.IGNORECASE)

# Pojazd nazwany za podstawą („na 100 łóżek dla autobusów”); samo „5 miejsc do parkowania samochodów” to podstawa.
_BASIS_VEHICLE: Final[re.Pattern[str]] = re.compile(
    r"\bdla\s+(?:pojazd\w+\s+)?(?:rower\w+|samochod\w+|autobus\w+|autokar\w+|motocykl\w+|osób\s+niepełnospraw\w+)[^,;]*", re.IGNORECASE
)

# Kolejna norma tego samego zdania: spójnik albo przecinek, ewentualnie przeznaczenie, i liczba miejsc.
_NEXT_NORM: Final[re.Pattern[str]] = re.compile(
    r"(?:\s*[,;]\s*(?:(?P<after_comma>lub|albo|oraz|a\s+także|a|i)\s+)?|\s+(?P<conn>lub|albo|oraz|a\s+także|i)\s+)"
    r"(?:(?:dodatkowo|także|też)\s+)?"
    r"(?P<lead>(?:dla\s+[^\d,;:.()]{1,60}?\s*[-–—:]?\s*)?"
    r"(?:(?:co\s+najmniej|nie\s+mniej(?:sz\w+)?\s+niż|minimum|min\.?|maksimum|max\.?|maksymalnie)\s+)?)"
    rf"(?=(?:od\s+{_NUM}\s+do\s+)?(?:{_NUM}(?:\s*[-–—]\s*{_NUM})?|(?:{NUMBER_WORD_PATTERN})\b)\s+{_PLACE}|{_NUM}\s*%\s+(?:\w+\s+)?(?:liczby|miejsc|stanowisk))",
    re.IGNORECASE,
)
_ALTERNATIVE: Final[frozenset[str]] = frozenset({"lub", "albo"})
# Liczba (albo zakres) przed rzeczownikiem na początku kolejnej normy.
_SEGMENT_NUMBER: Final[re.Pattern[str]] = re.compile(
    rf"(?:od\s+{_NUM}\s+do\s+|{_NUM}\s*[-–—]\s*)?(?P<num>{_NUM}|(?:{NUMBER_WORD_PATTERN})\b)\s+{_PLACE}", re.IGNORECASE
)

# Udział w liczbie miejsc; „50% nasadzeń” czy „100% potrzeb” nie pasują, bo nie nazywają liczby miejsc.
_SHARE: Final[re.Pattern[str]] = re.compile(
    rf"(?<![\d,.])(?P<low>{_NUM})(?:\s*%?\s*[-–—]\s*(?P<high>{_NUM}))?\s*%\s+"
    r"(?P<of>(?:(?:ogólnej|łącznej|całkowitej)\s+liczby|liczby(?:\s+wszystkich)?|wszystkich)\s+(?:miejsc|stanowisk)\w*"
    r"(?:\s+(?:postojow\w+|parkingow\w+|do\s+parkowania|przeznaczon\w+\s+dla\s+danego\s+obiektu))*"
    r"(?:,\s*o\s+których\s+mowa\s+w\s+(?:lit|pkt|ust)\.\s*\w+)?)",
    re.IGNORECASE,
)
# Udział w miejscach w garażu, pod ładowarki albo w zieleni to nie norma miejsc dla pojazdów z kartą.
_SHARE_OTHER_SUBJECT: Final[re.Pattern[str]] = re.compile(r"garaż|podziemn|nawierzchni|zieleni|drzew|nasadze|ładowa|elektrycz", re.IGNORECASE)
_SHARE_CONDITIONS: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"\bna\s+parkingach\b[^.;]*?\bliczących\b[^.;]*?\d+\s+miejsc\w*(?:\s+do\s+parkowania)?", re.IGNORECASE),
    re.compile(r"\bje(?:żeli|śli)\b[^.;]*", re.IGNORECASE),
    re.compile(rf"\bnie\s+mniej\s+niż\s+\d+\s+{_PLACE}", re.IGNORECASE),
)
# Kategorie dróg z przepisów o ruchu drogowym, a nie strefy planu (wyjątek dla miejsc na kartę parkingową).
_TRAFFIC_AREAS: Final[re.Pattern[str]] = re.compile(
    r"dróg\s+publicznych,\s*stref\w*\s+zamieszk\w+\s+(?:i|oraz)\s+stref\w*\s+ruchu", re.IGNORECASE
)
# Proporcja miejsc do miejsc: „1 na 5 stanowisk”, ale nie „na 100 miejsc konsumpcyjnych”.
_PLACE_RATIO: Final[re.Pattern[str]] = re.compile(r"^miejsca/\d[\d ]*\s+(?:miejsc|stanowisk)\w*$")
_PLACE_RATIO_OTHER: Final[re.Pattern[str]] = re.compile(r"konsumpc|noclegow|zakwaterow|siedz|pracy|hotel", re.IGNORECASE)

# Tabela w tekście: tytuł, nagłówek z jedną kolumną liczby miejsc i kolumną jednostki odniesienia, potem wiersze.
# Wyszukiwanie zaczyna się od „tabela:”, a wiersz tytułu jest dobierany osobno (czas liniowy także dla bardzo długich linii).
_TABLE: Final[re.Pattern[str]] = re.compile(
    r"\btabel\w{0,4}[ \t]*:[ \t]*\n"
    r"(?P<header>\s{0,20}Lp\.[^§]{0,200}?Jednostka\s+odniesienia[ \t]*(?:\n[^\d\n§]{0,60}){0,3}?)\n(?=[ \t]*1\.[ \t])",
    re.IGNORECASE,
)
_TABLE_SUBJECT: Final[re.Pattern[str]] = re.compile(r"miejsc\w*\s+(?:postojow|parkingow)\w+|parkowani\w+", re.IGNORECASE)
_TABLE_ROW: Final[re.Pattern[str]] = re.compile(
    rf"[ \t]*(?P<no>\d{{1,2}})\.[ \t]+(?P<use>[^\d\n]{{2,80}}?)[ \t]+(?P<num>{_NUM})[ \t]+"
    r"(?P<basis>(?:1[ \u00a0]000|\d{1,4})[ \t]*(?:m[ \t]?[2²]|[a-ząćęłńóśźż]{3,})(?:[ \t]+[a-ząćęłńóśźż]+){0,4})[ \t]*(?:\n|$)",
    re.IGNORECASE,
)
# Po ostatnim wierszu musi zaczynać się nowa jednostka redakcyjna; inaczej wiersz mógł się zawinąć.
_TABLE_END: Final[re.Pattern[str]] = re.compile(r"\s*(?:$|§|Rozdział|\d{1,2}[.)]\s|[a-z]\)\s)")

_ITEM_MARKER: Final[re.Pattern[str]] = re.compile(r"^\s*(?:(?:§\s*\d+[a-z]?\.?|\d{1,2}[.)]|[a-ząćęłńóśźż]\)|[-–—−•·᠆]{1,3})\s*)+")
_USE_TRIM: Final[re.Pattern[str]] = re.compile(
    r"(?:\s*[-–—:]\s*)?(?:(?:(?<!\w)po(?!\w)|w\s+ilości|co\s+najmniej|nie\s+mniej(?:sz\w+)?\s+niż|minimum|min\.?|maksimum|max\.?|maksymalnie)\s*)*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class GeneralProvision:
    kind: ProvisionKind
    value: float
    upper_value: float | None
    bound: ProvisionBound
    unit: str
    applies_to: str | None
    basis: str | None
    context: tuple[str, ...]
    quote: str
    section_ref: str | None
    start: int
    end: int
    parking_for: ParkingFor | None = None
    share_of: str | None = None
    alternative_group: int | None = None


@dataclass(frozen=True)
class _OtherParkingMatch:
    """Norma parkingowa rozpoznana przez ten moduł; pola jak w ``QuantityMatch`` używane przez ``_judge``."""

    value: float
    unit: str | None
    start: int
    end: int
    applies_to: str | None = None
    family: str = FAMILY_PARKING
    scope_symbols: tuple[str, ...] = ()


@dataclass(frozen=True)
class SkippedProvision:
    reason: str
    kind: ProvisionKind
    value: float
    quote: str
    start: int


def _clean(text: str) -> str:
    """Tekst bez nagłówków i stopek stron; długość i pozycje bez zmian."""
    for pattern in _PAGE_NOISE:
        text = pattern.sub(lambda m: "\n" + " " * (len(m.group(0)) - 1), text)
    return text


def _squash(text: str) -> str:
    return " ".join(text.split())


def _until_heading(text: str) -> str:
    heading = _HEADING.search(text)
    return text[: heading.start()] if heading else text


def _clause_of(clauses: list[Clause], offset: int) -> Clause | None:
    return next((clause for clause in clauses if clause.marker_start <= offset < clause.end), None)


def _chain(clauses: list[Clause], clause: Clause) -> list[Clause]:
    """Klauzula i jej nadrzędne, od najbliższej do „§”."""
    chain = [clause]
    while chain[-1].parent is not None:
        chain.append(clauses[chain[-1].parent])
    return chain


def _sentence(text: str, start: int, end: int, offset: int) -> tuple[int, int]:
    """Zdanie klauzuli ``[start, end)`` zawierające ``offset``."""
    low = start
    for found in _SENTENCE_BREAK.finditer(text, start, end):
        if _ABBREVIATION_END.search(text[max(start, found.start() - 6) : found.start()]) and text[found.start()] == ".":
            continue
        if found.end() <= offset:
            low = found.end()
        else:
            return low, found.start() + 1
    return low, end


def _section_ref(text: str, chain: list[Clause]) -> str | None:
    prefixes = {0: "", 1: "ust. ", 2: "pkt ", 3: "lit. "}
    parts: list[str] = []
    for clause in reversed(chain):
        marker = text[clause.marker_start : clause.start].strip()
        if clause.rank == RANK_SECTION:
            parts.append("§ " + marker.strip("§ ."))
            inline = re.match(r"\s*(\d{1,2})\.\s", text[clause.start : clause.end])
            if inline and not any(c.rank == RANK_PARAGRAPH for c in chain):
                parts.append(f"ust. {inline.group(1)}")
        elif clause.rank in prefixes:
            parts.append(prefixes[clause.rank] + marker.rstrip(".)"))
        else:
            parts.append("tiret")
    return " ".join(parts) or None


class _Limits:
    """Czy tekst pozycji i zdań nadrzędnych ogranicza zapis do stref albo wybranych terenów."""

    def __init__(self, symbols: tuple[str, ...]) -> None:
        names = sorted((s for s in symbols if len(s) > 1), key=len, reverse=True)
        self._symbols = (
            re.compile(r"(?<![\w.])(?:" + "|".join(re.escape(s) for s in names) + r")(?![\w]|\.\d)") if names else None
        )

    def reason(self, text: str) -> str | None:
        if _SYMBOL_WORD.search(text) or (self._symbols is not None and self._symbols.search(text)):
            return SKIP_ZONE_NAMED
        for phrase in _PLAN_WIDE_PHRASES:
            text = phrase.sub(" ", text)
        return SKIP_AREA_LIMITED if _AREA_WORDS.search(text) else None


def _vehicle(text: str) -> tuple[ParkingFor | None, bool]:
    """(rodzaj, czy tekst rozstrzyga): jeden rodzaj albo ``not_stated`` przy kilku; ``(None, False)``, gdy nic nie mówi."""
    text = _SUBSET.sub(" ", text)
    named = {kind for kind, pattern in _PARKING_FOR if pattern.search(text)}
    # „pojazdów samochodowych zaopatrzonych w kartę parkingową” to pojazdy z kartą, a nie wszystkie samochody.
    if "parking_card" in named and re.search(r"samochod\w+(?:\s+osobow\w+)?\s+(?:zaopatrzon|z\s+kartą)", text, re.IGNORECASE):
        named.discard("car")
    mentioned = named | {kind for kind, pattern in _VEHICLE_WORDS if pattern.search(text)}
    if not mentioned:
        return None, False
    if len(mentioned) == 1 and mentioned == named:
        return next(iter(named)), True
    return "not_stated", True


def _own_part(body: str, offset: int) -> str:
    """Człon pozycji z wartością, gdy pozycja podaje kilka norm; inaczej cała pozycja."""
    if len(_STATED_VALUE.findall(body)) < 2:
        return body
    low = 0
    for found in _PART_BREAK.finditer(body):
        if found.end() <= offset:
            low = found.end()
        else:
            return body[low : found.start()]
    return body[low:]


def _parking_for(item: str, offset: int, before: str, leads: list[str]) -> ParkingFor:
    """Czego dotyczy norma: z pozycji, a gdy milczy — z najbliższego zdania nadrzędnego, które to mówi."""
    part = _own_part(item, offset)
    body = _ITEM_MARKER.sub("", part)
    basis = re.search(r"\bna\s*(?=\d|każd|jed|lokal|mieszk|budyn|dom|działk)|/|\bdla\s+każd", body)
    head = body[: basis.start()] if basis else body
    # Najpierw to, co stoi przed podstawą; w podstawie („na 5 miejsc dla samochodów”) liczy się tylko „dla rowerów” itp.
    for text in (head, "".join(_BASIS_VEHICLE.findall(body[len(head) :]))):
        kind, decided = _vehicle(text)
        if decided:
            return kind or "not_stated"
    if _vehicle(before)[1] and _vehicle(before)[0] != "car":
        return "not_stated"
    for lead in reversed(leads):
        kind, decided = _vehicle(lead)
        if decided:
            return kind or "not_stated"
    return "not_stated"


def _other_parking(text: str, engine: list[QuantityMatch]) -> list[_OtherParkingMatch]:
    """Normy parkingowe zapisane inaczej, niż czyta silnik; liczby już przez niego odczytane są pomijane."""
    results: list[_OtherParkingMatch] = []
    for pattern in (_PARKING_OTHER_START, _PARKING_COUNT_ONLY):
        for found in pattern.finditer(text):
            start, basis_start = found.start("num"), found.start("basis")
            # Ramka silnika sięga do znaku przestankowego, więc obejmuje też dalsze normy zdania — te zostają nieczytane.
            if any(m.family == FAMILY_PARKING and m.start < basis_start and start < m.end for m in engine):
                continue
            raw = found["num"]
            number = parse_polish_number(raw) if raw[:1].isdigit() else parse_number_word(raw)
            tail = _squash(text[basis_start : basis_start + 120])
            per = re.split(r"[,.;:]\s|[;:(]|[.,]$", re.sub(r"^(?:na|/|dla)\s*", "", tail))[0].strip()
            per = re.sub(r"\bbudynku\b", "budynek", _PART_BREAK.split(per)[0])
            # Jednostkę liczy silnik z tej samej podstawy zapisanej zwykłą ramką „N miejsc na …”.
            unit = next((m.unit for m in extract_quantities(f"{raw} miejsc na {per}", families=(FAMILY_PARKING,)).matches), None)
            if number is None or unit is None:
                continue
            use = found.groupdict().get("use")
            results.append(_OtherParkingMatch(float(number), unit, start, basis_start + 1, applies_to=_squash(use) if use else None))
    return results


def _parking_facts(item: str, leads: str, value: float, unit: str | None, *, other: bool = False) -> tuple | None:
    """(wartość, górna granica, granica, jednostka, przeznaczenie, podstawa) albo ``None``, gdy nie da się ich odczytać."""
    body = _ITEM_MARKER.sub("", item).strip().rstrip(";,.")
    found = _PARKING_VALUE.search(body)
    if found is None or other:
        found = _PARKING_OTHER.search(body)
    if found is None:
        return None
    basis = _squash(found["basis"]).rstrip(" ;,.")
    head = body[: found.start()]
    upper: float | None = None
    pair = _MIN_MAX_PAIR.search(body) or _DASH_PAIR.search(body) or _WORDED_PAIR.search(body)
    if pair is not None:
        low, high = (float(number.replace(",", ".")) for number in pair.groups() if number is not None)
        if value not in (low, high) or low >= high:
            return None
        value, upper, bound = low, high, "range"
        head = body[: pair.start()]
    elif _MAXIMUM.search(body):
        bound = "max"
    elif _MINIMUM.search(body) or _MINIMUM.search(leads):
        bound = "min"
    else:
        bound = "unspecified"
    use = _squash(_USE_TRIM.sub("", head.strip())).strip(" -–—:") or None
    denominator = (unit or "").removeprefix("miejsca/")
    # „1 000 m 2” silnik zapisuje jako „000 m2”: liczbę z odstępem tysięcy odtwarzamy z tekstu.
    if denominator.startswith("0"):
        spaced = re.search(rf"(\d{{1,3}})[ \u00a0]{re.escape(denominator.split()[0])}", basis)
        if spaced is None:
            return None
        denominator = spaced.group(1) + denominator
    if not denominator:
        return None
    return value, upper, bound, f"miejsca/{denominator}", use, basis


def _count_only_facts(item: str, match: _OtherParkingMatch) -> tuple | None:
    """Fakty zapisu „w liczbie … N na każde M miejsc …” — liczba bez rzeczownika."""
    found = _PARKING_COUNT_ONLY.search(item)
    if found is None:
        return None
    bound: ProvisionBound = "min" if _MINIMUM.search(item) else "unspecified"
    basis = _squash(found["basis"]).rstrip(" ;,.")
    return match.value, None, bound, match.unit, match.applies_to, basis


def _next_norms(item: str) -> list[tuple[int, int, str]]:
    """Kolejne normy zdania: (koniec poprzedniej, początek kolejnej, spójnik); przed nimi musi stać norma z podstawą."""
    found: list[tuple[int, int, str]] = []
    for match in _NEXT_NORM.finditer(item):
        # „min. 2 miejsca i max. 4 miejsca na lokal” to jedna norma: bez podstawy po lewej nie ma czego rozdzielać.
        if _PARKING_OTHER.search(item[: match.start()]) or _PARKING_VALUE.search(item[: match.start()]):
            found.append((match.start(), match.start("lead"), (match["conn"] or match["after_comma"] or "").lower()))
    return found


def _segment_facts(segment: str, leads: str) -> tuple | None:
    """Fakty kolejnej normy zdania, czytane wyłącznie z jej członu; ``None`` bez własnej policzalnej podstawy."""
    number = _SEGMENT_NUMBER.search(segment)
    form = _PARKING_OTHER.search(segment)
    if number is None or form is None or form.start() > number.start("num"):
        return None
    raw = number["num"]
    value = parse_polish_number(raw) if raw[:1].isdigit() else parse_number_word(raw)
    tail = _squash(form["basis"])
    per = re.split(r"[,.;:]\s|[;:(]|[.,]$", re.sub(r"^(?:na|/|dla)\s*", "", tail))[0].strip()
    per = re.sub(r"\bbudynku\b", "budynek", per)
    unit = next((m.unit for m in extract_quantities(f"{raw} miejsc na {per}", families=(FAMILY_PARKING,)).matches), None)
    if value is None or unit is None:
        return None
    return _parking_facts(segment, leads, float(value), unit, other=True)


def _ratio_of(parking_for: ParkingFor | None, unit: str, basis: str | None) -> str | None:
    """Czego częścią są miejsca na kartę podane proporcją („1 na 5 stanowisk”); inne normy nie są proporcją."""
    if parking_for != "parking_card" or basis is None or not _PLACE_RATIO.match(unit) or _PLACE_RATIO_OTHER.search(basis):
        return None
    return re.sub(r"^(?:na|/|dla)\s*(?:(?:każd\w+|rozpoczęt\w+)\s+)*\d[\d ]*\s*", "", basis) or None


def _share_facts(item: str, leads: list[str], match: _OtherParkingMatch) -> tuple | None:
    """(wartość, górna granica, granica, udział w czym, warunki) udziału miejsc na kartę albo ``None``."""
    found = next((m for m in _SHARE.finditer(item) if parse_polish_number(m["low"]) == match.value), None)
    if found is None or _SHARE_OTHER_SUBJECT.search(item):
        return None
    # Rodzaj pojazdu z członu zdania z udziałem (inna norma obok może dotyczyć rowerów), dalej ze zdania i nadrzędnych.
    edges = [0, *(begin for _end, begin, _connector in _next_norms(item)), len(item)]
    part = next((item[low:high] for low, high in zip(edges, edges[1:]) if low <= found.start() < high), item)
    vehicles = {kind for kind, pattern in _VEHICLE_WORDS if pattern.search(part)}
    if not vehicles:
        vehicles = {kind for kind, pattern in _VEHICLE_WORDS if pattern.search(item)}
    if not vehicles:
        vehicles = {kind for kind, pattern in _VEHICLE_WORDS if leads and pattern.search(leads[-1])}
    if vehicles != {"parking_card"}:
        return None
    upper = float(parse_polish_number(found["high"])) if found["high"] else None
    # Granicę nazywa słowo tuż przed udziałem: wcześniejsze „nie więcej niż 5 miejsc” dotyczy wielkości parkingu.
    head = item[max(0, found.start() - 30) : found.start()]
    head = re.split(r"\bmiejsc\w*", head)[-1]
    if upper is not None:
        if upper <= match.value:
            return None
        bound = "range"
    elif _MAXIMUM.search(head):
        bound = "max"
    elif _MINIMUM.search(head) or (leads and _MINIMUM.search(leads[-1])):
        bound = "min"
    else:
        bound = "unspecified"
    conditions = [_squash(m.group(0)).rstrip(" ,") for pattern in _SHARE_CONDITIONS for m in pattern.finditer(item)]
    return match.value, upper, bound, _squash(found["of"]), "; ".join(conditions) or None


def _shares(text: str) -> list[_OtherParkingMatch]:
    return [
        _OtherParkingMatch(float(parse_polish_number(m["low"])), "%", m.start("low"), m.end())
        for m in _SHARE.finditer(text)
    ]


def _table_rows(text: str) -> list[tuple[int, str, str, list[re.Match[str]]]]:
    """Tabele, w których każdy wiersz da się jednoznacznie odczytać; inaczej cała tabela odpada."""
    tables = []
    for table in _TABLE.finditer(text):
        title_start = text.rfind("\n", 0, table.start()) + 1
        title = text[title_start : table.start("header")].rstrip()
        if len(title) > _CONTEXT_LIMIT or not _TABLE_SUBJECT.search(title):
            continue
        header = _squash(table["header"])
        if len(re.findall(r"liczba", header, re.IGNORECASE)) != 1 or not re.search(r"liczba\s+(?:miejsc|stanowisk)", header, re.IGNORECASE):
            continue
        rows: list[re.Match[str]] = []
        position = table.end()
        while (row := _TABLE_ROW.match(text, position)) and int(row["no"]) == len(rows) + 1:
            rows.append(row)
            position = row.end()
        # Następny numer po ostatnim wierszu to prawdopodobnie nieodczytany wiersz: wtedy odpada cała tabela.
        unread = re.compile(rf"\s*{len(rows) + 1}\.").match(text, position)
        if rows and _TABLE_END.match(text, position) and not unread:
            tables.append((title_start, title, header, rows))
    return tables


def _table_provisions(
    raw: str, text: str, clauses: list[Clause], limits: _Limits, zone_spans: tuple[tuple[int, int], ...],
    headings: list[int], appendices: list[int],
) -> list[GeneralProvision]:
    results: list[GeneralProvision] = []
    for title_start, line, header, rows in _table_rows(text):
        title = line.strip()
        # Te same warunki co dla zdania: sprawdzane są tytuł tabeli i zdania nadrzędne.
        marker = _ITEM_MARKER.match(line)
        first = title_start + (marker.end() if marker else len(line) - len(line.lstrip()))
        probe = _OtherParkingMatch(0.0, None, first, title_start + len(line))
        scope = _scope(text, clauses, limits, zone_spans, headings, appendices, probe)
        if isinstance(scope, SkippedProvision):
            continue
        leads = [*scope.leads, _squash(_ITEM_MARKER.sub("", title))]
        context = tuple(_shorten(lead) for lead in [*leads, header] if lead)
        for row in rows:
            basis = _squash(row["basis"])
            value = float(parse_polish_number(row["num"]))
            unit = next((m.unit for m in extract_quantities(f"{row['num']} miejsc na {basis}", families=(FAMILY_PARKING,)).matches), None)
            if unit is None:
                continue
            if unit.removeprefix("miejsca/").startswith("0"):
                unit = "miejsca/1" + unit.removeprefix("miejsca/")
            kind, decided = _vehicle(f"{title} {header}")
            start = row.start("no")
            end = row.start() + len(row.group(0).rstrip())
            results.append(GeneralProvision(
                kind="parking", value=value, upper_value=None, bound="min" if _MINIMUM.search(header) else "unspecified",
                unit=unit, applies_to=_squash(row["use"]), basis=basis, context=context, quote=_squash(text[start:end]),
                section_ref=_section_ref(raw, scope.chain), start=start, end=end,
                parking_for=(kind if decided else "not_stated") or "not_stated",
            ))
    return results


def extract_general_provisions(view: DocumentStructureView) -> tuple[list[GeneralProvision], list[SkippedProvision]]:
    """Zapisy całego planu oraz pominięte jako niepewne; wynik nie zależy od żądanych symboli stref."""
    text = _clean(view.text)
    engine = list(extract_quantities(text, families=tuple(_KINDS)).matches)
    matches: list[QuantityMatch | _OtherParkingMatch] = [*engine, *_other_parking(text, engine), *_shares(text)]
    matches.sort(key=lambda m: (m.start, m.end))
    clauses = split_clauses(text)
    limits = _Limits(tuple(ZoneSymbolDictionary.from_text(view.text).symbols))
    zone_spans = zone_introducing_spans(view)
    headings = [m.start() for m in _HEADING.finditer(text)]
    appendices = [m.start() for m in _APPENDIX.finditer(text)]

    accepted: list[GeneralProvision] = []
    skipped: list[SkippedProvision] = []
    seen: set[tuple[object, ...]] = set()
    groups = 0

    def add(results: list[GeneralProvision]) -> None:
        nonlocal groups
        numbers: dict[int, int] = {}
        for result in results:
            key: tuple[object, ...] = (result.kind, result.value, result.upper_value, result.bound, result.unit, result.quote.casefold().rstrip(" ;,."))
            key += (result.parking_for, result.basis, *(part.casefold() for part in result.context[-1:]))
            if key in seen:
                continue
            seen.add(key)
            if result.alternative_group is not None:
                if result.alternative_group not in numbers:
                    groups += 1
                    numbers[result.alternative_group] = groups
                result = replace(result, alternative_group=numbers[result.alternative_group])
            accepted.append(result)

    for match in matches:
        result = _judge(view.text, text, clauses, limits, zone_spans, headings, appendices, match)
        if isinstance(result, SkippedProvision):
            skipped.append(result)
        else:
            add(result)
    add(_table_provisions(view.text, text, clauses, limits, zone_spans, headings, appendices))
    accepted.sort(key=lambda p: p.start)
    return accepted, skipped


@dataclass(frozen=True)
class _Scope:
    """Zdanie z wartością i jego zdania nadrzędne, gdy zapis dotyczy całego planu."""

    low: int
    high: int
    item: str
    quote: str
    before: str
    leads: list[str]
    chain: list[Clause]


def _shorten(lead: str) -> str:
    return lead if len(lead) <= _CONTEXT_LIMIT else "…" + lead[-_CONTEXT_LIMIT:]


def _scope(
    text: str,
    clauses: list[Clause],
    limits: _Limits,
    zone_spans: tuple[tuple[int, int], ...],
    headings: list[int],
    appendices: list[int],
    match: QuantityMatch | _OtherParkingMatch,
) -> _Scope | SkippedProvision:
    kind = _KINDS[match.family]
    clause = _clause_of(clauses, match.start)
    if clause is None:  # wartość przed pierwszą jednostką redakcyjną: pozycja odpada, reszta odczytu działa dalej
        return SkippedProvision(SKIP_NO_PARAGRAPH, kind, match.value, "", match.start)
    low, high = _sentence(text, clause.marker_start, clause.end, match.start)
    item = _until_heading(text[low:high]).strip()
    quote = _squash(item)

    def skip(reason: str) -> SkippedProvision:
        return SkippedProvision(reason, kind, match.value, quote[:_CONTEXT_LIMIT], match.start)

    if not quote or len(quote) > _QUOTE_LIMIT or match.end > low + len(_until_heading(text[low:high])):
        return skip(SKIP_QUOTE_UNCLEAR)
    chain = _chain(clauses, clause)
    if chain[-1].rank != RANK_SECTION:
        return skip(SKIP_NO_PARAGRAPH)
    leads: list[str] = []
    later_paragraph = any(c.rank == RANK_PARAGRAPH for c in chain)
    for parent in reversed(chain[1:]):
        lead = _until_heading(text[parent.marker_start : parent.end])
        if parent.rank == RANK_SECTION and later_paragraph and _INLINE_FIRST_PARAGRAPH.match(lead):
            continue
        leads.append(_squash(lead))
    # Zdania klauzuli przed zdaniem z wartością też należą do kontekstu („Dla zabudowy X. Ustala się …”).
    before = _squash(text[clause.marker_start : low])
    scope_text = " ".join([*leads, before, quote])
    if _DEFINITIONS.search(scope_text):
        return skip(SKIP_NOT_GENERAL_PART)
    if any(position < match.start and not _SECTION_MARK.search(text, position, match.start) for position in appendices):
        return skip(SKIP_NOT_GENERAL_PART)
    if match.scope_symbols:
        return skip(SKIP_ZONE_NAMED)
    if match.unit == "%":
        scope_text = _TRAFFIC_AREAS.sub("dróg publicznych", scope_text)
    if reason := limits.reason(scope_text):
        return skip(reason)
    if any(a <= match.start < b for a, b in zone_spans):
        return skip(SKIP_ZONE_SECTION)
    heading = next((position for position in reversed(headings) if position < match.start), None)
    if heading is not None and _DETAILED_HEADING.search(text[heading : heading + 200]):
        return skip(SKIP_ZONE_SECTION)
    return _Scope(low, high, item, quote, before, leads, chain)


def _judge(
    raw: str,
    text: str,
    clauses: list[Clause],
    limits: _Limits,
    zone_spans: tuple[tuple[int, int], ...],
    headings: list[int],
    appendices: list[int],
    match: QuantityMatch | _OtherParkingMatch,
) -> list[GeneralProvision] | SkippedProvision:
    """Pozycje z jednego dopasowania; przy normie parkingowej także dalsze normy tego samego zdania."""
    scope = _scope(text, clauses, limits, zone_spans, headings, appendices, match)
    if isinstance(scope, SkippedProvision):
        return scope
    kind = _KINDS[match.family]
    low, high, item, quote, before, leads, chain = (
        scope.low, scope.high, scope.item, scope.quote, scope.before, scope.leads, scope.chain
    )

    def skip(reason: str) -> SkippedProvision:
        return SkippedProvision(reason, kind, match.value, quote[:_CONTEXT_LIMIT], match.start)

    start = low + len(text[low:high]) - len(text[low:high].lstrip())

    def provision(value: float, upper: float | None, bound: ProvisionBound, unit: str, applies_to: str | None,
                  basis: str | None, parking_for: ParkingFor | None = None, share_of: str | None = None,
                  alternative_group: int | None = None) -> GeneralProvision:
        return GeneralProvision(
            kind=kind, value=value, upper_value=upper, bound=bound, unit=unit, applies_to=applies_to, basis=basis,
            context=tuple(_shorten(lead) for lead in leads if lead), quote=quote, section_ref=_section_ref(raw, chain),
            start=start, end=start + len(item), parking_for=parking_for, share_of=share_of,
            alternative_group=alternative_group,
        )

    if kind == "retail_sales_area":
        if "sprzeda" not in quote.casefold():
            return skip(SKIP_BASIS_UNREADABLE)
        return [provision(match.value, None, "max", "m2", None, None)]
    if kind == "boundary_distance":
        if not re.search(r"odległoś|linia\s+zabudowy|linii\s+zabudowy", " ".join([*leads, quote]), re.IGNORECASE):
            return skip(SKIP_BASIS_UNREADABLE)
        return [provision(match.value, None, "unspecified", "m", None, None)]

    if match.unit == "%":
        share = _share_facts(item, leads, match)  # type: ignore[arg-type]
        if share is None:
            return skip(SKIP_BASIS_UNREADABLE)
        value, upper, bound, share_of, condition = share
        return [provision(value, upper, bound, "%", None, condition, "parking_card", share_of)]

    offset = max(0, match.start - low - (len(text[low:high]) - len(text[low:high].lstrip())))
    other = isinstance(match, _OtherParkingMatch)
    # Kolejną normą jest tylko człon z własną podstawą; „nie mniej niż 2 stanowiska” zostaje przy poprzedniej.
    breaks = _next_norms(item)
    segments = [
        item[begin : breaks[index + 1][0] if index + 1 < len(breaks) else len(item)].strip().rstrip(";,.")
        for index, (_end, begin, _connector) in enumerate(breaks)
    ]
    facts_of = [_segment_facts(segment, " ".join(leads)) for segment in segments]
    # Udział kończy poprzednią normę, ale jako pozycję czyta go osobne dopasowanie.
    norms = [norm for norm, segment, facts in zip(breaks, segments, facts_of) if facts is not None or _SHARE.match(segment)]
    later = [norm for norm in norms if norm[1] <= offset]
    # Dalszą normę czyta pętla niżej przy pierwszej; samo dopasowanie do niej nic nie dodaje.
    if later:
        return []
    # Nowe zapisy czytane są tylko jako pierwsza norma zdania: dla dalszych nie da się wskazać ich podstawy.
    if other and _STATED_VALUE.search(item[:offset]):
        return skip(SKIP_BASIS_UNREADABLE)
    first = item[: norms[0][0]] if norms else item
    if isinstance(match, _OtherParkingMatch) and _PARKING_OTHER.search(_ITEM_MARKER.sub("", first)) is None:
        facts = _count_only_facts(first, match)
    else:
        facts = _parking_facts(first, " ".join(leads), match.value, match.unit, other=other)
    if facts is None:
        return skip(SKIP_BASIS_UNREADABLE)
    value, upper, bound, unit, applies_to, basis = facts
    parking_for = _parking_for(item, offset, before, leads)
    results = [provision(value, upper, bound, unit, applies_to, basis, parking_for, _ratio_of(parking_for, unit, basis))]

    first_vehicle_named = _vehicle(first)[1]
    previous: int | None = 0  # indeks poprzedniego członu w ``results``; ``None``, gdy nie dał pozycji
    for (_end, _begin, connector), segment, more in zip(breaks, segments, facts_of):
        group = None
        if connector in _ALTERNATIVE and previous is not None:
            # Wariant, którego nie da się odczytać, też nie pozwala pokazać poprzedniego jako wymogu łącznego.
            group = results[previous].alternative_group or previous + 1
            results[previous] = replace(results[previous], alternative_group=group)
        if more is None:
            previous = None
            continue
        value, upper, bound, unit, use, basis = more
        kind_for, decided = _vehicle(segment[: segment.find(basis)] if basis in segment else segment)
        if decided:
            vehicle: ParkingFor = kind_for or "not_stated"
        else:
            vehicle = "not_stated" if first_vehicle_named else _parking_for(segment, 0, before, leads)
        if use is None and not (decided and results[0].applies_to and _vehicle(results[0].applies_to)[1]):
            use = results[0].applies_to
        results.append(provision(value, upper, bound, unit, use, basis, vehicle, _ratio_of(vehicle, unit, basis), group))
        previous = len(results) - 1
    return results
