"""Raport PDF: wybór dokumentu MPZP, statusy parametrów i pochodzenie wartości (MP-03, MP-05, MP-06, MP-11).

Stany pochodzą z zamrożonej odpowiedzi ``multizone`` rozszerzonej o pola kontraktu 3.4; raport jest renderowany bez bazy
i sieci. Sformułowania są te same co w interfejsie (``frontend/lib/mpz*.ts``) — pilnuje tego ``test_report_mpzp_texts``.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any

import pytest
from bs4 import BeautifulSoup

from app.modules.reporting.domain import mpzp_texts as mt
from app.schemas.analyze import (
    AnalyzeResponse,
    MpzpChainAct,
    MpzpChainStep,
    MpzpDocumentSelection,
    MpzpIndexRef,
    MpzpParameterStatus,
    MpzpStatedValue,
)
from app.schemas.mpzp import ReferenceHop, ReferenceTrace
from app.services.report import _build_report_context, _html_to_pdf, _render_report_html
from tests.report_map_reference import load_fixture
from tests.test_report_v2 import _squash, _text

NBSP = chr(0xA0)
SHA = "ab" * 32


def _flat(node: Any) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True).replace(NBSP, " "))


def _html(response: AnalyzeResponse) -> str:
    return _render_report_html(_build_report_context(response, None))


def _soup(response: AnalyzeResponse) -> BeautifulSoup:
    return BeautifulSoup(_html(response), "html.parser")


def _index_ref(status: str = "auto", **extra: Any) -> MpzpIndexRef:
    return MpzpIndexRef(
        version_id=12,
        value_id=345,
        read_at=datetime(2026, 11, 3, 10, 30, tzinfo=timezone.utc),
        review_status=status,  # type: ignore[arg-type]
        review_label="",
        document_sha256=SHA,
        **extra,
    )


def _trace(role: str = "value_at_target") -> ReferenceTrace:
    return ReferenceTrace(
        role=role,  # type: ignore[arg-type]
        depth=1,
        hops=[
            ReferenceHop(
                address="§ 11 ust. 2 pkt 8",
                from_quote="wysokość zabudowy zgodnie z § 11 ust. 2 pkt 8",
                from_page=4,
                to_quote="wysokość budynków nie może przekraczać 12 m",
                to_page=None,
            )
        ],
    )


def _with_origin() -> AnalyzeResponse:
    """MN.1: wysokość z indeksu (``needs_review``, niezweryfikowana), intensywność z odwołania, reszta sprawdzona."""
    response, _ = load_fixture("multizone")
    zone = response.mpzp_zones[0]
    parameters = list(zone.parameters)
    for index, parameter in enumerate(parameters):
        if parameter.name == "max_building_height_m":
            parameters[index] = parameter.model_copy(
                update={
                    "index_ref": _index_ref("needs_review", unverified_since=datetime(2026, 11, 20, tzinfo=timezone.utc)),
                }
            )
        elif parameter.name == "max_intensity":
            parameters[index] = parameter.model_copy(update={"via_reference": _trace(), "index_ref": _index_ref("reviewed")})
        elif parameter.name == "min_intensity":
            parameters[index] = parameter.model_copy(update={"index_ref": _index_ref("auto_agreed", review_carried_from=77)})
        elif parameter.name == "max_building_coverage_percent":
            parameters[index] = parameter.model_copy(update={"via_reference": _trace("exception")})
    zones = list(response.mpzp_zones)
    zones[0] = zone.model_copy(update={"parameters": parameters})
    return response.model_copy(update={"mpzp_zones": zones})


def _with_statuses() -> AnalyzeResponse:
    """U.2: brak wartości z powodami z kontraktu — rysunek planu, brak w sekcji, nierozwiązane odwołanie."""
    response, _ = load_fixture("multizone")
    zones = list(response.mpzp_zones)
    statuses = [
        MpzpParameterStatus(
            parameter="min_biologically_active_percent",
            api_field="min_biologically_active_pct",
            status="on_drawing",
            reason_code="ON_DRAWING_REFERENCE",
            reason="Uchwała odsyła do rysunku planu — wartości nie odczytano z tekstu. Sprawdź ją na rysunku planu.",
            basis_quote="zgodnie z rysunkiem planu",
            basis_page_number=7,
            references_followed=True,
        ),
        MpzpParameterStatus(
            parameter="setback_m",
            status="on_drawing",
            reason_code="ON_DRAWING_REFERENCE",
            reason=None,
            basis_quote="linie zabudowy wskazano na rysunku planu",
            basis_page_number=None,
            references_followed=True,
        ),
        MpzpParameterStatus(
            parameter="max_intensity",
            api_field="max_floor_area_ratio",
            status="not_stated_in_text",
            reason_code="NOT_IN_SECTION_OR_REFERENCED_TEXT",
            reason="Sekcji strefy przeczytano w całości.",
            references_followed=True,
        ),
        MpzpParameterStatus(
            parameter="min_intensity",
            api_field="min_floor_area_ratio",
            status="unresolved",
            reason_code="REFERENCE_NOT_RESOLVED",
            reason=None,
            basis_quote="o którym mowa w § 99",
            basis_page_number=3,
        ),
        MpzpParameterStatus(
            parameter="max_building_height_m",
            api_field="max_building_height_m",
            status="stated",
            values=[MpzpStatedValue(value=9.0, unit="m")],
        ),
    ]
    zones[1] = zones[1].model_copy(update={"parameter_statuses": statuses, "contract_version": "1.0"})
    return response.model_copy(update={"mpzp_zones": zones})


def _parameter_cells(soup: BeautifulSoup) -> dict[tuple[str, str], Any]:
    rows = soup.select('tr[data-row="mpzp-parameter"]')
    return {(row.find_all("td")[0].get_text(strip=True), row.find_all("td")[1].get_text(strip=True)): row for row in rows}


def test_index_ref_label_unverified_state_and_footnote_are_printed() -> None:
    soup = _soup(_with_origin())
    rows = _parameter_cells(soup)
    height = _flat(rows[("MN.1", "Maksymalna wysokość zabudowy")])
    assert "wymaga przeglądu" in height and "niezweryfikowana od 20.11.2026" in height
    assert "odczyt automatyczny" not in height
    review = rows[("MN.1", "Maksymalna wysokość zabudowy")].select_one('[data-tag="index-review"]')
    assert review is not None and "tag-review" in review["class"]
    evidence = [_flat(row) for row in soup.select('tr[data-row="mpzp-evidence"]')]
    first = next(text for text in evidence if "Maksymalna wysokość zabudowy" in text)
    assert "wymaga przeglądu; data odczytu dokumentu: 03.11.2026; wersja aktu w indeksie #12, wartość #345" in first
    assert "niezweryfikowana od 20.11.2026 — dokument źródłowy był niedostępny" in first
    assert f"SHA-256 dokumentu: {SHA}" in first
    agreed = next(text for text in evidence if "Minimalny wskaźnik intensywności zabudowy" in text)
    assert "odczyt automatyczny; data odczytu" in agreed and "decyzja przeglądu przeniesiona z wartości #77" in agreed
    reviewed = rows[("MN.1", "Maksymalny wskaźnik intensywności zabudowy")]
    assert "sprawdzone" in _flat(reviewed)
    note = soup.select_one('[data-note="index-review-explanations"]')
    assert note is not None
    text = _flat(note)
    for status in ("needs_review", "reviewed", "auto_agreed"):
        assert mt.REVIEW_EXPLANATIONS[status] in text
    assert mt.REVIEW_EXPLANATIONS["auto"] not in text


def test_value_from_reference_has_mark_and_both_quotes_with_pages() -> None:
    soup = _soup(_with_origin())
    rows = _parameter_cells(soup)
    mark = rows[("MN.1", "Maksymalny wskaźnik intensywności zabudowy")].select_one('[data-tag="via-reference"]')
    assert mark is not None and mark.get_text(strip=True) == "z § 11 ust. 2 pkt 8"
    exception = rows[("MN.1", "Maksymalny udział powierzchni zabudowy")].select_one('[data-tag="via-reference"]')
    assert exception is not None and exception.get_text(strip=True) == "z wyjątku (§ 11 ust. 2 pkt 8)"
    blocks = soup.select('[data-note="via-reference"]')
    assert len(blocks) == 2
    first = _flat(next(block for block in blocks if block["data-reference-role"] == "value_at_target"))
    assert mt.REFERENCE_ROLE_TEXT["value_at_target"] in first
    assert "Miejsce odwołania (str. 4): „wysokość zabudowy zgodnie z § 11 ust. 2 pkt 8”" in first
    assert "Miejsce docelowe § 11 ust. 2 pkt 8 (strona nieustalona): „wysokość budynków nie może przekraczać 12 m”" in first
    second = _flat(next(block for block in blocks if block["data-reference-role"] == "exception"))
    assert mt.REFERENCE_ROLE_TEXT["exception"] in second


def test_value_without_origin_has_no_marks() -> None:
    response, _ = load_fixture("multizone")
    soup = _soup(response)
    assert soup.select('[data-note="mpzp-origin"]') == [] and soup.select('[data-note="via-reference"]') == []
    assert soup.select('[data-note="index-review-explanations"]') == []


def test_on_drawing_and_new_reason_codes_are_printed_under_the_empty_field() -> None:
    soup = _soup(_with_statuses())
    rows = _parameter_cells(soup)
    drawing = rows[("U.2", "Minimalny udział powierzchni biologicznie czynnej")]
    tag = drawing.select_one('[data-status="on_drawing"]')
    assert tag is not None and tag.get_text(strip=True) == "do sprawdzenia na rysunku planu"
    text = _flat(drawing)
    assert "wartości nie odczytano z tekstu uchwały" in text
    assert "cytat odwołania (str. 7): „zgodnie z rysunkiem planu”" in text
    assert "ON_DRAWING_REFERENCE" not in text and "nie określono" not in text
    # Parametr bez pola płaskiego (linia zabudowy) ma własny wiersz z tym samym statusem.
    setback = rows[("U.2", "Nieprzekraczalna linia zabudowy")]
    assert setback.select_one('[data-status="on_drawing"]') is not None
    assert mt.REASON_HINTS["ON_DRAWING_REFERENCE"] in _flat(setback)
    assert "strona nieustalona" in _flat(setback)
    absent = _flat(rows[("U.2", "Maksymalny wskaźnik intensywności zabudowy")])
    assert mt.REASON_HINTS["NOT_IN_SECTION_OR_REFERENCED_TEXT"] in absent
    assert "nie podano w tekście sekcji strefy" in absent and "NOT_IN_SECTION_OR_REFERENCED_TEXT" not in absent
    unresolved = _flat(rows[("U.2", "Minimalny wskaźnik intensywności zabudowy")])
    assert mt.REASON_HINTS["REFERENCE_NOT_RESOLVED"] in unresolved and "nierozstrzygnięte" in unresolved
    assert "cytat odwołania (str. 3): „o którym mowa w § 99”" in unresolved
    # Wartość „stated” nie dostaje wiersza ze statusem ani znacznika.
    assert ("U.2", "Maksymalna wysokość zabudowy") in rows
    assert "do sprawdzenia" not in _flat(rows[("U.2", "Maksymalna wysokość zabudowy")])
    note = soup.select_one('[data-note="mpzp-contract"]')
    assert note is not None and "do sprawdzenia na rysunku planu" in note.get_text()


def test_references_not_followed_warns_that_missing_value_is_not_proof() -> None:
    response = _with_statuses()
    zone = response.mpzp_zones[1]
    statuses = [
        item.model_copy(update={"references_followed": False, "reason_code": "MPZP_X", "reason": "powód"})
        if item.parameter == "max_intensity"
        else item
        for item in zone.parameter_statuses or []
    ]
    zones = [response.mpzp_zones[0], zone.model_copy(update={"parameter_statuses": statuses})]
    soup = _soup(response.model_copy(update={"mpzp_zones": zones}))
    row = _flat(_parameter_cells(soup)[("U.2", "Maksymalny wskaźnik intensywności zabudowy")])
    assert mt.REFERENCES_NOT_FOLLOWED_HINT in row


def _step(role: str, state: str, number: str | None, **extra: Any) -> MpzpChainStep:
    return MpzpChainStep(role=role, state=state, resolution_number=number, **extra)  # type: ignore[arg-type]


def _act(label: str, **extra: Any) -> MpzpChainAct:
    return MpzpChainAct(label=label, **extra)


def _selection(outcome: str, **extra: Any) -> MpzpDocumentSelection:
    base: dict[str, Any] = {
        "chain_rule_version": "1.1",
        "as_of": date(2026, 11, 25),
        "outcome": outcome,
        "chain_outcome": "single",
    }
    base.update(extra)
    return MpzpDocumentSelection(**base)


def _with_selection(selection: MpzpDocumentSelection | None) -> AnalyzeResponse:
    response, _ = load_fixture("multizone")
    status = response.mpzp_status
    if status is None:
        from app.shared.mpzp_status_text import MPZP_STATUS_LABELS, MPZP_STATUS_MESSAGES
        from app.schemas.analyze import MpzpStatus

        status = MpzpStatus(
            status="available",
            reason_code="MPZP_AVAILABLE",
            label=MPZP_STATUS_LABELS["available"],
            message=MPZP_STATUS_MESSAGES["available"],
            precedence_rule_version="1.1",
        )
    return response.model_copy(update={"mpzp_status": status.model_copy(update={"document_selection": selection})})


def _selection_table(soup: BeautifulSoup) -> Any:
    table = soup.select_one('table[data-table="mpzp-document-selection"]')
    assert table is not None
    return table


def test_no_selection_block_for_snapshot_before_mp05() -> None:
    soup = _soup(_with_selection(None))
    assert soup.select("[data-mpzp-document-selection]") == []
    assert soup.select('table[data-table="mpzp-document-selection"]') == []


def test_unresolved_chain_lists_acts_without_choosing_a_text() -> None:
    selection = _selection(
        "chain_unresolved",
        chain_outcome="unresolved",
        reason_code="MPZP_ACT_CHAIN_UNRESOLVED",
        reason_codes=["MPZP_ACT_CHAIN_UNRESOLVED"],
        chain=[
            _act("IV/30/2024", sources=["kimpzp"], precedence="unresolved", steps=[_step("plan", "in_force", "IV/30/2024")]),
            _act(
                "576/XLVII/2010",
                sources=["mpzp_ru", "kimpzp"],
                precedence="unresolved",
                effective_from=date(2010, 5, 1),
                text_channel="mpzp_ru",
                text_document_url="https://example.invalid/576.pdf",
                steps=[
                    _step("plan", "in_force", "576/XLVII/2010", effective_from=date(2010, 5, 1)),
                    _step("repeal", "in_force", "X/1/2026", name="uchylenie"),
                ],
            ),
        ],
    )
    soup = _soup(_with_selection(selection))
    box = soup.select_one('[data-mpzp-document-selection="chain_unresolved"]')
    assert box is not None and box["data-tone"] == "warn"
    text = _flat(box)
    assert text.startswith(f"{mt.OUTCOME_LABELS['chain_unresolved']}. {mt.OUTCOME_MESSAGES['chain_unresolved']}")
    table = _flat(_selection_table(soup))
    assert "Akt z tekstem właściwym nie wybrano" in table and "Źródło adresu tekstu brak adresu tekstu" in table
    assert "Stan na 25.11.2026" in table and "MPZP_ACT_CHAIN_UNRESOLVED" not in table
    assert "Łańcuch aktów nierozstrzygnięty" in table
    assert soup.select('[data-text-act="true"]') == [] and soup.select('[data-tag="text-act"]') == []
    rows = soup.select('tr[data-row="mpzp-chain-act"]')
    assert [row.select_one("strong").get_text() for row in rows] == ["IV/30/2024", "576/XLVII/2010"]
    second = _flat(rows[1])
    assert "Rejestr Urbanistyczny, KIMPZP; obowiązuje od 01.05.2010; adres tekstu: Rejestr Urbanistyczny" in second
    assert "Plan 576/XLVII/2010 — obowiązuje na dzień analizy (od 01.05.2010)" in second
    assert "Uchylenie X/1/2026 — obowiązuje na dzień analizy · uchylenie" in second
    note = soup.select_one('[data-note="document-selection-note"]')
    assert note is not None and mt.REASON_CODE_NOTES["MPZP_ACT_CHAIN_UNRESOLVED"] in _flat(note)
    assert soup.select_one('[data-note="document-amended"]') is None


def test_document_without_symbol_says_that_zone_was_not_determined() -> None:
    selection = _selection(
        "document_without_symbol",
        reason_code="MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL",
        reason_codes=["MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL"],
        text_act="LIII/749/1998",
        document_url="https://example.invalid/749.pdf",
        document_channel="mpzp_ru",
        chain=[_act("LIII/749/1998", is_text_act=True, sources=["mpzp_ru"])],
    )
    soup = _soup(_with_selection(selection))
    text = _flat(soup.select_one('[data-mpzp-document-selection="document_without_symbol"]'))
    assert mt.OUTCOME_LABELS["document_without_symbol"] in text and "Parametrów nie odczytano" in text
    table = _flat(_selection_table(soup))
    assert "Symbole stref nie ustalono" in table
    assert "Źródło adresu tekstu Rejestr Urbanistyczny https://example.invalid/749.pdf" in table
    assert "Akt z tekstem właściwym LIII/749/1998" in table
    assert soup.select_one('[data-tag="text-act"]') is not None
    assert mt.REASON_CODE_NOTES["MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL"] in _flat(soup)


def test_ready_selection_with_active_amendment_warns_text_may_be_amended() -> None:
    selection = _selection(
        "ready",
        text_act="LIII/749/1998",
        document_url="https://example.invalid/749.pdf",
        document_channel="kimpzp",
        zone_symbols=["MN", "U"],
        zone_symbols_channel="kimpzp",
        message="Komunikat serwera",
        chain=[
            _act(
                "LIII/749/1998",
                is_text_act=True,
                sources=["mpzp_ru"],
                steps=[_step("plan", "in_force", "LIII/749/1998"), _step("amendment", "date_unknown", "XLIV/1038/2022")],
            )
        ],
    )
    soup = _soup(_with_selection(selection))
    box = soup.select_one('[data-mpzp-document-selection="ready"]')
    assert box is not None and "data-tone" not in box.attrs
    assert "Komunikat serwera" in _flat(box)
    table = _flat(_selection_table(soup))
    assert "Źródło adresu tekstu KIMPZP" in table and "Symbole stref MN, U (KIMPZP)" in table
    note = soup.select_one('[data-note="document-amended"]')
    assert note is not None and mt.AMENDED_TEXT_NOTE in _flat(note) and "MPZP_ACT_TEXT_MAY_BE_AMENDED" in _flat(note)
    assert "Obowiązujące zmiany planu: 1 — tekst bazowy może być nieaktualny." in _flat(soup.select_one('[data-tag="chain-amended"]'))
    assert "Zmiana planu XLIV/1038/2022 — data wejścia w życie nieznana" in _flat(soup)


@pytest.mark.parametrize("outcome", ["no_document", "complementary_parts", "no_act"])
def test_other_outcomes_use_the_interface_wording(outcome: str) -> None:
    selection = _selection(outcome, reason_codes=["MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS"] if outcome == "complementary_parts" else [])
    soup = _soup(_with_selection(selection))
    text = _flat(soup.select_one(f'[data-mpzp-document-selection="{outcome}"]'))
    assert text.startswith(f"{mt.OUTCOME_LABELS[outcome]}. {mt.OUTCOME_MESSAGES[outcome]}")
    assert "Symbole stref" not in _flat(_selection_table(soup))


def test_acts_table_prints_document_channel_next_to_the_address() -> None:
    response, _ = load_fixture("multizone")
    act = {
        "resolution_number": "LIII/749/1998",
        "document_url": "https://example.invalid/749.pdf",
        "document_channel": "kimpzp",
    }
    from tests.test_report_mpzp_acts import _response, CASES

    base, _ = _response(*CASES["available"])
    acts = [base.mpzp_acts[0].model_copy(update=act), base.mpzp_acts[0].model_copy(update={"document_url": None, "document_channel": None})]
    soup = _soup(base.model_copy(update={"mpzp_acts": acts}))
    rows = soup.select('tr[data-row="mpzp-act"]')
    assert _flat(rows[0].select_one('[data-note="document-channel"]')) == "Adres tekstu: KIMPZP"
    assert rows[1].select_one('[data-note="document-channel"]') is None
    assert response is not None


def test_pdf_contains_the_new_mpzp_blocks() -> None:
    response = _with_origin()
    zones = list(response.mpzp_zones)
    statuses = _with_statuses().mpzp_zones[1].parameter_statuses
    zones[1] = zones[1].model_copy(update={"parameter_statuses": statuses, "contract_version": "1.0"})
    selection = _selection(
        "chain_unresolved",
        chain_outcome="unresolved",
        reason_codes=["MPZP_ACT_CHAIN_UNRESOLVED"],
        chain=[_act("IV/30/2024", sources=["kimpzp"], steps=[_step("plan", "in_force", "IV/30/2024")])],
    )
    combined = _with_selection(selection).model_copy(update={"mpzp_zones": zones})
    pdf = _html_to_pdf(_html(combined))
    squashed = _squash(_text(pdf))
    for expected in (
        "Tabela 3.8. Wybór dokumentu uchwały i łańcuch aktów",
        mt.OUTCOME_LABELS["chain_unresolved"],
        "z § 11 ust. 2 pkt 8",
        "wymaga przeglądu",
        "niezweryfikowana od 20.11.2026",
        "do sprawdzenia na rysunku planu",
        "Miejsce odwołania (str. 4)",
    ):
        assert _squash(expected) in squashed, expected
