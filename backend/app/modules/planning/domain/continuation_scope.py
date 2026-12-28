"""Ile dalszego ciągu sekcji (np. następnej strony) na pewno dotyczy strefy.

Reguła jest celowo ostrożna i nie zależy od sformułowania wiersza: dalszy ciąg należy do strefy tylko wtedy, gdy po
ostatnim wymienieniu jej symbolu nie pada symbol innej strefy, i tylko do pozycji, w której pojawia się coś innego:
obcy symbol, adres bez symbolu (``dla pozostałych terenów``), następny paragraf albo tytuł.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import Final

from app.modules.planning.domain.quantity_engine import is_bare_symbol, range_contains, symbol_key

_TOKEN: Final[re.Pattern[str]] = re.compile(r"[0-9A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż](?:[0-9A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż._/+-]*[0-9A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż])?")
_LIST_GAP: Final[re.Pattern[str]] = re.compile(r"\s*(?:,|\bi\b|\boraz\b|\ba\s+także\b|\blub\b)?\s*", re.IGNORECASE)
_RANGE_GAP: Final[re.Pattern[str]] = re.compile(r"\s*(?:[–—−-]|\bdo\b)\s*", re.IGNORECASE)
_MARKER: Final[str] = r"(?:\d{1,3}[.)]|[a-z]{1,2}\)|[-–—•᠆])"
# Początek pozycji: znacznik listy na początku wiersza albo koniec poprzedniej pozycji (``;``, kropka).
_ITEM_START: Final[re.Pattern[str]] = re.compile(rf"\n(?=[ \t]*{_MARKER}[ \t])|;|(?<=[^\d\s]{{3}})\.(?=\s)|:(?=[ \t]*\n)")
# Symbol jest adresem (a nie sąsiadem czy punktem odniesienia), gdy tuż przed nim stoi „dla/w/na (terenu)”, „symbolem”
# albo znacznik pozycji na początku wiersza.
_ADDRESSES: Final[re.Pattern[str]] = re.compile(
    rf"(?:(?i:\b(?:dla|w|na)(?:\s+teren\w*)?)|(?i:symbol\w*(?:\s+teren\w*)?)\s*:?|(?:^|\n)[ \t]*(?:{_MARKER}[ \t]*)?)\s*$"
)
_REFERENCE: Final[re.Pattern[str]] = re.compile(r"(?i:\bod\b|granic|dojazd|dojści|dostęp|zjazd|wjazd|obsług|sąsied|przyleg|\bpoza\b)")
# Adres czegoś innego bez symbolu i granice redakcyjne.
_OTHER_ADDRESS: Final[re.Pattern[str]] = re.compile(
    rf"^[ \t]*(?:§|(?i:Rozdział|DZIAŁ)\b)"
    rf"|^[ \t]*[A-ZĄĆĘŁŃÓŚŹŻ]{{4,}}(?:[ \t]+[A-ZĄĆĘŁŃÓŚŹŻ]+)+[ \t]*$"
    rf"|^[ \t]*(?:{_MARKER}[ \t]*)?(?:(?i:dla|w[ \t]+odniesieniu[ \t]+do|w[ \t]+zakresie|w|na)[ \t]+)?(?i:teren|jednost)\w*"
    rf"|(?i:pozostał\w+[ \t\n]+(?:teren|obszar)\w*)",
    re.MULTILINE,
)


def _mentions(text: str, target: str, known: Collection[str]) -> list[tuple[int, bool]]:
    """``(pozycja, czy lista symboli obejmuje strefę)`` dla każdej listy symboli stref w tekście."""
    keys = {symbol_key(symbol) for symbol in known} | {symbol_key(target)}
    runs: list[tuple[int, bool]] = []
    end = None
    previous = ""
    for match in _TOKEN.finditer(text):
        token = match.group(0)
        parts = token.split("-")
        if symbol_key(token) not in keys and not is_bare_symbol(token):
            if not (len(parts) == 2 and all(is_bare_symbol(part) for part in parts)):
                continue
        named = symbol_key(token) == symbol_key(target) or (
            len(parts) == 2 and range_contains(parts[0], parts[1], target) is True
        )
        if end is not None and (_LIST_GAP.fullmatch(text, end, match.start()) or _RANGE_GAP.fullmatch(text, end, match.start())):
            if _RANGE_GAP.fullmatch(text, end, match.start()):
                named = named or range_contains(previous, token, target) is True
            runs[-1] = (runs[-1][0], runs[-1][1] or named)
        else:
            runs.append((match.start(), named))
        end, previous = match.end(), token
    return runs


def _is_address(text: str, position: int) -> bool:
    lead = text[max(0, position - 60) : position]
    return _ADDRESSES.search(lead) is not None and _REFERENCE.search(lead.rsplit("\n", 1)[-1]) is None


def own_continuation(before: str, text: str, target: str, known: Collection[str]) -> str:
    """Początek ``text`` (dalszego ciągu po ``before``), który dotyczy strefy ``target``; może być pusty.

    ``before`` to tekst sekcji od jej początku: pierwszy i ostatni wymieniony w nim adres musi obejmować strefę.
    ``known`` to symbole stref ze słownika dokumentu (obejmuje symbole bez cyfr, np. ``MN``).
    """
    earlier = _mentions(before, target, known)
    if not earlier or not all(own and _is_address(before, position) for position, own in (earlier[0], earlier[-1])):
        return ""
    foreign = [position for position, own in _mentions(text, target, known) if not own]
    foreign.extend(match.start() for match in _OTHER_ADDRESS.finditer(text))
    if not foreign:
        return text
    first = min(foreign)
    starts = [match.start() for match in _ITEM_START.finditer(text, 0, first + 1) if match.start() <= first]
    # Znacznik tuż przed obcym adresem należy do jego pozycji; bez granicy odrzucany jest cały ciąg.
    return text[: max(starts) + (text[max(starts)] in ";.:")].rstrip() if starts else ""
