"""Słownik symboli aktu i dopasowanie odporne na OCR (MP-04).

Fragmenty pochodzą z realnych dokumentów korpusu rozwojowego (F12 Falenica, F11 Libertów, F10 Pisz,
D06 Stare Miasto, D01 Kraków, Łódź). Testy sprawdzają REGUŁY (jednoznaczność, filtr nie-symboli, zakresy),
a nie wynik na korpusie: korpus jest rozwojowy, akceptacja jest na zbiorze ślepym.
"""

from __future__ import annotations

import pytest

from app.services.mpzp_parser_segment import DocumentSegment, discover_zone_symbols
from app.shared import zone_symbol as zs
from app.shared.zone_symbol import ZoneSymbolDictionary

# Fragmenty F12 (skan symulowany, Tesseract): „A1MN”→„AIMN”, „A1U-O”→„A1U-0”, „§”→„$”.
F12 = (
    "Rozdział 2 Ustalenia szczegółowe dla terenów $16. Dla terenu zabudowy mieszkaniowej jednorodzinnej, "
    "oznaczonego symbolem AIMN, ustala się: |) przeznaczenie terenu: zabudowa mieszkaniowa jednorodzinna; "
    "$17. Dla terenu zabudowy mieszkaniowej jednorodzinnej, oznaczonego symbolem A2MN, ustala się: 1) przeznaczenie "
    "terenu: zabudowa mieszkaniowa jednorodzinna; $18. Dla terenu usług oświaty, oznaczonego symbolem A1U-0, "
    "ustala się: 1) przeznaczenie terenu: usługi oświaty;"
)
# Nie-symbole, które odkrywanie bez podpowiedzi zwracało jako symbole (metrics.json 2026-11-10).
F11_DEFINITION = (
    "2) terenie — należy przez to rozumieć teren o określonym przeznaczeniu, wyznaczony na rysunku planu liniami "
    "rozgraniczającymi i oznaczony symbolem identyfikującym;"
)
F11_ZONE = (
    "1. Dla terenów wyznaczonych liniami rozgraniczającymi oznaczonych na rysunku pianu symbolami MN ustala się :"
)
D06 = "2) Na terenie oznaczonym w załączniku nr 1 i 1b do uchwały symbolem 146 MN ustala się teren zabudowy"
F10 = "W wyznaczonym obszarze 1 PK przewiduje się: 1/ zabudowę"
LEGEND = "oznaczonych na rysunku planu symbolami literowymi i numerami wyróżniającymi go spośród innych terenów;"


def _discover(text: str) -> list[str]:
    return discover_zone_symbols([DocumentSegment("s1", text, 1, None, "paragraph")])


# --- słownik z tekstu --------------------------------------------------------------------------------------------


def test_dictionary_is_built_from_headings_of_the_ocr_text() -> None:
    dictionary = ZoneSymbolDictionary.from_text(F12)
    assert dictionary.symbols == ("AIMN", "A2MN", "A1U-0")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tereny oznaczone symbolami 1KDZ-11KDZ, 1MN", [f"{n}KDZ" for n in range(1, 12)] + ["1MN"]),
        ("na terenach oznaczonych symbolami: od 2.1MN do 2.3MN - jak dla terenów", ["2.1MN", "2.2MN", "2.3MN"]),
        ("dla terenów oznaczonych symbolami terenu: 1MN-U – 3MN-U;", ["1MN-U", "2MN-U", "3MN-U"]),
        ("terenów o symbolach: 1.1U,MN, 1.2U,MN oraz istniejących usług", ["1.1U,MN", "1.2U,MN"]),
        ("Dla terenów oznaczonych na rysunku planu symbolami: 1.10.MW/U, 3.5.MW/U i 6.8.MW/U obowiązują", ["1.10.MW/U", "3.5.MW/U", "6.8.MW/U"]),
        ("oznaczonych symbolami: 1U-P – 3U-\nP;", ["1U-P", "2U-P", "3U-P"]),
        ("tereny nowej zabudowy, oznaczone 1UZ i 2UZ, w szczególności", ["1UZ", "2UZ"]),
        (D06, ["146 MN"]),
        (F10, ["1 PK"]),
    ],
)
def test_dictionary_collects_and_expands_symbol_lists_and_ranges(text: str, expected: list[str]) -> None:
    assert list(ZoneSymbolDictionary.from_text(text).symbols) == expected


