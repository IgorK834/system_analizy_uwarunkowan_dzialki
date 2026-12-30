"""Rodzaj dachu w podpunktach pod nagłówkiem o dachu (``descriptive/7``) — tekst syntetyczny."""

from __future__ import annotations

import asyncio

import pytest

from app.modules.planning.domain import descriptive_engine as engine
from app.services.mpzp_parser_descriptive import describe_text, extract_descriptive_parameters
from app.services.mpzp_parser_segment import DocumentSegment, ZoneSectionCandidate, ZoneSectionResult
from scripts.evaluate_mpzp_parser import run_parser


def _roofs(text: str, symbol: str | None = None) -> list[str]:
    return [finding.value for finding in engine.find_roof_geometries(text, symbol)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("dach: a) płaski, b) dwuspadowy o kącie nachylenia 30-45°;", ["płaski", "dwuspadowy"]),
        ("c) geometria dachu:\n1) płaski,\n2) jednospadowy;", ["płaski", "jednospadowy"]),
        ("forma dachu: - płaski", ["płaski"]),
        ("forma dachu:\n- płaskie,\n- strome o kącie do 45°;", ["płaski", "stromy"]),
        ("geometria dachów: płaskie; jedno -, dwu- lub wielospadowe, o pochyleniu do 45°.",
         ["płaski", "dwuspadowy_lub_wielospadowy", "jednospadowy"]),
        ("1) nakaz kształtowania dachów jako:\na) spadzistych: dwuspadowych / wielospadowych,\nb) płaskich,\n"
         "c) zgodnie z wytycznymi;", ["dwuspadowy", "wielospadowy", "płaski"]),
        ("geometria dachów:\na) dla budynków o funkcji podstawowej – płaskie lub dwu - wielospadowe;",
         ["płaski", "dwuspadowy_lub_wielospadowy"]),
        ("f) geometria dachu:\n᠆ dachy łukowe,\n᠆ dachy dwuspadowe i wielospadowe o kącie nachylenia do 45;",
         ["łukowy", "dwuspadowy", "wielospadowy"]),
        ("dach dla garaży:\na) płaski;", ["płaski"]),
        ("geometria dachu:\nDziennik Urzędowy Województwa – 9 – Poz. 1\n- płaski,\n12\n- jednospadowy;",
         ["płaski", "jednospadowy"]),
    ],
)
def test_reads_roof_shape_under_heading(text: str, expected: list[str]) -> None:
    assert sorted(_roofs(text)) == sorted(expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Następne pozycje o czymś innym i pozycje nadrzędnej listy.
        ("dach: a) płaski, b) elewacje: płaskie panele;", ["płaski"]),
        ("geometria dachu:\n- płaski;\n- płaskie okładziny elewacji;", ["płaski"]),
        ("a) dach:\n- płaski;\nb) płaska elewacja;\n- jednospadowy;", ["płaski"]),
        ("c) dach: - płaski; d) strome skarpy;", ["płaski"]),
        ("1) forma dachu: a) płaski;\n2) dwuspadowy;", ["płaski"]),
        ("forma dachu:\n- płaski,\n§ 5. Dla terenu:\n- jednospadowy;", ["płaski"]),
        # Inny przedmiot.
        ("kolor dachu: a) płaski;", []),
        ("pokrycie dachu: - płaska dachówka;", []),
        ("rodzaj materiału pokrycia dachów: płaskie;", []),
        ("dachy lukarn: płaskie;", []),
        ("dach: a) w kolorze czerwonym, b) płaskie dachówki;", []),
        ("geometria dachu: a) płaskorzeźby;", []),
        # Przeczenia.
        ("wysokość dla dachów:\na) płaskich – 9 m;", []),
        ("maksymalna wysokość przy dachach:\na) płaskich;", []),
        ("dach: a) płaski – zakaz;", []),
        ("dach: nie dopuszcza się płaskich;", []),
        ("forma dachu:\nb) płaskie zadaszenia;", []),
        ("zakaz stosowania dachów:\n- płaskich;", []),
        ("ustala się zakaz:\na) stosowania w zabudowie dachów: płaskich;", []),
        ("forma dachu: a) płaski - z wyłączeniem budynków;", []),
        ("forma dachu: a) płaski, za wyjątkiem garaży, b) dwuspadowy;", ["dwuspadowy"]),
    ],
)
def test_does_not_read_foreign_or_negated_items(text: str, expected: list[str]) -> None:
    assert _roofs(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "geometria dachu:\na) dla terenu 2MN: płaski,\nb) dla terenu 1MN: jednospadowy;",
        "geometria dachu:\na) dla 2MN – płaski,\nb) dla 1MN – jednospadowy;",
        "geometria dachu:\n- 2MN: płaski,\n- 1MN: jednospadowy;",
        "geometria dachu:\na) dla terenów 2MN, 3MN: płaski,\nb) dla terenu 1MN: jednospadowy;",
        "geometria dachu:\na) płaski dla terenu 2MN,\nb) jednospadowy dla terenu 1MN;",
        "geometria dachu:\na) w terenie 2MN: płaski,\nb) dla 1MN i 3MN: jednospadowy;",
        "1. Dla terenu 2MN ustala się:\n1) geometria dachu: a) płaski;\n2. Dla terenu 1MN ustala się:\n"
        "1) geometria dachu: a) jednospadowy;",
    ],
)
def test_sub_items_of_other_zones_are_dropped(text: str) -> None:
    assert _roofs(text, "1MN") == ["jednospadowy"]


