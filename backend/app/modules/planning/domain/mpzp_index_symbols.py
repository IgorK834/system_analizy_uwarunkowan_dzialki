"""Symbole stref przy indeksowaniu całego aktu: odsiew fragmentów symboli złożonych (MP-06, przyrost 2, ADR-037).

Parser w trybie odkrywania (``zone_symbols=[]``) bierze symbole ze słownika symboli aktu (``ZoneSymbolDictionary``). Akt,
który zapisuje symbol złożony ze spacją (``1KD L1/2`` obok ``1KDL1/2``), daje w słowniku także jego kawałki: ``1KD`` i
``L1/2``. Kawałki nie są strefami, a zaśmiecają indeks i kolejkę przeglądu. Filtr działa wyłącznie w warstwie indeksu — nie
zmienia ani słownika, ani parsera (polecenie właściciela).

Reguła: symbol jest pomijany, gdy (1) jest **fragmentem** innego symbolu słownika — symbol ``T`` jest zbudowany z niego i
z drugiego symbolu słownika (``1KDL1/2`` = ``1KD`` + ``L1/2``) — oraz (2) **nie ma własnej sekcji ani jawnego wpisu w liście**
(wprowadzenie „… symbolem X ustala się”, wiersz listy „w terenie X – …”, nagłówek „Teren X”). Warunek (2) chroni prawdziwe
strefy, których symbol akurat składa się z dwóch innych symboli słownika. Symbole podane jawnie (podpowiedź z analizy) są
chronione zawsze: o nich pytała analiza, więc indeks ich nie odcina.

Reguła jest zachowawcza w stronę zachowania symbolu: błędne pominięcie prawdziwej strefy kończy się torem w żądaniu
(``symbol_not_in_index``), a zbędny symbol tylko zajmuje miejsce w kolejce przeglądu.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from app.shared.zone_symbol import ZoneSymbolDictionary, zone_symbol_key, zone_symbol_text_pattern

REASON_FRAGMENT_OF_COMPOUND: Final[str] = "fragment_of_compound_symbol"

_INTRO_KEYWORD: Final[str] = r"(?:symbol\w*|oznaczon\w*|teren\w*|obszar\w*|stref\w*)"
_INTRO_FOLLOW: Final[str] = r"\s*(?:ustala|ustalone|ustalenia|,?\s+dla\s+którego|:)"
_LIST_LEAD: Final[str] = r"(?:\d+\)|[a-ząćęłńóśźż]\)|[–—-])?\s*(?:w|dla|na)\s+(?:terenie|terenach|terenu|terenów|obszarze)\s+"
_HEADING_LEAD: Final[str] = r"(?:§\s*\d+\w*\.\s*)?(?:teren|obszar)\w*\s+"


@dataclass(frozen=True)
class SkippedSymbol:
    symbol: str
    reason: str
    detail: str | None = None

    def as_json(self) -> dict[str, str | None]:
        return {"symbol": self.symbol, "reason": self.reason, "detail": self.detail}


@dataclass(frozen=True)
class IndexSymbolSelection:
    kept: tuple[str, ...]
    skipped: tuple[SkippedSymbol, ...]


def has_own_section(text: str, symbol: str) -> bool:
    """Czy symbol ma własne wprowadzenie, wiersz listy albo nagłówek (a nie tylko wzmiankę w opisie innego terenu)."""
    pattern = zone_symbol_text_pattern(symbol)
    flags = re.IGNORECASE
    return bool(
        re.search(rf"{_INTRO_KEYWORD}\s+(?:[^\n.;:]{{0,40}}?\s)?{pattern}{_INTRO_FOLLOW}", text, flags)
        or re.search(rf"(?m)^\s*{_LIST_LEAD}(?:[^\n–—:]{{0,60}}?[,\s])?{pattern}\s*[–—:-]", text, flags)
        or re.search(rf"(?m)^\s*{_HEADING_LEAD}{pattern}", text, flags)
    )


def compound_parent(symbol: str, known_keys: dict[str, str]) -> str | None:
    """Symbol słownika, którego częścią jest ``symbol`` (złożony z niego i innego symbolu słownika); ``None`` — nie fragment."""
    own = zone_symbol_key(symbol)
    if not own:
        return None
    for key, original in known_keys.items():
        if key == own or len(key) <= len(own):
            continue
        if key.startswith(own) and key[len(own) :] in known_keys:
            return original
        if key.endswith(own) and key[: -len(own)] in known_keys:
            return original
    return None


def select_index_symbols(text: str, symbols: Sequence[str], *, protected: Iterable[str] = ()) -> IndexSymbolSelection:
    """Dzieli symbole odkryte w akcie na zachowane i pominięte (z powodem); kolejność zachowanych jak w ``symbols``."""
    dictionary = ZoneSymbolDictionary.from_text(text)
    known: dict[str, str] = {}
    for symbol in (*symbols, *dictionary.zone_symbols):
        known.setdefault(zone_symbol_key(symbol), symbol)
    protected_keys = {zone_symbol_key(symbol) for symbol in protected}
    kept: list[str] = []
    skipped: list[SkippedSymbol] = []
    for symbol in symbols:
        if zone_symbol_key(symbol) in protected_keys:
            kept.append(symbol)
            continue
        parent = compound_parent(symbol, known)
        if parent is not None and not has_own_section(text, symbol):
            skipped.append(SkippedSymbol(symbol, REASON_FRAGMENT_OF_COMPOUND, parent))
            continue
        kept.append(symbol)
    return IndexSymbolSelection(tuple(kept), tuple(skipped))


__all__ = [
    "REASON_FRAGMENT_OF_COMPOUND",
    "IndexSymbolSelection",
    "SkippedSymbol",
    "compound_parent",
    "has_own_section",
    "select_index_symbols",
]
