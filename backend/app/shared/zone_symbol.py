"""Symbol strefy planistycznej: forma kanoniczna, walidacja i dopasowanie w tekście (PV3-04).

Symbole występują w planach i odpowiedziach KIMPZP w postaci, której nie da się
sprowadzić do jednego wzorca: ``146 MN``, ``1 PK``, ``1.4U,MN``, ``7 UC,U,M``,
``22 KD G1/2(Z1/4)``, ``KL 1/2``. Moduł jest jedynym źródłem reguł dla backendu,
API (``manual_zone_context``) i UI (``shared/zone-symbol-rules.json``; test
zgodności pilnuje, by nie mogły się rozjechać).

Forma kanoniczna: NFKC, przycięcie, zwinięcie białych znaków do jednej spacji.
Dozwolone: litery (łacińskie i polskie), cyfry, ``. _ / - , + ( )`` oraz pojedyncze
spacje wewnętrzne; do 40 znaków; znaki kontrolne są odrzucane. Oryginał wpisany
przez użytkownika jest zachowywany w dowodzie (``ManualZoneSelection``), a nie
tutaj. Pomyłki OCR dotyczą parsera, nie walidatora: słownik symboli aktu i dopasowanie
odporne na OCR (MP-04) są na końcu modułu (``ZoneSymbolDictionary``).

Moduł jest wolny od frameworków (może być importowany z warstwy domain).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Final, Literal

ZONE_SYMBOL_RULES_VERSION: Final[str] = "zone-symbol/2"
ZONE_SYMBOL_MIN_LENGTH: Final[int] = 1
ZONE_SYMBOL_MAX_LENGTH: Final[int] = 40
# Ile znaków surowego wejścia przyjmuje API, zanim reguła kanoniczna zwinie
# odstępy; chroni przed ogromnym ładunkiem, nie jest regułą symbolu.
ZONE_SYMBOL_MAX_RAW_LENGTH: Final[int] = 200

_LETTERS_AND_DIGITS: Final[str] = "0-9A-Za-zĄąĆćĘęŁłŃńÓóŚśŹźŻż"
_SYMBOL_CHARACTERS: Final[str] = rf"{_LETTERS_AND_DIGITS}._/\-,+()"
# Wzorzec formy kanonicznej: grupy znaków rozdzielone pojedynczymi spacjami, bez
# spacji na brzegach. Ten sam tekst trafia do UI przez API i do pliku wspólnego.
ZONE_SYMBOL_ALLOWED_PATTERN: Final[str] = (
    rf"^[{_SYMBOL_CHARACTERS}]+(?: [{_SYMBOL_CHARACTERS}]+)*$"
)
_ALLOWED_RE: Final[re.Pattern[str]] = re.compile(ZONE_SYMBOL_ALLOWED_PATTERN)
# Odstępy brzegowe i zwijane to jawny, przenośny zestaw (po NFKC zwykłe i twarde spacje
# są już spacją). Nie używamy ``str.strip()`` ani ``\s``: różnią się między Pythonem a
# JavaScriptem na znakach U+001C-U+001F i U+0085, a UI musi dać ten sam wynik co API.
_EDGE_WHITESPACE: Final[str] = " \t\n\v\f\r\u1680\u2028\u2029"
_WHITESPACE_RE: Final[re.Pattern[str]] = re.compile(r"[ \t\n\v\f\r\u1680\u2028\u2029]+")


class InvalidZoneSymbolError(ValueError):
    """Symbol strefy nie przechodzi walidacji formatu.

    Analogicznie do ``InvalidParcelIdentifierError`` w ``uldk.py`` — błąd dotyczy
    tylko formatu wejścia, nie treści planistycznej symbolu. ``code`` (``empty``,
    ``too_long``, ``control_characters``, ``disallowed_characters``) jest wspólny z UI.
    """

    def __init__(self, message: str, code: str = "invalid") -> None:
        super().__init__(message)
        self.code = code


def canonicalize_zone_symbol(raw: str) -> str:
    """NFKC, przycięcie i zwinięcie białych znaków do jednej spacji (bez walidacji)."""
    return _WHITESPACE_RE.sub(" ", unicodedata.normalize("NFKC", raw).strip(_EDGE_WHITESPACE))


def validate_zone_symbol(raw: str) -> str:
    """Zwraca formę kanoniczną symbolu albo zgłasza ``InvalidZoneSymbolError``.

    Znaki kontrolne (także tabulator i nowa linia wewnątrz symbolu) są odrzucane
    PRZED zwinięciem białych znaków; zwykłe i twarde spacje oraz inne odstępy
    Unicode zwija się do jednej spacji.
    """
    normalized = unicodedata.normalize("NFKC", raw).strip(_EDGE_WHITESPACE)
    if not normalized:
        raise InvalidZoneSymbolError("Symbol strefy nie może być pusty.", "empty")
    if any(unicodedata.category(char) == "Cc" for char in normalized):
        raise InvalidZoneSymbolError(
            "Symbol strefy nie może zawierać znaków kontrolnych.", "control_characters"
        )
    canonical = _WHITESPACE_RE.sub(" ", normalized)
    if len(canonical) > ZONE_SYMBOL_MAX_LENGTH:
        raise InvalidZoneSymbolError(
            "Symbol strefy musi mieć od "
            f"{ZONE_SYMBOL_MIN_LENGTH} do {ZONE_SYMBOL_MAX_LENGTH} znaków.",
            "too_long",
        )
    if not _ALLOWED_RE.fullmatch(canonical):
        raise InvalidZoneSymbolError(
            "Symbol strefy zawiera niedozwolone znaki (dozwolone są litery, cyfry, "
            "'.', '_', '/', '-', ',', '+', '(', ')' oraz pojedyncze spacje).",
            "disallowed_characters",
        )
    return canonical


def zone_symbol_key(symbol: str) -> str:
    """Klucz porównania niewrażliwy na odstępy i wielkość liter (``146 MN`` = ``146mn``)."""
    return "".join(canonicalize_zone_symbol(symbol).split()).casefold()


def same_zone_symbol(left: str, right: str) -> bool:
    """Czy dwa zapisy oznaczają ten sam symbol (odstępy i wielkość liter pomijane)."""
    return zone_symbol_key(left) == zone_symbol_key(right)


# --- wielkość liter jako część symbolu ------------------------------------------------
#
# Zwykle wielkość liter nie rozstrzyga (mapa ``mn``, uchwała ``MN``; OCR). Gdy jednak jeden akt ma rodziny różniące
# się tylko nią (``MNu`` i ``MNU``), są to różne strefy i dla TYCH rodzin każde porównanie jest dokładne: brak
# wartości jest lepszy niż wartość cudzej strefy. Rodzina to litery symbolu (``12MNu`` i ``5MNu`` → ``MNu``).
# Ustalenie należy do jednego dokumentu, więc obowiązuje w bloku ``case_sensitive_families``.

_CASE_SENSITIVE: ContextVar[frozenset[str]] = ContextVar("zone_symbol_case_sensitive", default=frozenset())


def _letters(symbol: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKC", symbol) if char.isalpha())


def case_matters(symbol: str) -> bool:
    """Czy w bieżącym dokumencie wielkość liter tego symbolu odróżnia strefy."""
    families = _CASE_SENSITIVE.get()
    return bool(families) and _letters(symbol).casefold() in families


def fold_symbol_case(symbol: str) -> str:
    """``symbol`` złożony do porównań bez wielkości liter — z wyjątkiem rodzin, w których ona rozstrzyga."""
    return symbol if case_matters(symbol) else symbol.casefold()


def same_case_if_required(found: str, wanted: str) -> bool:
    """Czy dopasowany w tekście zapis ``found`` może oznaczać ``wanted`` pod względem wielkości liter."""
    return not case_matters(wanted) or _letters(found) == _letters(wanted)


@contextmanager
def case_sensitive_families(families: frozenset[str]) -> Iterator[None]:
    """W tym bloku rodziny ``families`` (litery po ``casefold``) są porównywane z uwzględnieniem wielkości liter."""
    token = _CASE_SENSITIVE.set(families)
    try:
        yield
    finally:
        _CASE_SENSITIVE.reset(token)


def colliding_case_families(text: str, requested: Iterable[str]) -> frozenset[str]:
    """Rodziny, w których dokument albo lista żądanych stref mają zapisy różniące się samą wielkością liter.

    Z dokumentu liczą się symbole ze słownika aktu oraz każdy zapis o kształcie symbolu z numerem (wiersze tabel
    i adresy samym symbolem nie trafiają do słownika). Sam symbol z mapy (``mn`` wobec ``MN`` w uchwale) nie
    tworzy takiej rodziny.
    """
    forms: dict[str, set[str]] = {}
    numbered = (
        token for token in _SYMBOL_TOKEN_RE.findall(text)
        if is_zone_symbol_token(token) and any(char.isdigit() for char in token)
    )
    for symbol in (*ZoneSymbolDictionary.from_text(text).symbols, *numbered):
        forms.setdefault(_letters(symbol).casefold(), set()).add(_letters(symbol))
    wanted: dict[str, set[str]] = {}
    for symbol in requested:
        wanted.setdefault(_letters(symbol).casefold(), set()).add(_letters(symbol))
    return frozenset(
        family for family, seen in wanted.items()
        if family and (len(seen) > 1 or len(forms.get(family, ())) > 1)
    )


# --- symbol jednoliterowy -------------------------------------------------------------
# ``W``, ``C``, ``U``, ``Z`` to w tekście także przyimki (``w``, ``z``), spójniki, znaczniki list (``c)``) i początki zdań.
# Taka litera jest wzmianką strefy tylko przy zapisie, który adresuje teren; sam token nie wystarcza.

OneLetterRole = Literal["own", "doubt"]

ONE_LETTER_AFTER_MEMBER_RE: Final[re.Pattern[str]] = re.compile(r"(?:,|\boraz\b|\blub\b|\bi\b)\s*$", re.IGNORECASE)
# Po literze domykającej człon listy stoi interpunkcja, koniec pozycji albo następny człon.
ONE_LETTER_CLOSES_RE: Final[re.Pattern[str]] = re.compile(
    r"[ \t]*(?:[,;:]|\.(?!\w)|[–—]|-(?=\s)|\n\s*(?=[-–—•᠆\xad§]|[a-z]\)|\d+[).])|$|(?:i|oraz|lub)\s+(?=\d*[A-ZĄĆĘŁŃÓŚŹŻ]))"
)
_QUOTE: Final[str] = r"[„”“\"'(\[]*"
# ``symbolem W``, ``oznaczonego literą W``: słowo zapowiada symbol, więc dopuszczamy także małą literę (domykającą).
_OL_SYMBOL_WORD_RE: Final[re.Pattern[str]] = re.compile(rf"(?i:\b(?:symbol\w*|literą|literami))\s*:?\s*{_QUOTE}$")
# ``dla terenu W``, ``obszar oznaczony W``, ``dla W``: przed tym stoi wyłącznie wielka litera (``teren w granicach``).
_OL_TERRAIN_WORD_RE: Final[re.Pattern[str]] = re.compile(
    rf"(?i:\b(?:teren\w*|obszar\w*|jednost\w+(?:\s+planistyczn\w+)?|dla)(?:\s+oznaczon\w*)?)\s*:?\s*{_QUOTE}$"
)
# ``w W ustala się``: sam przyimek wystarcza tylko, gdy po literze stoi czasownik przepisu albo dwukropek.
_OL_PREPOSITION_RE: Final[re.Pattern[str]] = re.compile(rf"(?i:\b(?:w|na))\s+{_QUOTE}$")
_OL_VERB: Final[str] = r"(?:ustala(?:ją)?|obowiązuj(?:e|ą)|dopuszcza(?:ją)?|zakazuje|nakazuje|przeznacza)\b"
_OL_VERB_FOLLOWS_RE: Final[re.Pattern[str]] = re.compile(rf"[ \t\n]*(?::|[ \t\n]{_OL_VERB})")
# Wiersz legendy, tabeli albo nagłówek pozycji: ``W – tereny wód``, ``c) W: …``.
_OL_LINE_LEAD_RE: Final[re.Pattern[str]] = re.compile(r"(?:^|\n)[ \t]*(?:(?:\d+[.)]|[a-z]\)|[•᠆–—-])[ \t]*)?$")
_OL_DASH_FOLLOWS_RE: Final[re.Pattern[str]] = re.compile(r"[ \t]*(?:[–—:|]|-(?=\s))")
# Wcześniejszy człon listy stref (``1KS-5KS, 1E-8E, 1T-2T, W``): symbol z cyfrą albo dwiema wielkimi literami.
_OL_PREVIOUS_MEMBER_RE: Final[re.Pattern[str]] = re.compile(
    r"(?P<member>[^\s,;:()„”\"]+)\)?\s*(?:,|\boraz\b|\blub\b|\bi\b)\s*$", re.IGNORECASE
)
_ROMAN_RE: Final[re.Pattern[str]] = re.compile(r"[IVXL]+")
# Litera będąca czymś innym niż strefa: skrót (``Dz. U. z``), inicjał, klasa drogi, numer załącznika, zabytek (``A-86``),
# wielkość (``L = 65 dB``).
_OL_LABEL_BEFORE_RE: Final[re.Pattern[str]] = re.compile(
    r"(?:(?i:\b(?:klas\w*|kategori\w*|stref\w*|litery|załącznik\w*|zał|etap\w*|rozdział\w*|dział\w*|poz|pkt|lit|ust|rys|tab)\b\.?)"
    r"|\b[A-Za-z]{1,4}\.|[°§/])[ \t\n]*[„\"]?$"
)
_OL_NOT_ZONE_FOLLOWS_RE: Final[re.Pattern[str]] = re.compile(r"[ \t]*(?:=|\.[ \t\n]*[a-z0-9]|\.[ \t]*[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]|[-–—]?[ \t]*\d)")
# Po literze biegnie zwykły tekst (``W przypadku``, ``W Studium``, ``W §6``), a nie następny człon zapisu.
_OL_PROSE_FOLLOWS_RE: Final[re.Pattern[str]] = re.compile(
    rf"[ \t\n]+(?!(?:i|oraz|lub|{_OL_VERB})\b)(?:[^\W\d_]|[§(„\"])"
)
# Śródtytuł ``Dla terenów U`` stojący samotnie na końcu paragrafu (przed następnym ``§``) zapowiada dalszy tekst,
# a nie adresuje przepisów nad sobą, które należą do innego terenu.
_OL_TRAILING_LEAD_RE: Final[re.Pattern[str]] = re.compile(r"(?:^|\n)[ \t]*(?i:dla\s+teren\w*)[ \t]*$")
_OL_TRAILING_FOLLOWS_RE: Final[re.Pattern[str]] = re.compile(r"\s*(?:§|$)")
_OL_WINDOW: Final[int] = 200


def is_one_letter_symbol(symbol: str) -> bool:
    canonical = canonicalize_zone_symbol(symbol)
    return len(canonical) == 1 and canonical.isalpha()


def _follows_symbol_list(lead: str) -> bool:
    """Czy przed literą stoi lista stref: symbol (ew. po nim inne pojedyncze litery) i spójnik albo przecinek."""
    while (previous := _OL_PREVIOUS_MEMBER_RE.search(lead)) is not None:
        member = previous.group("member").rstrip(".")
        before = lead[: previous.start()]
        if len(member) == 1 and member.isupper():
            if _OL_SYMBOL_WORD_RE.search(before) or _OL_TERRAIN_WORD_RE.search(before):
                return True
            lead = before
            continue
        upper = sum(char.isupper() for char in member)
        return _ROMAN_RE.fullmatch(member) is None and (upper >= 2 or (upper == 1 and any(c.isdigit() for c in member)))
    return False


def one_letter_role(text: str, start: int, end: int) -> OneLetterRole | None:
    """Czy litera w ``text[start:end]`` adresuje strefę: ``own`` — tak, ``doubt`` — niepewne, ``None`` — nie.

    Mała litera liczy się tylko po „symbolem/literą” i tylko, gdy domyka zapis. Wielka litera o nierozpoznanym
    otoczeniu, po której nie biegnie zwykłe zdanie i która nie jest skrótem ani oznaczeniem czegoś innego, zostaje
    jako ``doubt`` (wartości do ręcznej weryfikacji).
    """
    lead = text[max(0, start - _OL_WINDOW) : start]
    closes = ONE_LETTER_CLOSES_RE.match(text, end) is not None
    if not text[start:end].isupper():
        return "own" if _OL_SYMBOL_WORD_RE.search(lead) and (closes or _OL_VERB_FOLLOWS_RE.match(text, end)) else None
    if _OL_SYMBOL_WORD_RE.search(lead):
        return "own"
    if _OL_TRAILING_LEAD_RE.search(lead) and _OL_TRAILING_FOLLOWS_RE.match(text, end):
        return "doubt"
    prose = _OL_PROSE_FOLLOWS_RE.match(text, end) is not None
    # ``TERENÓW W PLANIE``: w nagłówku wielkimi literami to przyimek.
    if _OL_TERRAIN_WORD_RE.search(lead) and not re.match(r"[ \t\n]+[A-ZĄĆĘŁŃÓŚŹŻ]{2,}\b", text[end : end + 40]):
        return "own"
    if _OL_PREPOSITION_RE.search(lead) and _OL_VERB_FOLLOWS_RE.match(text, end):
        return "own"
    if _OL_LINE_LEAD_RE.search(lead) and _OL_DASH_FOLLOWS_RE.match(text, end):
        return "own"
    if lead.endswith("(") and text.startswith(")", end):
        return "own"
    if _OL_LABEL_BEFORE_RE.search(lead) or _OL_NOT_ZONE_FOLLOWS_RE.match(text, end) or prose:
        return None
    if closes and _follows_symbol_list(lead):
        return "own"
    return "doubt"


# --- dopasowanie w tekście ------------------------------------------------------------

# Symbol jest całym tokenem: kropka, ukośnik, podkreślnik i łącznik należą do
# symbolu (``MN.1``, ``6.8.MW/U``), więc ``MN`` nie dopasuje tekstu strefy ``MN.1``,
# a ``U`` nie dopasuje ``MW/U``. Przecinek, plus i nawias przyklejone do znaków
# symbolu (bez odstępu) też są jego częścią (``1.4U,MN``, ``G1/2(Z1/4)``), a przecinek
# z odstępem jest separatorem listy (``1Up, 2Up``).
_TOKEN_CHARACTERS: Final[str] = _LETTERS_AND_DIGITS
_TOKEN_BEFORE: Final[str] = (
    rf"(?<![{_TOKEN_CHARACTERS}_./\-])(?<![{_TOKEN_CHARACTERS})][,+(])"
)
_TOKEN_AFTER: Final[str] = (
    rf"(?![{_TOKEN_CHARACTERS}_\-]|[./][{_TOKEN_CHARACTERS}]|[,+(][{_TOKEN_CHARACTERS}])"
)
_FLEX_SPACE: Final[str] = r"\s*"


def _char_class(char: str) -> str:
    if char.isdigit():
        return "digit"
    if char.isalpha():
        return "letter"
    return "other"


# Klasy pomyłek OCR (MP-04): znaki w jednej klasie są zamienne. To JEDYNA tolerancja OCR w module —
# wzorzec tekstowy (``ocr_tolerant``) i klucz słownika (``zone_symbol_ocr_key``) używają tej samej tablicy.
OCR_CONFUSION_CLASSES: Final[tuple[str, ...]] = ("1Il", "0Oo", "5S", "8B")
_OCR_CLASS_REPRESENTATIVE: Final[dict[str, str]] = {
    char: group[0] for group in OCR_CONFUSION_CLASSES for char in group
}
_OCR_CONFUSIONS: Final[dict[str, str]] = {
    char: f"[{group}]" for group in OCR_CONFUSION_CLASSES for char in group
}


def zone_symbol_text_pattern(
    symbol: str, *, with_boundaries: bool = True, ocr_tolerant: bool = False
) -> str:
    """Wzorzec regex symbolu tolerancyjny na odstępy, z granicami całego tokenu.

    Odstęp jest opcjonalny w miejscu spacji symbolu i na styku cyfry z literą, więc
    ``146 MN`` i ``146MN`` dopasowują się nawzajem (także przez złamanie wiersza).
    Z ``ocr_tolerant`` znaki mylone przez OCR (``OCR_CONFUSION_CLASSES``: ``1``/``I``/``l``,
    ``0``/``O``, ``5``/``S``, ``8``/``B``) pasują do siebie; takie dopasowanie jest tylko podstawą
    kary pewności i flagi, nigdy równorzędnym dopasowaniem. Parser rozstrzyga symbol
    przez słownik aktu (``ZoneSymbolDictionary.lookup``), który dopuszcza pomyłkę OCR tylko
    wtedy, gdy wskazuje dokładnie jeden symbol dokumentu. Wzorzec jest przeznaczony do
    ``re.IGNORECASE``.
    """
    canonical = canonicalize_zone_symbol(symbol)
    if not canonical:
        raise InvalidZoneSymbolError("Symbol strefy nie może być pusty.", "empty")
    parts: list[str] = []
    previous: str | None = None
    pending_space = False
    for char in canonical:
        if char == " ":
            pending_space = True
            continue
        if previous is not None:
            transition = {_char_class(previous), _char_class(char)} == {"digit", "letter"}
            if pending_space or transition:
                parts.append(_FLEX_SPACE)
        parts.append(_OCR_CONFUSIONS.get(char, re.escape(char)) if ocr_tolerant else re.escape(char))
        previous = char
        pending_space = False
    body = "".join(parts)
    return f"{_TOKEN_BEFORE}{body}{_TOKEN_AFTER}" if with_boundaries else body


_DIGIT_RUN_BEFORE_RE: Final[re.Pattern[str]] = re.compile(r"([0-9]+)[ \t\n\u00a0]+$")
_SYMBOL_TEXT_CHARACTERS: Final[str] = _LETTERS_AND_DIGITS + "_./-,+()"
_TAIL_WINDOW: Final[int] = 24


def is_tail_of_spaced_symbol(text: str, start: int) -> bool:
    """Czy dopasowanie od ``start`` jest ogonem symbolu ze spacją (``MN`` w ``146 MN``).

    Dopasowanie poprzedzone samodzielną grupą cyfr i odstępem należy do symbolu
    ``146 MN``, a nie jest osobną strefą ``MN``. Cyfra będąca końcem innego symbolu
    (``MN.5 MN.11``) nie jest samodzielna, więc nie blokuje dopasowania.
    """
    begin = max(0, start - _TAIL_WINDOW)
    match = _DIGIT_RUN_BEFORE_RE.search(text[begin:start])
    if match is None:
        return False
    digits_start = begin + match.start(1)
    return digits_start == 0 or text[digits_start - 1] not in _SYMBOL_TEXT_CHARACTERS


def find_zone_symbol_mentions(
    text: str, symbol: str, *, ocr_tolerant: bool = False
) -> list[tuple[int, int]]:
    """Spans wszystkich wystąpień symbolu w tekście (cały token, tolerancyjnie na odstępy)."""
    pattern = re.compile(zone_symbol_text_pattern(symbol, ocr_tolerant=ocr_tolerant), re.IGNORECASE)
    one_letter = is_one_letter_symbol(symbol)
    return [
        (match.start(), match.end())
        for match in pattern.finditer(text)
        if not is_tail_of_spaced_symbol(text, match.start()) and same_case_if_required(match.group(0), symbol)
        and not (one_letter and one_letter_role(text, match.start(), match.end()) is None)
    ]


# --- zakresy symboli („1KDZ-11KDZ”, „1MN-U – 5MN-U”, „1-13MWU”) ----------------------------------

_RANGE_TOKEN_CHARS: Final[str] = _LETTERS_AND_DIGITS + "._/()+"
_RANGE_BEFORE: Final[str] = rf"(?<![{_LETTERS_AND_DIGITS}_./\-])"
# Dwie postacie zapisu: myślnik w tokenach (``1MN-U – 5MN-U``, separator to półpauza albo myślnik ze
# spacjami) oraz zwykły myślnik bez spacji, także z łamaniem wiersza (``1KDZ-11KDZ``, ``26U-\n27U``),
# gdzie tokeny nie zawierają myślnika, żeby ``1MN-U`` nie zlewało się z zakresem.
_DASH_RANGE_RE: Final[re.Pattern[str]] = re.compile(
    rf"{_RANGE_BEFORE}(?P<a>[{_LETTERS_AND_DIGITS}][{_RANGE_TOKEN_CHARS}\-]*)(?:\s*[–—]\s*|\s+-\s+)"
    rf"(?P<b>[{_LETTERS_AND_DIGITS}][{_RANGE_TOKEN_CHARS}\-]*)"
)
_HYPHEN_RANGE_RE: Final[re.Pattern[str]] = re.compile(
    rf"{_RANGE_BEFORE}(?P<a>[{_LETTERS_AND_DIGITS}][{_RANGE_TOKEN_CHARS}]*)\s*-\s*"
    rf"(?P<b>[{_LETTERS_AND_DIGITS}][{_RANGE_TOKEN_CHARS}]*)"
)
_ORDINAL_RE: Final[re.Pattern[str]] = re.compile(r"^(?P<pre>.*?)(?P<num>\d+)(?P<suf>\D*)$")
MAX_SYMBOL_RANGE: Final[int] = 200


def _ordinal(token: str, *, fold: bool = True) -> tuple[str, int, str] | None:
    """Rozkład symbolu na przedrostek, numer porządkowy i przyrostek (bez odstępów)."""
    compact = re.sub(r"\s+", "", token).strip(".,;:")
    match = _ORDINAL_RE.match(compact.casefold() if fold else compact)
    return (match.group("pre"), int(match.group("num")), match.group("suf")) if match else None


def find_zone_symbol_range_mentions(text: str, symbol: str) -> list[tuple[int, int]]:
    """Spans zakresów symboli obejmujących ``symbol`` (końce zakresu włącznie).

    Zakres to dwa symbole o tym samym przedrostku i przyrostku i rosnących numerach porządkowych:
    ``1KDZ-11KDZ`` obejmuje ``2KDZ`` i ``11KDZ``, ``MW.1-MW.5`` obejmuje ``MW.3``. Skrót ``1-13MWU``
    oznacza ``1MWU-13MWU``. Wielkość liter nie rozstrzyga, o ile jest czym rozstrzygnąć: plan
    może mieć rodziny ``MNu`` i ``MNU`` (Pisz), więc gdy jakiś zakres pasuje co do wielkości liter,
    zakresy różniące się od niego tylko wielkością liter są pomijane. Zapis bez litery w przedrostku
    i przyrostku (``10-12``) nie jest zakresem symboli, a rozpiętość ponad ``MAX_SYMBOL_RANGE`` numerów
    jest pomijana (śmieci OCR, tabele liczb).
    """
    target = _ordinal(symbol)
    exact_target = _ordinal(symbol, fold=False)
    if target is None or exact_target is None or not (target[0] or target[2]):
        return []
    exact: set[tuple[int, int]] = set()
    folded: set[tuple[int, int]] = set()
    for pattern in (_DASH_RANGE_RE, _HYPHEN_RANGE_RE):
        for match in pattern.finditer(text):
            span = (match.start(), match.end())
            for fold, bucket, wanted in ((True, folded, target), (False, exact, exact_target)):
                first, last = _ordinal(match.group("a"), fold=fold), _ordinal(match.group("b"), fold=fold)
                if first is None or last is None:
                    continue
                if not (first[0] or first[2]) and (last[0] or last[2]):
                    first = (last[0], first[1], last[2])  # „1-13MWU”: przedrostek i przyrostek z drugiego końca
                if not (first[0] or first[2]) or (first[0], first[2]) != (last[0], last[2]):
                    continue
                if (first[0], first[2]) != (wanted[0], wanted[2]):
                    continue
                if first[1] <= wanted[1] <= last[1] and last[1] - first[1] <= MAX_SYMBOL_RANGE:
                    bucket.add(span)
    return sorted(exact) if case_matters(symbol) else sorted(exact or folded)


def split_symbol_range_token(token: str) -> tuple[str, str] | None:
    """Rozdziela pojedynczy token ``1MNU-20MNU`` (myślnik bez odstępów) na końce zakresu symboli.

    Zwraca ``None``, gdy token nie jest zakresem: symbol ze zwykłym myślnikiem (``2MN-U``, ``230_U-1``)
    ma po obu stronach myślnika co innego niż ten sam przedrostek i przyrostek z rosnącym numerem.
    """
    match = _HYPHEN_RANGE_RE.fullmatch(token)
    if match is None:
        return None
    first, last = _ordinal(match.group("a")), _ordinal(match.group("b"))
    if first is None or last is None:
        return None
    if not (first[0] or first[2]) and (last[0] or last[2]):
        first = (last[0], first[1], last[2])
    if not (first[0] or first[2]) or (first[0], first[2]) != (last[0], last[2]) or first[1] >= last[1]:
        return None
    return match.group("a"), match.group("b")


# --- słownik symboli aktu i dopasowanie odporne na OCR (MP-04) ---------------------------------------
#
# Słownik jest budowany z dokumentu (symbole wymienione po „symbolem/symbolami”, po „oznaczone”, po
# „teren/terenie/terenach”, z zakresów typu ``1KDZ-11KDZ`` i ``od 2.1MN do 2.5MN`` rozwiniętych do
# pojedynczych symboli). Symbol z mapy (czysty) jest dopasowywany do symbolu W DOKUMENCIE w czterech
# krokach, z których każdy kolejny jest dopuszczony tylko wtedy, gdy wskazuje DOKŁADNIE JEDEN symbol
# słownika (inaczej wynik to ``ambiguous`` i parser zostawia strefę nierozstrzygniętą):
#
#   1. ``exact``  — ten sam znak po znaku, z pominięciem odstępów (``146 MN`` = ``146MN``); wielkość liter
#                   rozstrzyga, o ile słownik ma rodziny różniące się nią (``MNu`` i ``MNU``, ADR-021);
#   2. ``exact``  — ta sama wielkość liter po złożeniu, gdy słownik ma tylko jedną taką postać;
#   3. ``near``   — różnica w kropkach i odstępach (``6.6.MW/U`` ↔ ``6.6MW/U``) po ujednoliceniu ukośników
#                   i myślników typograficznych;
#   4. ``ocr``    — klasy pomyłek OCR z ``OCR_CONFUSION_CLASSES`` (``A1MN`` ↔ ``AIMN``, ``A1U-O`` ↔ ``A1U-0``),
#                   wyłącznie na życzenie wywołującego (tekst z OCR). Bez rozmytego dopasowania poza tymi klasami.

_SYMBOL_FOLD: Final[dict[int, str]] = {
    ord("\\"): "/", ord("∕"): "/", ord("⁄"): "/", ord("‐"): "-", ord("‑"): "-",
    ord("‒"): "-", ord("−"): "-",
}
# Rzymskie numery i słowa zapisywane wielkimi literami, które nie są symbolami stref.
_NON_SYMBOL_WORDS: Final[frozenset[str]] = frozenset({
    "UNKNOWN", "NR", "PLANU", "TERENU", "TERENÓW", "OBSZARU", "UCHWAŁY", "UCHWAŁA", "ORAZ", "LUB", "ROZDZIAŁ",
    "DZ", "UST", "PKT", "ART", "LIT", "POZ", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII",
    "TEREN", "TERENY", "OBSZAR", "PLAN", "STREFA",
})
# Zapis samymi literami dłuższy niż symbol strefy bywa (tytuły i nagłówki wielkimi literami: „OBOWIĄZUJĄCE”).
_MAX_LETTER_ONLY_SYMBOL: Final[int] = 6
_SYMBOL_UPPER: Final[str] = "A-ZĄĆĘŁŃÓŚŹŻ"
_SYMBOL_ALNUM: Final[str] = "0-9A-Za-ząćęłńóśźżĄĆĘŁŃÓŚŹŻ"
_SYMBOL_TOKEN: Final[str] = (
    rf"(?:\d{{1,4}}[  ](?=[{_SYMBOL_UPPER}]))?[0-9{_SYMBOL_UPPER}](?:[{_SYMBOL_ALNUM}]|[._/\-](?=[{_SYMBOL_ALNUM}]))*"
    rf"(?:,[0-9{_SYMBOL_UPPER}][{_SYMBOL_ALNUM}]*)*"
)
_SYMBOL_TOKEN_RE: Final[re.Pattern[str]] = re.compile(_SYMBOL_TOKEN)
_RANGE_SEP_RE: Final[re.Pattern[str]] = re.compile(r"\s*[–—‒]\s*|\s+-\s+|\s+do\s+")
_LIST_SEP_RE: Final[re.Pattern[str]] = re.compile(r"\s*,\s+|\s+i\s+|\s+oraz\s+|\s+lub\s+|\s*;\s*")
_SPACE_SEP_RE: Final[re.Pattern[str]] = re.compile(r"\s+")
_LIST_START_RE: Final[re.Pattern[str]] = re.compile(r"\s*:?\s*(?:od\s+)?")
_HYPHEN_BREAK_RE: Final[re.Pattern[str]] = re.compile(r"(?<=[0-9A-Za-z])-[ \t]*\n[ \t]*(?=[0-9A-Za-z])")
_KEYWORD_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?P<symbol>symbol\w*)|\b(?P<marked>oznaczon\w*|oznaczając\w*)|\b(?P<terrain>teren(?:ie|ach|ów|u|y)?|obszar\w*)\b",
    re.IGNORECASE,
)
_SYMBOL_FILLER_RE: Final[re.Pattern[str]] = re.compile(
    r"\s+(?:terenu|terenów|terenach|literowym|literowymi|cyfrowym|cyfrowymi|liczbowym|liczbowymi|"
    r"cyfrowo-literowym|cyfrowo-literowymi|przeznaczenia|funkcjonalnych|funkcjonalnego)\b",
    re.IGNORECASE,
)
_MARKED_LOCATIVE_RE: Final[re.Pattern[str]] = re.compile(
    r"\s+(?:na\s+rysunku\s+planu(?:\s+miejscowego)?|w\s+planie(?:\s+miejscowym)?|"
    r"w\s+załączniku\s+nr\s+\S+(?:\s+i\s+\S+)?\s+do\s+uchwały)\b",
    re.IGNORECASE,
)
_TERRAIN_WORD_RE: Final[re.Pattern[str]] = re.compile(r"\b(?:teren\w*|obszar\w*|stref\w*)", re.IGNORECASE)


def normalize_symbol_text(symbol: str) -> str:
    """Forma do porównań: NFKC, jeden rodzaj ukośnika i myślnika, bez odstępów brzegowych."""
    return canonicalize_zone_symbol(symbol).translate(_SYMBOL_FOLD)


def zone_symbol_exact_key(symbol: str) -> str:
    """Klucz dokładny: bez odstępów, z zachowaniem wielkości liter (rodziny ``MNu`` i ``MNU`` są różne)."""
    return "".join(normalize_symbol_text(symbol).split())


def zone_symbol_loose_key(symbol: str) -> str:
    """Klucz luźny: bez odstępów i kropek, bez wielkości liter (``6.6.MW/U`` = ``6.6 MW/U`` = ``66mw/u``)."""
    return fold_symbol_case(_without_dots(symbol))


def _without_dots(symbol: str) -> str:
    return zone_symbol_exact_key(symbol).replace(".", "")


def zone_symbol_ocr_key(symbol: str) -> str:
    """Klucz klas pomyłek OCR: znaki jednej klasy (``1``/``I``/``l`` itd.) są tym samym znakiem."""
    mapped = "".join(_OCR_CLASS_REPRESENTATIVE.get(char, char) for char in _without_dots(symbol))
    return mapped if case_matters(symbol) else mapped.casefold()


def is_zone_symbol_token(token: str) -> bool:
    """Czy token wygląda na symbol strefy: ma cyfrę albo dwie wielkie litery i co najmniej jedną wielką literę.

    Odrzuca słowa pospolite (``na``, ``symbolami``, ``w``), liczby, rzymskie numery i znaczniki techniczne
    (``UNKNOWN``). To filtr kształtu, nie dowód, że token oznacza strefę — o tym decyduje kontekst listy.
    """
    if not token or len(token) > ZONE_SYMBOL_MAX_LENGTH or token.upper() in _NON_SYMBOL_WORDS:
        return False
    letters = [char for char in token if char.isalpha()]
    if not letters or not any(char.isupper() for char in letters):
        return False
    if len(letters) == len(token) and len(token) > _MAX_LETTER_ONLY_SYMBOL:
        return False
    return any(char.isdigit() for char in token) or sum(char.isupper() for char in letters) >= 2


def expand_symbol_range(first: str, last: str) -> list[str] | None:
    """Rozwija zakres ``1KDZ``–``11KDZ`` (także ``1``–``13MWU``) do symboli; ``None``, gdy to nie zakres.

    Zakres to dwa symbole o tym samym przedrostku i przyrostku i rosnących numerach; wielkość liter pierwszego
    końca jest zachowana w wynikach. Rozpiętość ponad ``MAX_SYMBOL_RANGE`` numerów nie jest rozwijana.
    """
    low, high = _ordinal(first, fold=False), _ordinal(last, fold=False)
    if low is None or high is None:
        return None
    if not (low[0] or low[2]) and (high[0] or high[2]):
        low = (high[0], low[1], high[2])
    if not (low[0] or low[2]) or (low[0].casefold(), low[2].casefold()) != (high[0].casefold(), high[2].casefold()):
        return None
    if not low[1] < high[1] or high[1] - low[1] > MAX_SYMBOL_RANGE:
        return None
    return [f"{low[0]}{number}{low[2]}" for number in range(low[1], high[1] + 1)]


def _expand_pair(first: str, last: str) -> list[str]:
    return expand_symbol_range(first, last) or [first, last]


def _single_token_range(token: str) -> list[str]:
    parts = split_symbol_range_token(token)
    return (expand_symbol_range(*parts) if parts is not None else None) or [token]


def _parse_symbol_list(text: str, start: int) -> list[str]:
    """Lista symboli od ``start``: ``A, B i C``, ``A – B`` (zakres), ``od A do B``; kończy ją pierwszy nie-symbol."""
    head = _LIST_START_RE.match(text, start)
    position = head.end() if head else start
    symbols: list[str] = []
    pending: str | None = None  # lewy koniec zakresu oczekujący na prawy
    separator_is_range = False
    while True:
        match = _SYMBOL_TOKEN_RE.match(text, position)
        if match is None or not is_zone_symbol_token(match.group()):
            break
        token = match.group()
        if separator_is_range and pending is not None:
            symbols.pop()
            symbols.extend(_expand_pair(pending, token))
        else:
            symbols.extend(_single_token_range(token))
        pending = token
        position = match.end()
        separator_is_range = False
        for pattern, is_range in ((_RANGE_SEP_RE, True), (_LIST_SEP_RE, False), (_SPACE_SEP_RE, False)):
            separator = pattern.match(text, position)
            if separator is None:
                continue
            following = _SYMBOL_TOKEN_RE.match(text, separator.end())
            if following is None or not is_zone_symbol_token(following.group()):
                continue
            if pattern is _SPACE_SEP_RE and not any(char.isdigit() for char in following.group()):
                continue
            position, separator_is_range = separator.end(), is_range
            break
        else:
            break
    return list(dict.fromkeys(symbols))


def expand_symbol_list(text: str) -> list[str]:
    """Symbole z klucza pozycji listy (``A, B i C``, ``od A do B``, ``A – B``) po rozwinięciu zakresów.

    Pusta lista oznacza, że tekst nie zaczyna się od symbolu (to nie jest klucz symboli). Kończy ją pierwszy
    token, który nie wygląda na symbol — wołający sprawdza, czy konsumuje cały klucz (``is_zone_symbol_token``).
    """
    return _parse_symbol_list(text, 0)


_OBJECT_WORD_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:obiekt\w*|zabytk\w*|pomnik\w*|kapliczk\w*|stanowisk\w*|dobr\w*\s+kultury|drzew\w*)", re.IGNORECASE
)
_SENTENCE_START_RE: Final[re.Pattern[str]] = re.compile(
    r"(?<!\bul)(?<!\bnr)(?<!\bdz)(?<!\bobr)(?<!\bust)(?<!\bpkt)(?<!\bpoz)(?<!\bart)\.\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ§])|§"
)
_CONTEXT_WINDOW: Final[int] = 300


def _is_object_symbol(text: str, offset: int) -> bool:
    """Czy symbol przed ``offset`` oznacza obiekt (zabytek, pomnik, drzewo), a nie teren.

    Decyduje najbliższe słowo w zdaniu: obiekt (``obiekt ujęty w ewidencji zabytków, oznaczony symbolem E1``)
    czy teren (``Dla terenu …, oznaczonego symbolem MN.1``). Gdy nie ma żadnego z nich, symbol w nawiasie
    (``(oznaczona symbolem E4)``) jest obiektem, a poza nawiasem — terenem.
    """
    window = text[max(0, offset - _CONTEXT_WINDOW) : offset]
    starts = list(_SENTENCE_START_RE.finditer(window))
    sentence = window[starts[-1].end() :] if starts else window
    terrain = [m.start() for m in _TERRAIN_WORD_RE.finditer(sentence)]
    objects = [m.start() for m in _OBJECT_WORD_RE.finditer(sentence)]
    if objects or terrain:
        return bool(objects) and (not terrain or objects[-1] > terrain[-1])
    opening = sentence.rfind("(")
    return opening >= 0 and ")" not in sentence[opening:]


@dataclass(frozen=True)
class SymbolLookup:
    """Wynik dopasowania symbolu z mapy do słownika aktu."""

    status: Literal["exact", "near", "ocr", "ambiguous", "absent"]
    symbol: str | None = None  # zapis symbolu w dokumencie (przy ``exact``/``near``/``ocr``)
    candidates: tuple[str, ...] = ()  # przy ``ambiguous``: symbole słownika, które pasują


class ZoneSymbolDictionary:
    """Słownik symboli stref jednego aktu: zapisy z dokumentu, bez duplikatów, w kolejności pierwszego użycia."""

    def __init__(self, symbols: Iterable[str] = (), *, weak: Iterable[str] = ()) -> None:
        self._order: dict[str, str] = {}
        self._weak: set[str] = set()
        for symbol in symbols:
            self._add(symbol)
        for symbol in weak:
            key = zone_symbol_exact_key(symbol)
            if key not in self._order and self._add(symbol) is not None:
                self._weak.add(key)  # symbol znany tylko z kontekstu obiektu (np. „(oznaczona symbolem E4)”)

    def _add(self, symbol: str) -> str | None:
        canonical = canonicalize_zone_symbol(symbol)
        if not canonical or len(canonical) > ZONE_SYMBOL_MAX_LENGTH:
            return None
        key = zone_symbol_exact_key(canonical)
        self._order.setdefault(key, canonical)
        return key

    @classmethod
    def from_text(cls, text: str) -> "ZoneSymbolDictionary":
        """Słownik z tekstu dokumentu: symbole z list po „symbolem/oznaczone/teren” i z rozwiniętych zakresów."""
        strong: list[str] = []
        weak: list[str] = []
        prepared = _HYPHEN_BREAK_RE.sub("-", text)
        for keyword in _KEYWORD_RE.finditer(prepared):
            position = keyword.end()
            if keyword.group("symbol"):
                for _ in range(2):
                    filler = _SYMBOL_FILLER_RE.match(prepared, position)
                    if filler is None:
                        break
                    position = filler.end()
            elif keyword.group("marked"):
                locative = _MARKED_LOCATIVE_RE.match(prepared, position)
                position = locative.end() if locative else position
            found = _parse_symbol_list(prepared, position)
            if found:
                object_context = keyword.group("symbol") and _is_object_symbol(prepared, keyword.start())
                (weak if object_context else strong).extend(found)
        return cls(strong, weak=weak)

    def with_symbols(self, symbols: Iterable[str]) -> "ZoneSymbolDictionary":
        """Kopia słownika z dodatkowymi symbolami (np. z nagłówków pozycji list w strukturze dokumentu)."""
        merged = ZoneSymbolDictionary(self._order.values())
        merged._weak = set(self._weak)
        for symbol in symbols:
            key = merged._add(symbol)
            if key is not None:
                merged._weak.discard(key)
        return merged

    @property
    def symbols(self) -> tuple[str, ...]:
        return tuple(self._order.values())

    @property
    def zone_symbols(self) -> tuple[str, ...]:
        """Symbole nadające się do odkrywania stref: bez obiektów w nawiasach i bez haseł rodzin.

        Zapis tylko literowy (``MN``, ``KDD``) jest hasłem rodziny z legendy, gdy w słowniku jest symbol
        z numerem zawierający te litery (``A1MN``, ``2.1MN``, ``MN/U.1``); wtedy nie jest osobną strefą.
        """
        strong = [symbol for key, symbol in self._order.items() if key not in self._weak]
        numbered_cores = [
            re.sub(r"[0-9._ ,]", "", normalize_symbol_text(symbol)) for symbol in strong if any(c.isdigit() for c in symbol)
        ]
        return tuple(
            symbol for symbol in strong
            if any(c.isdigit() for c in symbol) or not any(symbol in core for core in numbered_cores)
        )

    def __contains__(self, symbol: object) -> bool:
        return isinstance(symbol, str) and zone_symbol_exact_key(symbol) in self._order

    def __len__(self) -> int:
        return len(self._order)

    def lookup(self, symbol: str, *, ocr: bool = True) -> SymbolLookup:
        """Symbol z mapy → zapis w dokumencie; każdy krok poza dokładnym wymaga jednoznaczności (jeden symbol)."""
        key = zone_symbol_exact_key(symbol)
        if key in self._order:
            return SymbolLookup("exact", self._order[key])
        steps: list[tuple[str, Callable[[str], str]]] = [
            ("exact", lambda s: fold_symbol_case(zone_symbol_exact_key(s))),
            ("near", zone_symbol_loose_key),
        ]
        if ocr:
            steps.append(("ocr", zone_symbol_ocr_key))
        for status, keyer in steps:
            wanted = keyer(symbol)
            matching = tuple(form for form in self._order.values() if keyer(form) == wanted)
            if len(matching) == 1:
                return SymbolLookup(status, matching[0])  # type: ignore[arg-type]
            if len(matching) > 1:
                return SymbolLookup("ambiguous", None, matching)
        if case_matters(symbol):
            # Dokument ma tę rodzinę w dwóch wielkościach liter, a żądanej nie ma: nie wybieramy po cichu.
            wanted = key.casefold()
            others = tuple(form for form in self._order.values() if zone_symbol_exact_key(form).casefold() == wanted)
            if others:
                return SymbolLookup("ambiguous", None, others)
        return SymbolLookup("absent")


def build_zone_symbol_dictionary(text: str, extra: Iterable[str] = ()) -> ZoneSymbolDictionary:
    """Słownik symboli aktu z tekstu dokumentu i (opcjonalnie) z symboli znanych skądinąd (np. z mapy)."""
    dictionary = ZoneSymbolDictionary.from_text(text)
    return dictionary.with_symbols(extra) if extra else dictionary
