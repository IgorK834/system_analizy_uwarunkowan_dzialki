"""Tabele parametrów stref („karty terenu”) w PDF z warstwą tekstu (MP-12, decyzja właściciela pkt 29).

Tekst strony spłaszcza tabelę: wiersz ``1MN | 12 | 30 | 0,8`` traci nagłówki kolumn, więc silnik ilości nie wie,
która liczba jest wysokością, a która udziałem zabudowy. Ten moduł czyta tabele z ``pdfplumber`` (lista wierszy
komórek) i rozpoznaje dwa układy macierzowe:

* ``zone_rows`` — wiersz = strefa (kolumna symboli), kolumna = parametr (nagłówek z rzeczownikiem parametru);
* ``zone_columns`` — kolumna = strefa (symbole w wierszu nagłówka), wiersz = parametr (pierwsza kolumna).

Tabele dwukolumnowe „parametr | wartość” zostają przy dotychczasowej ścieżce (wiersz tabeli jako segment tekstu —
para jest wtedy ciągła w tekście). Obsługa: komórki scalone (``None`` z ``pdfplumber``: w kolumnie/wierszu symboli
— wartość z góry/z lewej, w nagłówku — z lewej), tabela łamana między stronami (ta sama liczba kolumn na początku
następnej strony; powtórzony nagłówek jest pomijany). Tabele w skanach nie są czytane (pkt 28–29: skany → przegląd).

Czysta logika: wejście to ``(strona, wiersze)``, wyjście to komórki z nagłówkiem, etykietą strefy i współrzędnymi
(strona, tabela, wiersz, kolumna). Wartości z komórek wyznacza silnik ilości na zdaniu „<nagłówek>: <komórka>”,
a dowodem jest dosłowny tekst komórki i nagłówka.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from app.shared.zone_symbol import same_case_if_required, same_zone_symbol

TABLES_VERSION: Final[str] = "parameter-tables/1"
Layout = Literal["zone_rows", "zone_columns"]

_SPACES = re.compile(r"\s+")
# Symbol strefy w komórce: krótki token z literą (np. 1MN, MW/U.4, 12KDD, U-1); bez spacji wewnątrz.
_SYMBOL_CELL = re.compile(r"^(?=[^\s]*[A-ZĄĆĘŁŃÓŚŹŻ])[0-9A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż./\-_]{1,16}$")
_UNIT_IN_HEADER = re.compile(r"[\[(]\s*(m2|m²|m|%|°|stopni\w*)\s*[\])]|\bw\s+(m|%|metrach|procentach)\b", re.IGNORECASE)
_UNIT_WORDS: Final[dict[str, str]] = {"metrach": "m", "procentach": "%", "m²": "m2", "stopni": "°"}
_MIN_SYMBOL_SHARE: Final[float] = 0.6


@dataclass(frozen=True)
class StitchedTable:
    """Tabela po sklejeniu stron: ``pages[i]`` to strona wiersza ``rows[i]``; ``number`` liczy tabele od 1."""

    number: int
    rows: tuple[tuple[str, ...], ...]
    pages: tuple[int, ...]
    continued: bool


@dataclass(frozen=True)
class TableCell:
    zone_label: str
    header: str
    cell: str
    unit_hint: str | None
    page_number: int
    table_number: int
    row: int
    column: int
    layout: Layout

    def sentence(self) -> str:
        """Zdanie dla silnika ilości: nagłówek (bez jednostki w nawiasie) + komórka + jednostka z nagłówka."""
        header = _clean(_UNIT_IN_HEADER.sub(" ", self.header))
        value = self.cell
        if self.unit_hint and not re.search(r"(m2|m²|m\b|%|°)", value):
            value = f"{value} {self.unit_hint}"
        return f"{header}: {value}"


def _clean(text: str | None) -> str:
    return _SPACES.sub(" ", text or "").strip()


def _width(rows: Sequence[Sequence[str | None]]) -> int:
    return max((len(row) for row in rows), default=0)


def _normalized(rows: Sequence[Sequence[str | None]]) -> list[list[str | None]]:
    width = _width(rows)
    return [[_clean(cell) if cell is not None else None for cell in row] + [None] * (width - len(row)) for row in rows]


def stitch_tables(tables: Sequence[tuple[int, Sequence[Sequence[str | None]]]]) -> list[StitchedTable]:
    """Skleja tabelę z początku strony ``p+1`` z ostatnią tabelą strony ``p`` przy tej samej liczbie kolumn (≥ 3)."""
    result: list[StitchedTable] = []
    last_on_page: dict[int, int] = {}
    first_on_page: set[int] = set()
    for page, raw_rows in tables:
        rows = _normalized(raw_rows)
        if not rows:
            continue
        is_first = page not in first_on_page
        first_on_page.add(page)
        previous_index = last_on_page.get(page - 1)
        if is_first and previous_index is not None:
            previous = result[previous_index]
            if len(previous.rows[0]) == len(rows[0]) >= 3:
                body = rows[1:] if [c or "" for c in rows[0]] == list(previous.rows[0]) else rows
                merged = previous.rows + tuple(tuple(c or "" for c in row) for row in body)
                result[previous_index] = StitchedTable(
                    previous.number, merged, previous.pages + (page,) * len(body), True
                )
                last_on_page[page] = previous_index
                continue
        filled = _fill_merged(rows)
        result.append(StitchedTable(len(result) + 1, filled, (page,) * len(filled), False))
        last_on_page[page] = len(result) - 1
    return result


def _fill_merged(rows: list[list[str | None]]) -> tuple[tuple[str, ...], ...]:
    """Komórki scalone: nagłówek i pierwsza kolumna dziedziczą z lewej/z góry; pozostałe ``None`` → pusty tekst."""
    out = [list(row) for row in rows]
    if out:
        for column in range(1, len(out[0])):
            if out[0][column] is None:
                out[0][column] = out[0][column - 1]
    for row_index in range(1, len(out)):
        if out[row_index][0] is None:
            out[row_index][0] = out[row_index - 1][0]
    return tuple(tuple(cell or "" for cell in row) for row in out)


def _is_symbol(text: str) -> bool:
    return bool(_SYMBOL_CELL.match(text)) and not text.replace(".", "").replace(",", "").isdigit()


def _symbol_share(cells: Sequence[str]) -> float:
    filled = [cell for cell in cells if cell]
    return sum(1 for cell in filled if _is_symbol(cell)) / len(filled) if filled else 0.0


def unit_hint(header: str) -> str | None:
    match = _UNIT_IN_HEADER.search(header)
    if match is None:
        return None
    unit = (match.group(1) or match.group(2) or "").lower()
    for word, value in _UNIT_WORDS.items():
        if unit.startswith(word):
            return value
    return unit


def classify(table: StitchedTable, is_parameter_header: Callable[[str], bool]) -> Layout | None:
    """Układ macierzowy tabeli albo ``None`` (tabela innego rodzaju — zostaje przy ścieżce tekstowej)."""
    if len(table.rows) < 2 or len(table.rows[0]) < 3:
        return None
    header = table.rows[0]
    body = table.rows[1:]
    first_column = [row[0] for row in body]
    parameter_columns = [column for column in range(1, len(header)) if is_parameter_header(header[column])]
    if parameter_columns and _symbol_share(first_column) >= _MIN_SYMBOL_SHARE:
        return "zone_rows"
    header_symbols = _symbol_share(header[1:])
    parameter_rows = sum(1 for row in body if is_parameter_header(row[0]))
    if header_symbols >= _MIN_SYMBOL_SHARE and parameter_rows >= 1:
        return "zone_columns"
    return None


def cells_for_zone(
    table: StitchedTable, layout: Layout, symbol: str, is_parameter_header: Callable[[str], bool]
) -> list[TableCell]:
    """Niepuste komórki parametrów dla strefy ``symbol`` (dopasowanie po kluczu symbolu, jak w całym parserze)."""
    cells: list[TableCell] = []
    header = table.rows[0]
    if layout == "zone_rows":
        for row_index, row in enumerate(table.rows[1:], start=1):
            if not row[0] or not (same_zone_symbol(row[0], symbol) and same_case_if_required(row[0], symbol)):
                continue
            for column in range(1, len(header)):
                if row[column] and is_parameter_header(header[column]):
                    cells.append(TableCell(row[0], header[column], row[column], unit_hint(header[column]),
                                           table.pages[row_index], table.number, row_index, column, layout))
    else:
        columns = [column for column in range(1, len(header)) if header[column] and same_zone_symbol(header[column], symbol)
                   and same_case_if_required(header[column], symbol)]
        for column in columns:
            for row_index, row in enumerate(table.rows[1:], start=1):
                if row[column] and is_parameter_header(row[0]):
                    cells.append(TableCell(header[column], row[0], row[column], unit_hint(row[0]),
                                           table.pages[row_index], table.number, row_index, column, layout))
    return cells


def matrix_symbols(table: StitchedTable, layout: Layout) -> list[str]:
    """Symbole stref obecne w tabeli macierzowej (do słownika symboli aktu)."""
    if layout == "zone_rows":
        return [row[0] for row in table.rows[1:] if row[0] and _is_symbol(row[0])]
    return [cell for cell in table.rows[0][1:] if cell and _is_symbol(cell)]



def row_spans(page_text: str, rows: Sequence[Sequence[str]]) -> list[tuple[int, int]]:
    """Zakresy wierszy tabeli w spłaszczonym tekście strony (słowa komórek po kolei, rozdzielone białymi znakami).

    Wiersz, którego słowa nie występują w tekście w tej kolejności (np. nagłówek z komórkami zawijanymi w kilka linii),
    jest pomijany — jego wartości tekstowe zostają, jak dotąd. Szukanie idzie od końca poprzedniego dopasowania.
    """
    spans: list[tuple[int, int]] = []
    cursor = 0
    for row in rows:
        words = [word for cell in row for word in _clean(cell).split(" ") if word]
        if not words:
            continue
        pattern = re.compile(r"\s+".join(re.escape(word) for word in words))
        match = pattern.search(page_text, cursor)
        if match is None:
            continue
        spans.append((match.start(), match.end()))
        cursor = match.end()
    return spans


def matrix_row_spans(
    tables: Sequence[StitchedTable], page_texts: Sequence[str]
) -> dict[int, list[tuple[int, int]]]:
    """Zakresy wierszy tabel macierzowych per strona (strony numerowane od 1, jak ``page_number``)."""
    spans: dict[int, list[tuple[int, int]]] = {}
    for table in tables:
        by_page: dict[int, list[tuple[str, ...]]] = {}
        for row, page in zip(table.rows, table.pages):
            by_page.setdefault(page, []).append(row)
        for page, rows in by_page.items():
            if 1 <= page <= len(page_texts):
                header = [table.rows[0]] if rows[0] != table.rows[0] else []
                spans.setdefault(page, []).extend(row_spans(page_texts[page - 1], header + rows))
    return spans