def test_quote_shows_heading_and_addressee() -> None:
    text = "§ 3. geometria dachu:\na) dla budynków gospodarczych: płaski;"
    [roof] = [p for p in describe_text(text, "1MN") if p.name == "roof_geometry"]
    assert "geometria dachu" in roof.quote and "gospodarczych: płaski" in roof.quote
    assert text[roof.start : roof.end] == "płaski"


def test_reads_through_both_parser_entries_after_a_page_break() -> None:
    text = "§ 1. Dla terenu 1MN ustala się:\n1) geometria dachu:\na) płaskie,\nStrona 4\nb) jednospadowe;"
    values = [p.value for p in describe_text(text, "1MN") if p.name == "roof_geometry"]
    assert values == ["płaski", "jednospadowy"]


def test_legacy_fragment_naming_the_zone_only_as_access_road_gives_no_listed_values() -> None:
    foreign = DocumentSegment(
        segment_id="a", page_number=1, heading=None, source="paragraph",
        text="4) obsługa terenu z dróg 1KDD;\nf) ukształtowanie połaci dachowych:\n- budynków: dwuspadowe;",
    )
    own = DocumentSegment("b", "§ 27. Dla terenu 1KDD: droga.", 2, None, "paragraph")
    candidates = [ZoneSectionCandidate("1KDD", s.segment_id, s.text, s.page_number, 0.4, "x") for s in (foreign, own)]
    params = extract_descriptive_parameters("1KDD", ZoneSectionResult("1KDD", candidates=candidates), [foreign, own])
    assert [p for p in params if p.name == "roof_geometry"] == []


@pytest.mark.parametrize("mode", ["legacy", "blocks"])
def test_parser_reads_sub_items_in_both_modes(mode: str) -> None:
    text = (
        "§ 1. Dla terenu oznaczonego symbolem 1MN ustala się:\n1) geometria dachu:\n"
        "a) płaski,\nb) dwuspadowy o kącie nachylenia 30-45°;\n2) elewacje: jasne tynki."
    )
    loaded = {"pages": [text], "source": {}, "tables": [], "page_numbers": [1]}
    result = asyncio.run(run_parser(loaded, ["1MN"], mode))
    values = [p.normalized_value for p in result.zones[0].parameters if p.name == "roof_geometry"]
    assert values == ["płaski", "dwuspadowy"]


