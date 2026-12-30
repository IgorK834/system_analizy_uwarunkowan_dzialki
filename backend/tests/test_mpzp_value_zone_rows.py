"""Wiersze „wartość → lista stref” w przepisach ogólnych w trybie ``v3`` (zdania i symbole wymyślone)."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.source import SourceMetadata
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser import parse_mpzp_document
from tests.test_mpzp_parser_foreign_values import _extraction

HEAD = "§ 4. Zasady podziału nieruchomości:\nb) minimalna powierzchnia działki:\n"
ROWS = (
    "᠆ 25 m2 dla terenów oznaczonych symbolami 1ZK-3ZK, 2QE, Q,\n"
    "᠆ 650 m2 dla terenów oznaczonych symbolami 41RQ-44RQ, 71RQa, 1VV-\n4VV,\nJ,\n"
    "c) kąt położenia granic działek: od 60° do 90°;\n"
)


def _zones(text: str, symbols: list[str]) -> dict[str, list[tuple]]:
    blob = DocumentBlob(
        content=b"%PDF-fixture", media_type="application/pdf", filename="x.pdf",
        source_metadata=SourceMetadata(
            source_name="MPZP_BIP", source_url="https://bip.example.test/x.pdf", confidence=0.9,
            manual_review_required=False,
        ),
    )
    with patch("app.services.mpzp_parser.extract_document_text", AsyncMock(return_value=_extraction([text]))):
        result = asyncio.run(parse_mpzp_document(blob, symbols, scope_mode="blocks"))
    return {
        zone.zone_symbol: [
            (p.normalized_value, p.scope_kind, p.manual_review_required)
            for p in zone.parameters
            if p.name in {"min_plot_area_m2", "max_building_height_m"}
        ]
        for zone in result.zones
    }


def _from_rows(values: list[tuple]) -> tuple:
    """Wartość z wiersza listy. Strefa bez własnej sekcji ma obok niej także blok ``fallback`` z tą samą liczbą."""
    assert {value for value, _kind, _manual in values} == {values[0][0]}
    assert all(manual for _value, _kind, manual in values)
    assert [kind for _value, kind, _manual in values].count("general_clause") == 1
    return values[0][0]


def test_each_named_zone_gets_the_value_of_its_row() -> None:
    zones = _zones(HEAD + ROWS, ["2ZK", "2QE", "Q", "43RQ", "71RQa", "3VV", "J"])
    for symbol in ("2ZK", "2QE", "Q"):
        assert _from_rows(zones[symbol]) == 25.0
    for symbol in ("43RQ", "71RQa", "3VV", "J"):
        assert _from_rows(zones[symbol]) == 650.0


def test_zone_the_lists_do_not_name_gets_nothing() -> None:
    zones = _zones(HEAD + ROWS, ["4ZK", "45RQ", "72RQa", "1QE"])
    assert all(values == [] for values in zones.values())


def test_value_first_height_list() -> None:
    text = (
        "§ 9. 1. Wyznacza się tereny komunikacji.\n8. Ustala się maksymalną wysokość zabudowy:\n"
        "1) 11 m w terenach KQ.1, KQ.2, KVV.1-KVV.3;\n2) 4 m w terenach KXQ.1-KXQ.3.\n"
    )
    zones = _zones(text, ["KQ.2", "KVV.2", "KXQ.3"])
    assert _from_rows(zones["KQ.2"]) == _from_rows(zones["KVV.2"]) == 11.0
    assert _from_rows(zones["KXQ.3"]) == 4.0


@pytest.mark.parametrize(
    "text",
    [
        # Wiersz z dopiskiem po liście: adres może być warunkiem, więc nie jest czytany jako lista.
        HEAD + "᠆ 25 m2 dla terenów oznaczonych symbolami 1ZK, 2ZK w sąsiedztwie dróg;\n",
        # Nagłówek o strefach z rysunku.
        "1) w strefie ochronnej minimalna powierzchnia działki:\n᠆ 25 m2 dla terenów oznaczonych symbolami 1ZK, 2ZK;\n",
        # Nagłówek z własną liczbą.
        "a) minimalna powierzchnia działki 90 m2, a ponadto:\n᠆ 25 m2 dla terenów oznaczonych symbolami 1ZK, 2ZK;\n",
    ],
)
def test_doubtful_rows_give_no_general_clause_value(text: str) -> None:
    zones = _zones(text, ["2ZK"])
    assert all(kind != "general_clause" or value != 25.0 for value, kind, _manual in zones["2ZK"])
