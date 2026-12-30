"""Strefa wymieniona tylko jako punkt odniesienia (tryb ``legacy``).

``linia zabudowy 6 m od drogi 1KDW``, ``od strony terenu Uk.1``, ``obsługa terenu z dróg 1KDD``: przepis dotyczy
innego terenu, więc jego wartości nie są wartościami wymienionej strefy. Każda wzmianka, której tu nie rozpoznano,
uchodzi za adres (dotychczasowe zachowanie). Zapis niepewny (``od 1KDW`` bez rzeczownika, ``wzdłuż drogi 1KDW``)
zostawia wartość do ręcznej weryfikacji. Śródtytuł ``Dla terenów X`` na końcu § też nie adresuje tekstu nad sobą.
"""

from __future__ import annotations

import re
from typing import Final, Literal

from app.shared.zone_symbol import (
    find_zone_symbol_mentions,
    find_zone_symbol_range_mentions,
    is_one_letter_symbol,
    one_letter_role,
)

MentionRole = Literal["own", "doubt", "reference"]

# Rzeczownik i jego określenia stojące między zwrotem odniesienia a symbolem.
_NOUN: Final[str] = r"(?:teren\w*|drog\w*|dr[óo]g|ulic\w*|ul\.|ciąg\w*)"
_QUALIFIER: Final[str] = (
    rf"(?:{_NOUN}|publiczn\w*|wewnętrzn\w*|dojazdow\w*|lokaln\w*|zbiorcz\w*|główn\w*|klas\w*|lasu|lasów|zieleni"
    r"|urządzon\w*|piesz\w*(?:-\w+)?|rowerow\w*|oznaczon\w*|na|rysunku|planu|pianu|w|symbol\w*)"
)
# ``od drogi publicznej (1KDZ)``, ``od ulicy Lipowej (1KDL)``.
_TAIL: Final[str] = rf"(?:\s*:?\s*{_QUALIFIER}\b)*\s*:?\s*(?:[^,;.:()]{{0,40}}\()?"
_LINE: Final[str] = r"(?:linii\s+(?:rozgraniczając\w+\s+)?|granic\w*\s+(?:z\s+)?)"
_HEADS: Final[str] = (
    rf"(?:\bod\s+(?:strony(?:\s+{_LINE})?|{_LINE}(?={_NOUN}\b)|(?={_NOUN}\b))"
    rf"|\bod\s+{_LINE}(?=[0-9A-Z])"
    rf"|\bprzyl(?:eg|ég|eg[łl])\w*\s+(?:bezpośrednio\s+)?(?:do|z)\b"
    rf"|\bsąsiad\w+\s+(?:bezpośrednio\s+)?z\b|\bw\s+sąsiedztwie\b|\bna\s+styku\s+z\b"
    rf"|\bgranic\w*\s+z\b"
    # ``miejsc postojowych do obsługi działek w terenach X``, ``placów zabaw związanych z Terenami X``.
    rf"|\bdo\s+obsługi\s+(?:dział\w+\s+(?:budowlan\w+\s+)?)?(?:(?:w|na)\s+)?(?=teren)|\bzwiązan\w+\s+z(?=\s+teren)"
    rf"|\b(?:dojazd|dostęp|wjazd|zjazd)(?:u|em|y|ów)?\s+(?:(?:z|ze)\s+)?(?=(?:teren\w*\s+)?(?:drog|dr[óo]g|ulic|ciąg)))"
)
# ``z dróg`` i ``przez teren`` są odniesieniem tylko w zdaniu o dojeździe albo obsłudze (``odprowadzanie wód z dróg``
# dotyczy drogi).
_FROM_ROADS: Final[str] = (
    r"(?:\bz(?:e)?(?=\s+(?:teren\w*\s+)?(?:drog|dr[óo]g|ulic|ciąg))|\b(?:po)?przez(?=\s+teren(?!\w*\s+(?:drog|dr[óo]g))))"
)
_ACCESS: Final[re.Pattern[str]] = re.compile(r"(?i:dojazd|dojści|dostęp(?!n)|zjazd|wjazd|obsług|skomunikowa)")
_SENTENCE: Final[re.Pattern[str]] = re.compile(r"[;§]|\.\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])")
# Wcześniejsze symbole tej samej listy: ``od dróg 1KDD, 2KDD i [3KDD]``, ``od terenów ZP.1-[ZP.4]``; sama spacja to
# symbol z klasą drogi (``od drogi 2KD [L1/2]``) albo zgubiony przecinek.
_SYMBOL: Final[str] = r"(?=[\w./+-]*[A-ZĄĆĘŁŃÓŚŹŻ])[0-9A-ZĄĆĘŁŃÓŚŹŻ][\w./+-]*"
_LIST: Final[str] = rf"(?:(?-i:{_SYMBOL})(?:\s*(?:,|i\b|oraz\b|lub\b|[-–—]|do\b)\s*|\s+))*"

