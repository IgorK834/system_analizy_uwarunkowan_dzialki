"""Kontekst wartości w trybie blokowym: zapisy, które zmieniają znaczenie odczytanej liczby.

Silnik ilości jest wspólny z trybem ``legacy`` i z przepisami ogólnymi planu, więc te reguły stoją w warstwie
blokowej i działają na tekście bloku przed wartością i za nią. Każda reguła jest wąska i wynika z brzmienia zapisu:

- ``w przypadku dachu mansardowego do 60`` — liczba dotyczy tylko nazwanego dachu;
- ``utrzymuje się … istniejących: … jednokondygnacyjnych garaży`` — opis istniejącego obiektu, nie limit strefy;
- ``a) obiekty garażowe: - jednokondygnacyjne`` — kondygnacje obiektu z nagłówka pozycji;
- ``nadbudowy o maksimum 1,0 m`` — przyrost, nie wysokość zabudowy;
- ``dla kondygnacji podziemnych … intensywność 2,0`` — nie intensywność zabudowy strefy;
- ``z tym, że dla istniejącego budynku przy ul. X, maksymalna wysokość … wynosi: 23 m``, ``9 m dla budowli …``,
  ``na działce nr 480/1, dla której ustala się: …`` — wartość dla wskazanego obiektu albo działki;
- ``w odległości 1,5 m od granicy lub bezpośrednio przy granicy`` — dopuszczenie, nie wymagane odsunięcie.

Wartość zostaje z warunkiem; usuwane są tylko przyrost wysokości i kondygnacje istniejących obiektów.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from app.modules.planning.domain.quantity_engine import Qualifier
from app.modules.planning.domain.value_conditions import (
    KIND_BUILDING_TYPE,
    KIND_LOCATION,
    KIND_OTHER,
    KIND_ROOF_TYPE,
    ValueCondition,
    classify_conditions,
)

_LOOKBEHIND: Final[int] = 600
_FLAGS: Final[int] = re.IGNORECASE

# --- dach nazwany tuż przed wartością -------------------------------------------------------------------------
_ROOF_CASE: Final[re.Pattern[str]] = re.compile(r"w\s+przypadku\s+dach\w+[^,;:.\d]{0,60}$", _FLAGS)

# --- kondygnacje ----------------------------------------------------------------------------------------------
_STOREY_ADJECTIVE: Final[re.Pattern[str]] = re.compile(r"kondygnacyjn", _FLAGS)
# Lista istniejących obiektów, które plan utrzymuje (``utrzymuje się lokalizację istniejących: a) …, d) …``),
# albo przymiotnik ``istniejących`` tuż przed liczbą kondygnacji. Średnik i koniec zdania kończą zapis.
_EXISTING_LIST: Final[re.Pattern[str]] = re.compile(
    r"(?:utrzym|zachow)\w+[^;.]{0,80}?istniejąc\w+\s*:(?:(?!;|\.\s+[A-ZĄĆĘŁŃÓŚŹŻ§\d]).)*$", re.DOTALL | _FLAGS
)
_EXISTING_ADJECTIVE: Final[re.Pattern[str]] = re.compile(r"\bistniejąc\w+\s+$", _FLAGS)
# Pozycja z samą liczbą kondygnacji pod nagłówkiem literowym nazywającym obiekty (``a) obiekty garażowe: - …``).
_OBJECT_ITEM_HEAD: Final[re.Pattern[str]] = re.compile(
    r"(?<![\w.])[a-z]\)\s*(?P<head>(?:obiekt|skład|magazyn|wiat|garaż)\w*[^:;.()]{0,100}?)\s*:\s*[-–—᠆]\s*$", _FLAGS
)

# --- przyrost wysokości i kondygnacje podziemne ----------------------------------------------------------------
_HEIGHT_INCREMENT: Final[re.Pattern[str]] = re.compile(
    r"(?:nadbudow|podwyższ|podniesieni|zwiększeni)\w*\s+(?:(?!o\b)[^\W\d]+\s+){0,3}?o\s+"
    r"(?:(?:maksimum|maksymalnie|max\.?|nie\s+więcej\s+niż)\s*)?$",
    _FLAGS,
)
_UNDERGROUND_BEFORE: Final[re.Pattern[str]] = re.compile(
    r"dla\s+(?:kondygnacji|części)\s+podziemn\w+[^;,.]{0,90}$", _FLAGS
)

# --- obiekt, działka albo adres --------------------------------------------------------------------------------
# ``z tym, że dla istniejącego budynku przy ul. X, maksymalna wysokość zabudowy wynosi:`` — człon „dla …” albo
# „w obszarze …” przed rzeczownikiem parametru należy do tej jednej wartości.
_OBJECT_CLAUSE: Final[re.Pattern[str]] = re.compile(
    r"(?:z\s+tym,?\s+że\s*:?|z\s+dopuszczeniem\s+(?:jedynie|wyłącznie)|(?<![\w.])[a-z]\)|;)\s*"
    r"(?P<object>(?:dla|w\s+obszarze)\s+(?:(?!;|z\s+tym|wynosi|(?<![\w.])[a-z]\)).){3,300}?)"
    r",?\s*(?:maksymaln|minimaln)\w+\s+[^;:,.]{3,60}?\s*(?:wynosi|wynoszą)?\s*:?\s*$",
    re.DOTALL | _FLAGS,
)
_OBJECT_NAMED: Final[re.Pattern[str]] = re.compile(
    r"istniejąc|budow|budyn|obiekt|zadasze|ograniczon|przy\s+(?:ul|al|pl)\b|działce", _FLAGS
)
_ZONE_ADDRESS: Final[re.Pattern[str]] = re.compile(r"^(?:dla|w)\s+(?:teren|stref)", _FLAGS)
_OBJECT_AFTER: Final[re.Pattern[str]] = re.compile(
    r"\s*(?P<object>dla\s+(?:[^\W\d]+(?:ego|ej|ych)\s+)?(?:budowli|zadaszeni\w+)(?:(?![,;]|\.(?:\s|$)).){0,80})",
    re.DOTALL | _FLAGS,
)
# Ustalenia dla jednej działki: nagłówek ``na działce nr 480/1, dla której ustala się:`` obejmuje swoje litery.
_PLOT_HEAD: Final[re.Pattern[str]] = re.compile(
    r"na\s+działce\s+(?:nr\.?\s*(?:ew\w*\.?\s*)?|o\s+numerze\s+(?:ewidencyjnym\s+)?)(?P<plot>\d+(?:/\d+)?)\s*,\s*"
    r"dla\s+której\s+ustala\s+się\s*:",
    _FLAGS,
)
_PLOT_ENDS: Final[re.Pattern[str]] = re.compile(r";|§|\n\s*\d+[).]|\.\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])")
_CORNER_SUPERSTRUCTURE: Final[re.Pattern[str]] = re.compile(
    r"nadbudow\w+(?:(?!;|\.\s).){0,100}?narożnik\w*(?:(?!;|\.\s).){0,60}$", re.DOTALL | _FLAGS
)

# --- dopuszczenie przy granicy ----------------------------------------------------------------------------------
_OR_AT_BOUNDARY: Final[re.Pattern[str]] = re.compile(
    r"(?:(?!;|\.\s).){0,60}?\b(?:lub|albo)\s+(?:też\s+)?bezpośrednio\s+(?:przy|w)\s+(?:tej\s+|samej\s+)?granic\w+",
    re.DOTALL | _FLAGS,
)
_AT_BOUNDARY_OR: Final[re.Pattern[str]] = re.compile(
    r"bezpośrednio\s+(?:przy|w)\s+granic\w+(?:(?!;|\.\s).){0,60}?\b(?:lub|albo)\s+$", re.DOTALL | _FLAGS
)

_HEIGHT: Final[str] = "max_building_height_m"
_INTENSITY: Final[frozenset[str]] = frozenset({"max_intensity", "min_intensity"})


@dataclass(frozen=True)
class ValueContext:
    """Rozstrzygnięcie kontekstu jednej wartości; pozycje warunków odnoszą się do tekstu bloku."""

    drop: bool = False
    conditions: tuple[ValueCondition, ...] = ()
    manual_review: bool = False


def _condition(kind: str, label: str, text: str, start: int, end: int) -> ValueCondition:
    quote = " ".join(text[start:end].split()).strip(" ,;:–-")
    return ValueCondition(kind, label or quote.lower(), quote, start, end, "context")


def value_context(text: str, name: str, start: int, end: int, raw_value: str) -> ValueContext:
    """Kontekst wartości liczbowej ``text[start:end]`` parametru ``name``."""
    low = max(0, start - _LOOKBEHIND)
    before = text[low:start]
    if name == _HEIGHT and _HEIGHT_INCREMENT.search(before):
        return ValueContext(drop=True)

    conditions: list[ValueCondition] = []
    manual = False
    if name == "max_storeys" and _STOREY_ADJECTIVE.search(raw_value):
        if _EXISTING_LIST.search(before) or _EXISTING_ADJECTIVE.search(before):
            return ValueContext(drop=True)
        if (head := _OBJECT_ITEM_HEAD.search(before)) is not None:
            conditions.append(
                _condition(KIND_BUILDING_TYPE, "", text, low + head.start("head"), low + head.end("head"))
            )

    if (roof := _ROOF_CASE.search(before)) is not None:
        found = classify_conditions(text, (Qualifier(low + roof.start(), start, "pre"),))
        conditions.extend(c for c in found if c.kind == KIND_ROOF_TYPE)

    if name in _INTENSITY and (underground := _UNDERGROUND_BEFORE.search(before)) is not None:
        conditions.append(
            _condition(KIND_OTHER, "kondygnacje podziemne", text, low + underground.start(), start)
        )

    if (clause := _OBJECT_CLAUSE.search(before)) is not None:
        phrase = " ".join(clause["object"].split())
        if _OBJECT_NAMED.search(phrase) and not _ZONE_ADDRESS.match(phrase):
            kind = KIND_LOCATION if phrase.lower().startswith("w ") else KIND_BUILDING_TYPE
            conditions.append(_condition(kind, "", text, low + clause.start("object"), low + clause.end("object")))

    if (tail := _OBJECT_AFTER.match(text, end)) is not None:
        conditions.append(_condition(KIND_BUILDING_TYPE, "", text, tail.start("object"), tail.end("object")))

    plots = list(_PLOT_HEAD.finditer(before))
    if plots and not _PLOT_ENDS.search(before, plots[-1].end()):
        head = plots[-1]
        conditions.append(
            _condition(KIND_LOCATION, f"działka nr {head['plot']}", text, low + head.start(), low + head.end())
        )

    if name == "setback_m" and (
        (after := _OR_AT_BOUNDARY.match(text, end)) is not None or _AT_BOUNDARY_OR.search(before) is not None
    ):
        stop = after.end() if after is not None else end
        conditions.append(_condition(KIND_OTHER, "dopuszczenie: także bezpośrednio przy granicy", text, start, stop))
        manual = True

    return ValueContext(conditions=tuple(conditions), manual_review=manual)


def roof_scope_condition(text: str, start: int) -> Sequence[ValueCondition]:
    """Geometria dachu opisana przy nadbudowie narożnika dotyczy tylko tej nadbudowy."""
    low = max(0, start - _LOOKBEHIND)
    found = _CORNER_SUPERSTRUCTURE.search(text[low:start])
    if found is None:
        return ()
    return (_condition(KIND_OTHER, "", text, low + found.start(), start),)
