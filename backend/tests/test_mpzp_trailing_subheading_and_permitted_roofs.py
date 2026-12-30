"""Śródtytuł „Dla terenów X” na końcu § i przymiotniki dachu po czasowniku dopuszczającym. Zdania wymyślone."""

import pytest

from app.modules.planning.domain.descriptive_engine import find_roof_geometries
from app.modules.planning.domain.reference_mentions import mention_role
from app.services.mpzp_parser_segment import DocumentSegment, without_reference_sections

_ABOVE = "§ 3. Dla terenu QA.1 ustala się:\n1) maksymalną wysokość zabudowy: 19 m."


@pytest.mark.parametrize(
    ("heading", "symbol"),
    [("Dla terenów K", "K"), ("Dla terenów QB", "QB"), ("Dla terenów QB, QC/K i K", "QC/K"),
     ("Dla terenu QB.1-QB.4", "QB.1")],
)
def test_trailing_subheading_does_not_address_the_text_above(heading: str, symbol: str) -> None:
    assert mention_role(f"{_ABOVE}\n{heading}", symbol) == "reference"


@pytest.mark.parametrize(
    "text",
    [
        # Strefa zaadresowana także gdzie indziej w tym samym §.
        "§ 3. Na terenie QB dopuszcza się garaże.\nDla terenów QB",
        # Po śródtytule biegnie przepis.
        f"{_ABOVE}\nDla terenów QB ustala się wysokość 7 m.",
        # Zdanie złamane w wierszu, nie śródtytuł.
        "§ 3. Ustalenia z ust. 1 stosuje się także\nDla terenu QB",
    ],
)
def test_zone_addressed_otherwise_keeps_the_paragraph(text: str) -> None:
    assert mention_role(text, "QB") == "own"


def test_only_the_paragraph_above_is_dropped() -> None:
    segments = [
        DocumentSegment("a", f"{_ABOVE}\nDla terenów QB", 1, None, "paragraph"),
        DocumentSegment("b", "§ 4. Dla terenu QB ustala się wysokość 7 m.", 1, None, "paragraph"),
    ]
    kept, doubtful = without_reference_sections(segments, "QB")
    assert [segment.segment_id for segment in kept] == ["b"]
    assert not doubtful


def _roofs(text: str) -> list[str]:
    return [finding.value for finding in find_roof_geometries(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("kształt dachów: dopuszcza się dachy płaskie, jednospadowe, dwuspadowe;",
         ["płaski", "jednospadowy", "dwuspadowy"]),
        ("Dopuszcza się stosowanie dachów płaskich i łukowych.", ["płaski", "łukowy"]),
        ("1) nakazuje się dachy strome, mansardowe o kącie do 40°;", ["stromy", "mansardowy"]),
    ],
)
def test_further_adjectives_after_permitting_verb(text: str, expected: list[str]) -> None:
    assert _roofs(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Nie dopuszcza się dachów płaskich, jednospadowych.",
        "Zakazuje się dopuszczania dachów płaskich, jednospadowych.",
        "Zakazuje się:\na) rozbudowy,\nb) której skutkiem dopuszcza się dachy płaskie, jednospadowe.",
        "Dopuszcza się dachy płaskie, jednospadowe są zakazane.",
    ],
)
def test_prohibited_roofs_stay_excluded(text: str) -> None:
    assert "jednospadowy" not in _roofs(text)


def test_adjective_of_another_noun_is_not_a_roof() -> None:
    assert _roofs("Dopuszcza się dachy płaskie, symetryczne podziały elewacji.") == ["płaski"]


def test_arched_roof_is_in_the_vocabulary() -> None:
    assert _roofs("Dachy łukowe.") == ["łukowy"]