_REFERENCE: Final[re.Pattern[str]] = re.compile(rf"(?i:{_HEADS}{_TAIL}\s*{_LIST})$")
_ACCESS_ROADS: Final[re.Pattern[str]] = re.compile(rf"(?i:{_FROM_ROADS}{_TAIL}\s*{_LIST})$")
# ``poprzez drogi 1KDG`` bywa opisem samego układu dróg, więc jest tylko zapisem niepewnym.
_DOUBT: Final[re.Pattern[str]] = re.compile(
    rf"(?i:(?:\bod|\bwzdłuż(?:\s+{_LINE})?|\bpoprzez(?=\s*:?\s*{_NOUN}\b)){_TAIL}\s*{_LIST})$"
)
# ``symbolami: od 1.1U do 1.7U`` to adres przedziałem, a nie odległość.
_ADDRESS_RANGE: Final[re.Pattern[str]] = re.compile(rf"(?i:symbol\w*\s*:?\s*od\s+){_LIST}$")
# Śródtytuł ``Dla terenów U`` kończący § zapowiada następny przepis, więc nie adresuje tekstu nad sobą. Tylko osobny
# wiersz po zakończonym zdaniu (albo sam w jednostce); zdanie złamane w wierszu uchodzi za adres.
_TRAILING_SUBHEADING: Final[re.Pattern[str]] = re.compile(
    rf"(?:\A\s*|(?<=[.;])[ \t]*\n\s*)Dla\s+teren(?:u|ów)\s+"
    rf"(?P<symbols>{_SYMBOL}(?:\s*(?:,|i\b|oraz\b|[-–—])\s*{_SYMBOL})*)(?<!\.)\s*\Z"
)
_WINDOW: Final[int] = 200


def _role(text: str, position: int) -> MentionRole:
    lead = text[max(0, position - _WINDOW) : position]
    if _ADDRESS_RANGE.search(lead):
        return "own"
    if _REFERENCE.search(lead):
        return "reference"
    access = _ACCESS_ROADS.search(lead)
    if access is not None and _ACCESS.search(_SENTENCE.split(lead[: access.start()])[-1]):
        return "reference"
    return "doubt" if _DOUBT.search(lead) else "own"


def mention_role(text: str, zone_symbol: str) -> MentionRole:
    """Jak tekst wymienia strefę: ``own`` — gdzieś jako adres (albo wcale); ``reference`` — wyłącznie jako punkt
    odniesienia; ``doubt`` — bez pewnego adresu i z co najmniej jednym zapisem niepewnym."""
    spans = find_zone_symbol_mentions(text, zone_symbol) + find_zone_symbol_range_mentions(text, zone_symbol)
    one_letter = is_one_letter_symbol(zone_symbol)
    subheading = _TRAILING_SUBHEADING.search(text)
    roles: set[MentionRole] = set()
    for start, end in spans:
        role = "reference" if subheading and start >= subheading.start("symbols") else _role(text, start)
        # Litera o niepewnym adresie (``one_letter_role``) nie daje pewnego przypisania.
        roles.add("doubt" if role == "own" and one_letter and one_letter_role(text, start, end) == "doubt" else role)
    if not roles or "own" in roles:
        return "own"
    return "doubt" if "doubt" in roles else "reference"