@pytest.mark.parametrize("text", [F11_DEFINITION, LEGEND, "oznaczone symbolem UNKNOWN", "terenu OBOWIĄZUJĄCE NA CAŁYM OBSZARZE"])
def test_words_and_placeholders_are_never_symbols(text: str) -> None:
    assert ZoneSymbolDictionary.from_text(text).symbols == ()
    assert _discover(text) == []


@pytest.mark.parametrize(
    "token", ["na", "symbolami", "symbolem", "w", "identyfikującym", "literowym", "UNKNOWN", "NR", "II", "OBOWIĄZUJĄCE", "230", "1go"]
)
def test_the_symbol_shape_filter_rejects_the_former_false_symbols(token: str) -> None:
    assert not zs.is_zone_symbol_token(token)


@pytest.mark.parametrize("token", ["MN", "1MN", "A1U-O", "6.6.MW/U", "230_UMW", "MWi.1", "1.4U,MN", "UW-PP-PS"])
def test_real_symbols_pass_the_shape_filter(token: str) -> None:
    assert zs.is_zone_symbol_token(token)


def test_symbols_of_heritage_objects_are_not_zone_symbols() -> None:
    text = (
        "3) obiekty ujęte w gminnej ewidencji zabytków (oznaczone symbolami E1-E3); 4) obiekt ujęty w gminnej "
        "ewidencji zabytków - kapliczka (oznaczona symbolem E4); § 26. 1. Wyznacza się Teren infrastruktury "
        "technicznej – gazownictwo, oznaczony symbolem G.1, o podstawowym przeznaczeniu"
    )
    assert _discover(text) == ["G.1"]
    assert {"E1", "E4"} <= set(ZoneSymbolDictionary.from_text(text).symbols)  # w słowniku (jednoznaczność), nie w odkrywaniu


def test_a_family_header_is_not_a_zone_when_numbered_zones_exist() -> None:
    legend = "tereny zabudowy mieszkaniowej jednorodzinnej, oznaczone symbolem MN; teren usług sportu, oznaczony symbolem U-S;"
    zones = "Dla terenu zabudowy, oznaczonego symbolem A1MN, ustala się:"
    assert _discover(legend) == ["MN", "U-S"]
    assert _discover(f"{legend} {zones}") == ["U-S", "A1MN"]  # „MN” to hasło rodziny; „U-S” nie ma numerowanego odpowiednika


# --- dopasowanie symbolu z mapy -----------------------------------------------------------------------------------


def test_ocr_confusions_resolve_only_to_the_single_matching_symbol_of_the_document() -> None:
    dictionary = ZoneSymbolDictionary.from_text(F12)
    assert dictionary.lookup("A1MN") == zs.SymbolLookup("ocr", "AIMN")
    assert dictionary.lookup("A1U-O") == zs.SymbolLookup("ocr", "A1U-0")
    assert dictionary.lookup("A2MN") == zs.SymbolLookup("exact", "A2MN")
    assert dictionary.lookup("A9MN").status == "absent"


def test_ocr_confusion_is_unresolved_when_two_document_symbols_match() -> None:
    dictionary = ZoneSymbolDictionary(["AIMN", "AlMN", "A2MN"])  # „I” i „l” jako dwa różne zapisy
    lookup = dictionary.lookup("A1MN")
    assert lookup.status == "ambiguous" and lookup.symbol is None and lookup.candidates == ("AIMN", "AlMN")


def test_an_exact_symbol_is_never_replaced_by_its_ocr_twin() -> None:
    assert ZoneSymbolDictionary(["A1MN", "AIMN"]).lookup("A1MN") == zs.SymbolLookup("exact", "A1MN")


