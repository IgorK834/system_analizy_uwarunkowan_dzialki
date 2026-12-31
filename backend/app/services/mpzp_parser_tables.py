"""Wartości parametrów z tabel macierzowych w trybie blokowym (MP-12, ``app/modules/planning/domain/parameter_tables.py``).

Zasady:

* tylko PDF z warstwą tekstu (``extraction_method == "pdf_text"``) — tabele w skanach idą do przeglądu (pkt 28–29);
* spłaszczony tekst tabeli macierzowej to nie proza: wartości liczbowe toru tekstowego, których zakres znaków leży w
  wierszu takiej tabeli (``matrix_row_spans``), są usuwane **we wszystkich strefach** (liczba z kolumny „wysokość”
  czytana jako intensywność, wiersz strefy 1U w wyniku strefy 1MN) — kod ``MPZP_TABLE_TEXT_VALUES_REPLACED``;
* poza tym tabela **uzupełnia** wynik tekstowy: wartość z komórki trafia do strefy tylko dla parametru, którego tor
  tekstowy (po usunięciu wartości z wierszy tabeli) nie znalazł w tej strefie;
* każda wartość z tabeli ma ``manual_review_required = True`` do czasu pomiaru na tabelach zbioru ślepego
  (kryterium MP-12: dokładność ≥ 0,95, 0 pomyłek stref) — wtedy decyzja o zdjęciu flagi;
* dowód: ``source_text`` = „<nagłówek> | <etykieta strefy> | <komórka>” (wszystkie trzy człony są dosłownym tekstem
  komórek), ``raw_value`` = tekst komórki, ``extraction_strategy = "table_matrix"``, flaga ``table_cell``, a
  ``block_id``/``segment_id`` = ``table:<nr>:r<wiersz>:c<kolumna>``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from app.modules.planning.domain.parameter_tables import (
    StitchedTable,
    cells_for_zone,
    classify,
    matrix_row_spans,
    stitch_tables,
)
from app.modules.planning.domain.quantity_engine import find_nouns, mask_text
from app.modules.planning.domain.quantity_lexicon import FAMILY_IGNORE
from app.schemas.mpzp import MpzpParameter, MpzpZoneResult
from app.services.mpzp_parser_numeric import extract_numeric_matches

TABLE_STRATEGY: Final[str] = "table_matrix"
TABLE_FLAG: Final[str] = "table_cell"
_TABLE_CONFIDENCE: Final[float] = 0.7
_TABLE_SCOPE_STRATEGY: Final[int] = 6  # układ 6 zakresu strefy (ADR-021): tabela


def is_parameter_header(text: str) -> bool:
    """Nagłówek kolumny/wiersza nazywa parametr katalogu (rzeczownik rodziny parametru z leksykonu)."""
    if not text:
        return False
    masked = mask_text(text)
    return any(hit.family != FAMILY_IGNORE for hit in find_nouns(masked, 0, len(masked)))


def matrix_tables(tables: Sequence[tuple[int, Sequence[Sequence[str | None]]]]) -> list[tuple[StitchedTable, str]]:
    found: list[tuple[StitchedTable, str]] = []
    for table in stitch_tables(tables):
        layout = classify(table, is_parameter_header)
        if layout is not None:
            found.append((table, layout))
    return found


def table_parameters(
    symbol: str, tables: Sequence[tuple[StitchedTable, str]], parser_version: str | None = None
) -> list[MpzpParameter]:
    found: list[MpzpParameter] = []
    for table, layout in tables:
        for cell in cells_for_zone(table, layout, symbol, is_parameter_header):  # type: ignore[arg-type]
            sentence = cell.sentence()
            for name, unit, matches in extract_numeric_matches(sentence, None):
                for match in matches:
                    block_id = f"table:{cell.table_number}:r{cell.row}:c{cell.column}"
                    found.append(
                        MpzpParameter(
                            name=name,
                            normalized_value=match.normalized_value,
                            unit=match.unit or unit,
                            raw_value=cell.cell,
                            source_text=f"{cell.header} | {cell.zone_label} | {cell.cell}",
                            page_number=cell.page_number,
                            confidence=_TABLE_CONFIDENCE,
                            manual_review_required=True,
                            segment_id=block_id,
                            block_id=block_id,
                            scope_kind="zone_section",
                            scope_confidence=0.9,
                            scope_strategy=_TABLE_SCOPE_STRATEGY,
                            extraction_strategy=TABLE_STRATEGY,
                            normalization_flags=[*match.flags, TABLE_FLAG],
                            parser_version=parser_version,
                        )
                    )
    return found


def _inside(parameter: MpzpParameter, spans: dict[int, list[tuple[int, int]]]) -> bool:
    if isinstance(parameter.normalized_value, str) or parameter.page_number is None or parameter.char_start is None:
        return False
    end = parameter.char_end if parameter.char_end is not None else parameter.char_start
    return any(start <= parameter.char_start and end <= stop for start, stop in spans.get(parameter.page_number, ()))


def merge_table_values(
    zones: list[MpzpZoneResult],
    tables: Sequence[tuple[int, Sequence[Sequence[str | None]]]],
    *,
    extraction_method: str,
    page_texts: Sequence[str] = (),
    parser_version: str | None = None,
) -> tuple[list[MpzpZoneResult], int]:
    """Zastępuje odczyt tekstowy wierszy tabel macierzowych wartościami z komórek; zwraca też liczbę usuniętych wartości."""
    if extraction_method != "pdf_text" or not tables:
        return zones, 0
    matrices = matrix_tables(tables)
    if not matrices:
        return zones, 0
    spans = matrix_row_spans([table for table, _ in matrices], page_texts)
    merged: list[MpzpZoneResult] = []
    removed = 0
    for zone in zones:
        kept = [parameter for parameter in zone.parameters if not _inside(parameter, spans)]
        removed += len(zone.parameters) - len(kept)
        present = {parameter.name for parameter in kept}
        extra = [p for p in table_parameters(zone.zone_symbol, matrices, parser_version) if p.name not in present]
        changed = extra or len(kept) != len(zone.parameters)
        merged.append(zone.model_copy(update={"parameters": [*kept, *extra]}) if changed else zone)
    return merged, removed
