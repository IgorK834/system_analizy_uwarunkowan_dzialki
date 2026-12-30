"""Kolejność czytania sekcji w trybie ``legacy``. Zdania i symbole napisane na potrzeby testu.

Punkty z następnej strony były czytane bez swojego nagłówka (albo przed nim, bo tekst sklejano w kolejności rankingu
kandydatów), więc strefa dostawała wartości z punktów innej grupy.
"""

from __future__ import annotations

import pytest

from tests.test_mpzp_parser_foreign_values import _values

_HEADER = "Dziennik Urzędowy Województwa Testowego – {0} – Poz. 7\n"

# Nagłówek punktu o grupie 13MN-29MN stoi na końcu strony, jego litery na następnej, razem z punktem o 30MN.
_SPLIT_ITEMS = [
    """§ 17. Dla terenów oznaczonych symbolami 1MN - 30MN ustala się:
1) przeznaczenie: zabudowa mieszkaniowa jednorodzinna;
2) wskaźniki dla terenów oznaczonych symbolami 3MN-5MN:
a) maksymalna powierzchnia zabudowy w stosunku do powierzchni działki: 40%;
""",
    """3) wskaźniki dla terenów oznaczonych symbolami
13MN-29MN:
""",
    _HEADER.format(3) + """a) maksymalna intensywność zabudowy: 0,75,
b) minimalny udział powierzchni biologicznie czynnej: 20%,
c) maksymalna powierzchnia zabudowy w stosunku do powierzchni działki: 70%;
4) wskaźniki dla terenu oznaczonego symbolem
30MN:
a) maksymalna intensywność zabudowy: 2,0,
b) minimalny udział powierzchni biologicznie czynnej: 10%,
c) maksymalna powierzchnia zabudowy w stosunku do powierzchni działki: 80%.
""",
]

# Kandydat z pewniejszym wzorcem (strona 2) był sklejany przed nagłówkiem paragrafu (strona 1).
_RANK_ORDER = [
    """§ 21. Dla terenów oznaczonych symbolami 1MW - 9MW ustala się:
1) wskaźniki dla terenów oznaczonych symbolami
1MW-2MW:
a) maksymalna intensywność zabudowy: 1,35,
""",
    _HEADER.format(2) + """b) maksymalna powierzchnia zabudowy w stosunku do powierzchni działki: 50%,
c) maksymalna wysokość zabudowy: 3 kondygnacje nadziemne;
2) wskaźniki dla terenu oznaczonego symbolem 3MW:
a) maksymalna powierzchnia zabudowy w stosunku do powierzchni działki: 70%,
b) maksymalna wysokość zabudowy: 4 kondygnacje nadziemne.
""",
]

@pytest.mark.parametrize("mode", ["legacy", "blocks"])
@pytest.mark.parametrize(
    ("name", "value"),
    [("max_building_coverage_percent", 80.0), ("max_intensity", 2.0), ("min_biologically_active_percent", 10.0)],
)
def test_items_of_another_group_from_next_page_are_not_taken(mode: str, name: str, value: float) -> None:
    assert _values(_SPLIT_ITEMS, "30MN", name, mode) == {value}


@pytest.mark.parametrize("mode", ["legacy", "blocks"])
@pytest.mark.parametrize(("name", "value"), [("max_building_coverage_percent", 70.0), ("max_storeys", 4.0)])
def test_candidate_ranking_does_not_reorder_the_text(mode: str, name: str, value: float) -> None:
    assert _values(_RANK_ORDER, "3MW", name, mode) == {value}