@pytest.mark.parametrize(
    ("document_symbol", "map_symbol"),
    [("A5ZP", "ASZP"), ("1B", "18"), ("A1U-O", "AIU-0"), ("MNl", "MN1")],
)
def test_every_ocr_class_is_supported_in_both_directions(document_symbol: str, map_symbol: str) -> None:
    assert ZoneSymbolDictionary([document_symbol]).lookup(map_symbol).symbol == document_symbol
    assert ZoneSymbolDictionary([map_symbol]).lookup(document_symbol).symbol == map_symbol


def test_ocr_classes_can_be_switched_off_for_text_that_did_not_come_from_ocr() -> None:
    assert ZoneSymbolDictionary.from_text(F12).lookup("A1MN", ocr=False).status == "absent"


def test_there_is_no_fuzzy_matching_outside_the_confusion_classes() -> None:
    dictionary = ZoneSymbolDictionary(["A2MN", "A1U-S", "MN.12"])
    assert dictionary.lookup("A3MN").status == "absent"  # inna cyfra, nie klasa pomyłek
    assert dictionary.lookup("A1U-5").symbol == "A1U-S"  # S/5 to klasa pomyłek
    assert dictionary.lookup("MN.1").status == "absent"  # prefiks nie jest dopasowaniem


def test_spaces_dots_and_slashes_variants_are_normalised_but_must_stay_unique() -> None:
    assert ZoneSymbolDictionary(["6.6MW/U"]).lookup("6.6.MW/U") == zs.SymbolLookup("near", "6.6MW/U")
    assert ZoneSymbolDictionary(["6.6.MW\u2215U"]).lookup("6.6.MW/U").status == "exact"  # ukośnik typograficzny
    assert ZoneSymbolDictionary(["146MN"]).lookup("146 MN") == zs.SymbolLookup("exact", "146MN")
    assert ZoneSymbolDictionary(["MN.1", "MN1"]).lookup("MN 1") == zs.SymbolLookup("exact", "MN1")
    assert ZoneSymbolDictionary(["MN.1", "MN1"]).lookup("M.N.1").status == "ambiguous"


def test_case_decides_between_families_that_differ_only_by_case() -> None:
    """ADR-021: plan może mieć rodziny ``MNu`` i ``MNU``; wielkość liter ich nie zlewa."""
    both = ZoneSymbolDictionary(["MNu.1", "MNU.1"])
    assert both.lookup("MNu.1") == zs.SymbolLookup("exact", "MNu.1")
    assert both.lookup("MNU.1") == zs.SymbolLookup("exact", "MNU.1")
    assert both.lookup("Mnu.1").status == "ambiguous"
    assert ZoneSymbolDictionary(["MNU.1"]).lookup("MNu.1") == zs.SymbolLookup("exact", "MNU.1")  # jedyna rodzina


def test_ocr_pattern_and_dictionary_share_the_same_confusion_classes() -> None:
    assert zs.OCR_CONFUSION_CLASSES == ("1Il", "0Oo", "5S", "8B")
    assert zs.find_zone_symbol_mentions("symbolem AIMN,", "A1MN", ocr_tolerant=True)
    assert zs.find_zone_symbol_mentions("symbolem A1U-0,", "A1U-O", ocr_tolerant=True)
    assert zs.find_zone_symbol_mentions("symbolem ASMN,", "A5MN", ocr_tolerant=True)
    assert not zs.find_zone_symbol_mentions("symbolem AIMN,", "A1MN")


def test_range_expansion_is_conservative() -> None:
    assert zs.expand_symbol_range("1KDZ", "3KDZ") == ["1KDZ", "2KDZ", "3KDZ"]
    assert zs.expand_symbol_range("1", "3MWU") == ["1MWU", "2MWU", "3MWU"]
    assert zs.expand_symbol_range("1MN", "3KDZ") is None and zs.expand_symbol_range("3MN", "1MN") is None
    assert zs.expand_symbol_range("1", "3") is None and zs.expand_symbol_range("1MN", "900MN") is None