@pytest.mark.parametrize(
    "text",
    [
        "zakaz dachów płaskich;",
        "zakaz stosowania dachów płaskich;",
        "zakaz realizacji dachów płaskich;",
        "zakaz lokalizacji dachów płaskich;",
        "zakaz budynków z dachami płaskimi;",
        "zakazuje się dachów płaskich;",
        "nie dopuszcza się dachów płaskich;",
        "nie dopuszcza się stosowania na budynkach mieszkalnych dachów płaskich;",
        "wyklucza się dachy płaskie;",
        "wyklucza się w budynkach mieszkalnych dachy płaskie;",
        "dachy płaskie są zakazane;",
        "dachy o dowolnej formie z wyłączeniem dachów płaskich;",
        "forma dowolna, z wyjątkiem dachów płaskich;",
        "dopuszcza się formy inne niż dachy płaskie;",
        "zakaz stosowania dachów mansardowych, dachów płaskich;",
        "1) zakazuje się:\na) lokalizacji reklam,\nb) stosowania dachów płaskich;",
        "1) ustala się zakaz:\n- dachów płaskich;",
        "Zakazuje się:\n1) stosowania dachów płaskich;",
        "zakaz stosowania\ndachów płaskich;",
        "zakaz stosowania blachy i dachów płaskich;",
        "zakaz lokalizacji, z zastrzeżeniem pkt 2, dachów płaskich;",
        "zakaz stosowania dachów dwuspadowych, mansardowych, dachów płaskich;",
        "dachów płaskich nie dopuszcza się;",
    ],
)
def test_prohibited_shape_is_not_returned(text: str) -> None:
    assert "płaski" not in _roofs(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("zakaz lokalizacji reklam; dachy płaskie;", ["płaski"]),
        ("zakaz lokalizacji reklam, dachy płaskie;", ["płaski"]),
        ("zakaz lukarn oraz dachy płaskie;", ["płaski"]),
        ("dachy dwuspadowe, zakaz dachów płaskich;", ["dwuspadowy"]),
        ("zakaz dachów płaskich, dachy dwuspadowe;", ["dwuspadowy"]),
        ("dachy płaskie z zakazem stosowania blachy;", ["płaski"]),
        ("dopuszcza się dachy płaskie, zakaz lukarn;", ["płaski"]),
        ("zakaz dachów płaskich, z wyjątkiem garaży;", ["płaski"]),
        ("zakaz lokalizacji anten na dachach płaskich;", ["płaski"]),
        ("zakaz lokalizacji reklam na budynkach z dachami płaskimi;", ["płaski"]),
        ("zakaz dachów innych niż dachy płaskie;", ["płaski"]),
        ("dachy płaskie, za wyjątkiem garaży;", ["płaski"]),
        ("zakaz zabudowy pierzejowej, przy czym dopuszcza się stosowanie dachów płaskich;", ["płaski"]),
        ("nie ustala się zakazu dachów płaskich;", ["płaski"]),
        ("zakaz nie dotyczy dachów płaskich;", ["płaski"]),
        ("zakaz dachów płaskich nie dotyczy garaży;", ["płaski"]),
        ("zakaz stosowania na dachach płaskich blachy;", ["płaski"]),
        ("1) zakaz:\na) reklam;\n2) geometria: dachy płaskie;", ["płaski"]),
    ],
)
def test_allowed_shape_is_kept(text: str, expected: list[str]) -> None:
    assert _roofs(text) == expected


@pytest.mark.parametrize("text", ["nie dopuszcza się dachów innych niż płaskie;", "zakaz dachów innych niż płaskie;"])
def test_double_negation_never_turns_into_the_opposite(text: str) -> None:
    assert _roofs(text) in ([], ["płaski"])


def test_exception_needs_review_and_prohibition_stays_visible() -> None:
    params = describe_text("zakaz dachów płaskich, z wyjątkiem garaży;", "1MN")
    [roof] = [p for p in params if p.name == "roof_geometry"]
    assert roof.manual_review_required
    assert [p.value for p in params if p.name == "prohibition"] == ["zakaz dachów płaskich"]
