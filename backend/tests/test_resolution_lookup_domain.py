"""Szukanie uchwały po numerze: normalizacja numeru, role dokumentów, ranking i składanie wyniku (Task 28.10)."""

from __future__ import annotations

from datetime import date

import pytest

from app.modules.planning.domain.mpzp_acts import RuDocumentRecord
from app.modules.planning.domain.resolution_lookup import (
    CHANNEL_GAZETTE_BY_NUMBER,
    GAZETTE_LOOKUP_NOT_PERMITTED,
    LOOKUP_AMBIGUOUS,
    LOOKUP_DOCUMENT_UNAVAILABLE,
    LOOKUP_LINK_MISSING,
    LOOKUP_LINK_NOT_A_DOCUMENT,
    LOOKUP_LINK_UNSUPPORTED,
    LOOKUP_LISTING_INCOMPLETE,
    LOOKUP_MATCHED,
    LOOKUP_NUMBER_IS_COMMENCEMENT_ONLY,
    LOOKUP_NUMBER_NOT_IN_RU,
    LOOKUP_PARTIAL_SCAN,
    LOOKUP_SCAN_INCOMPLETE,
    ActDocuments,
    LookupQuery,
    RuListedAct,
    adopted_on_from_title,
    classify_link,
    confidence_for,
    gazette_attempt,
    is_plausible,
    match_documents,
    number_key,
    number_year,
    rank_listing,
    resolve_matches,
    title_similarity,
)

ACT_ID = "PL.ZIPPZP.5614/022104-MPZP/F2_XXVIII_139_2026_PWLR_v3_0"


def _act(act_id: int = 22255, *, title: str = "Plan obszaru nr 4 Czarny Bór", valid_from: date | None = date(2026, 5, 1),
         status: str = "binding") -> RuListedAct:
    return RuListedAct(
        published_act_id=act_id, terc="022104", title=title, status_text="prawnie wiążący lub realizowany",
        legal_status=status, valid_from=valid_from, publish_date=date(2026, 12, 9), commune="Czarny Bór",
    )


def _doc(number: str = "XXVIII/139/2026", *, relation: str = "uchwala", link: str | None = "https://example.pl/u.pdf",
         act_path: str = ACT_ID, title: str | None = None) -> RuDocumentRecord:
    return RuDocumentRecord(
        identifier=f"PL.ZIPPZP.5614/022104-MPZP/F3_{number.replace('/', '_')}_{relation}",
        title=title or f"UCHWAŁA NR {number} RADY GMINY CZARNY BÓR z dnia 31 marca 2026 r. w sprawie uchwalenia planu",
        number=number, number_basis="document_title", document_date=date(2026, 4, 16),
        links=(link,) if link else (), journal="Dz. Urz. Woj. Dolnośląskiego", relations=((relation, act_path),),
    )


def _docs(*documents: RuDocumentRecord, act_id: int = 22255, identifier: str | None = ACT_ID) -> ActDocuments:
    return ActDocuments(published_act_id=act_id, act_identifier=identifier, documents=tuple(documents),
                        url=f"https://rejestr-urbanistyczny.gov.pl/api/public/published/{act_id}/download", sha256="a" * 64)


QUERY = LookupQuery(resolution_number="XXVIII/139/2026", teryt="0221042", act_name="Plan obszaru nr 4 Czarny Bór",
                    resolution_date=date(2026, 3, 31))


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("XLI/366/09", "41/366/2009"),
        ("XLI/366/09", "xli/366/09"),
        ("XLI/366/09", "XLI_366_09"),
        ("Uchwała nr XLI / 366 / 09", "XLI/366/09"),
        ("IV/30/2024", "4/30/2024"),
        ("XXI/232/20", "XXI/0232/2020"),
    ],
)
def test_number_key_treats_roman_arabic_separators_and_short_year_as_equal(left: str, right: str) -> None:
    assert number_key(left) is not None
    assert number_key(left) == number_key(right)


@pytest.mark.parametrize("value", [None, "", "139", "XXI", "plan obszaru", "001"])
def test_number_key_rejects_text_that_is_not_a_resolution_number(value: str | None) -> None:
    assert number_key(value) is None


def test_number_key_distinguishes_different_numbers_and_years() -> None:
    assert number_key("XLI/366/09") != number_key("XLI/365/09")
    assert number_key("XLI/366/09") != number_key("XLI/366/10")
    assert number_key("L/10/98") == number_key("50/10/1998")  # 98 -> 1998, 2-cyfrowy rok >= 50 to XX wiek


def test_number_year_requires_four_digit_year() -> None:
    assert number_year(number_key("XLI/366/09")) == 2009
    assert number_year(number_key("12-A/2001")) == 2001
    assert number_year(None) is None


def test_adopted_on_from_title_reads_polish_month_names() -> None:
    assert adopted_on_from_title("Uchwała nr X/1/2026 Rady z dnia 31 marca 2026 r. w sprawie") == date(2026, 3, 31)
    assert adopted_on_from_title("z dnia 7 października 2008 r.") == date(2008, 10, 7)
    assert adopted_on_from_title("z dnia 31 lutego 2026 r.") is None
    assert adopted_on_from_title("bez daty") is None
    assert adopted_on_from_title(None) is None


def test_title_similarity_ignores_generic_planning_words() -> None:
    assert title_similarity("Miejscowy plan zagospodarowania przestrzennego gminy Czarny Bór dla obszaru nr 4",
                            "GMINY CZARNY BÓR DLA OBSZARU NR 4 W GRANICY EWIDENCYJNEJ OBRĘBU CZARNY BÓR") >= 0.6
    assert title_similarity("plan dzielnicy Fabryczna", "plan osiedla Bielany") == 0.0
    assert title_similarity(None, "x") == 0.0


@pytest.mark.parametrize(
    ("url", "usable", "issue"),
    [
        ("https://mapa.inspire-hub.pl/upload/u.pdf", "https://mapa.inspire-hub.pl/upload/u.pdf", None),
        ("http://bip.gmina.pl/u.pdf", "http://bip.gmina.pl/u.pdf", None),
        ("https://rejestr-urbanistyczny.gov.pl/repository/7a8f4ff0-9552-428f-a2e6-2b022c584993", None, LOOKUP_LINK_NOT_A_DOCUMENT),
        ("ftp://gmina.pl/u.pdf", None, LOOKUP_LINK_UNSUPPORTED),
        ("javascript:alert(1)", None, LOOKUP_LINK_UNSUPPORTED),
        ("", None, LOOKUP_LINK_MISSING),
        (None, None, LOOKUP_LINK_MISSING),
    ],
)
def test_classify_link_rejects_ru_app_shell_and_non_http_links(url: str | None, usable: str | None, issue: str | None) -> None:
    assert classify_link(url) == (usable, issue)


def test_match_uses_adopting_document_and_keeps_evidence() -> None:
    match, commencement = match_documents(QUERY, _act(), _docs(_doc(), _doc("LIII/276/2022", relation="przystapienie")))
    assert commencement is False and match is not None
    assert match.document_role == "adopting" and match.adopted_on == date(2026, 3, 31)
    assert match.published_act_id == 22255 and match.commune == "Czarny Bór" and match.terc == "022104"
    assert match.link == "https://example.pl/u.pdf" and match.link_issue is None and match.gml_sha256 == "a" * 64


def test_repealing_document_with_the_same_number_is_not_a_match() -> None:
    """Legnica 22627: uchwała XLI/365/09 jest tam dokumentem uchylającym, nie tekstem aktu."""
    match, _ = match_documents(QUERY, _act(), _docs(_doc(relation="uchyla")))
    assert match is None


def test_document_pointing_at_another_act_is_not_a_match() -> None:
    match, _ = match_documents(QUERY, _act(), _docs(_doc(act_path="PL.ZIPPZP.5614/022104-MPZP/INNY_AKT")))
    assert match is None


def test_commencement_only_number_is_reported_separately() -> None:
    match, commencement = match_documents(QUERY, _act(), _docs(_doc(relation="przystapienie")))
    assert match is None and commencement is True


def test_amending_document_matches_but_adopting_is_preferred() -> None:
    docs = _docs(_doc(relation="zmienia", link="https://example.pl/zmiana.pdf"), _doc(relation="uchwala"))
    match, _ = match_documents(QUERY, _act(), docs)
    assert match is not None and match.document_role == "adopting" and match.link == "https://example.pl/u.pdf"


def test_match_by_number_found_only_in_the_title_when_number_field_is_a_journal_reference() -> None:
    document = RuDocumentRecord(
        identifier="d1", title="UCHWAŁA NR XXVIII/139/2026 RADY GMINY z dnia 31 marca 2026 r.",
        number="Dz. Urz. Woj. Dolnośląskiego z dnia 16 kwietnia 2026 r., poz. 1949", links=("https://example.pl/u.pdf",),
        relations=(("uchwala", ACT_ID),),
    )
    match, _ = match_documents(QUERY, _act(), _docs(document))
    assert match is not None and match.link == "https://example.pl/u.pdf"


def test_match_without_usable_link_keeps_the_issue_code() -> None:
    link = "https://rejestr-urbanistyczny.gov.pl/repository/7a8f4ff0-9552-428f-a2e6-2b022c584993"
    match, _ = match_documents(QUERY, _act(), _docs(_doc(link=link)))
    assert match is not None and match.link is None and match.link_issue == LOOKUP_LINK_NOT_A_DOCUMENT


def test_second_link_is_used_when_the_first_is_not_a_document() -> None:
    document = _doc(link="https://rejestr-urbanistyczny.gov.pl/repository/abc")
    document = RuDocumentRecord(**{**document.__dict__, "links": (document.links[0], "https://example.pl/real.pdf")})
    match, _ = match_documents(QUERY, _act(), _docs(document))
    assert match is not None and match.link == "https://example.pl/real.pdf"


def _resolve(matches, **overrides):  # noqa: ANN001, ANN202
    base = {"commencement_only": False, "listed": 3, "examined": 3, "downloaded": 3, "errors": 0, "listing_complete": True,
            "listing_url": "https://rejestr-urbanistyczny.gov.pl/api/public/published/query", "listing_fetched_at": None,
            "teryt": "0221042"}
    base.update(overrides)
    return resolve_matches(QUERY, matches, **base)


def _match():  # noqa: ANN202
    found, _ = match_documents(QUERY, _act(), _docs(_doc()))
    assert found is not None
    return found


def test_single_match_is_found_with_high_confidence_when_date_and_title_agree() -> None:
    result = _resolve([_match()])
    assert result.status == "found" and result.reason_code == LOOKUP_MATCHED and result.channel == "ru_by_number"
    assert result.document_url == "https://example.pl/u.pdf" and result.confidence_label == "high"
    assert result.selected is not None and result.selected.published_act_id == 22255


def test_two_acts_with_the_same_number_are_ambiguous_and_nothing_is_selected() -> None:
    other, _ = match_documents(QUERY, _act(22256), _docs(_doc(), act_id=22256))
    assert other is not None
    result = _resolve([_match(), other])
    assert result.status == "ambiguous" and result.reason_code == LOOKUP_AMBIGUOUS
    assert result.document_url is None and result.selected is None and len(result.matches) == 2
    assert "22255" in result.message and "22256" in result.message


def test_unique_match_in_partial_scan_is_flagged_and_less_confident() -> None:
    full = _resolve([_match()])
    partial = _resolve([_match()], examined=2)
    assert LOOKUP_PARTIAL_SCAN in partial.reason_codes and (partial.confidence or 0) < (full.confidence or 0)
    assert "Przejrzano 2 z 3" in partial.message


def test_no_match_requires_complete_error_free_scan() -> None:
    assert _resolve([]).status == "no_match" and _resolve([]).reason_code == LOOKUP_NUMBER_NOT_IN_RU
    assert _resolve([], examined=2).status == "unknown" and _resolve([], examined=2).reason_code == LOOKUP_SCAN_INCOMPLETE
    errors = _resolve([], errors=1, examined=2)
    assert errors.status == "unavailable" and errors.reason_code == LOOKUP_DOCUMENT_UNAVAILABLE
    incomplete = _resolve([], listing_complete=False)
    assert incomplete.status == "unknown" and incomplete.reason_code == LOOKUP_LISTING_INCOMPLETE


def test_commencement_only_is_no_match_with_its_own_code_not_no_plan() -> None:
    result = _resolve([], commencement_only=True)
    assert result.status == "no_match" and result.reason_code == LOOKUP_NUMBER_IS_COMMENCEMENT_ONLY
    assert "nie jest dowód" in result.message


def test_negative_results_never_carry_a_document_and_explain_that_absence_is_not_proof() -> None:
    results = (_resolve([]), _resolve([], examined=1), _resolve([], errors=2, examined=1), _resolve([], listing_complete=False))
    assert [item.status for item in results] == ["no_match", "unknown", "unavailable", "unknown"]
    for result in results:
        assert result.document_url is None and result.selected is None and result.confidence is None
    assert "nie jest dowód braku planu" in results[0].message
    assert "nie jest dowód" in results[2].message


def test_confidence_is_lowered_by_date_mismatch_and_missing_link() -> None:
    match = _match()
    good = confidence_for(match, QUERY, complete_scan=True)
    wrong_date = LookupQuery(resolution_number=QUERY.resolution_number, teryt=QUERY.teryt, resolution_date=date(2020, 1, 1))
    assert confidence_for(match, wrong_date, complete_scan=True) < good
    assert confidence_for(match, QUERY, complete_scan=False) == pytest.approx(good - 0.2)
    assert 0.05 <= confidence_for(match, QUERY, complete_scan=True) <= 0.95


def test_rank_listing_prefers_priority_title_and_year_window_deterministically() -> None:
    rows = [
        _act(1, title="Plan A", valid_from=date(2001, 1, 1)),
        _act(2, title="Plan obszaru nr 4 Czarny Bór", valid_from=date(2026, 5, 1)),
        _act(3, title="Plan C", valid_from=date(2026, 6, 1)),
        _act(4, title="Plan D", valid_from=None),
        _act(5, title="Plan E", valid_from=date(2030, 1, 1), status="in_progress"),
    ]
    assert [row.published_act_id for row in rank_listing(rows, QUERY)] == [2, 3, 4, 1, 5]
    prioritized = LookupQuery(resolution_number=QUERY.resolution_number, teryt=QUERY.teryt, priority_act_ids=frozenset({1}))
    assert rank_listing(rows, prioritized)[0].published_act_id == 1
    assert rank_listing(rows + rows, QUERY) == rank_listing(rows, QUERY)  # duplikaty wykazu nie podwajają wierszy


def test_is_plausible_uses_priority_title_year_or_date() -> None:
    assert is_plausible(_act(1, title="Plan A", valid_from=date(2026, 7, 1)), QUERY)
    assert not is_plausible(_act(1, title="Plan A", valid_from=date(2001, 1, 1)), LookupQuery("XXVIII/139/2026", None))
    assert is_plausible(_act(7, title="Plan A", valid_from=date(2001, 1, 1)),
                        LookupQuery("XXVIII/139/2026", None, priority_act_ids=frozenset({7})))


def test_gazette_channel_is_unavailable_until_the_publisher_agrees() -> None:
    result = gazette_attempt("XLI/366/09", "0262011", "Dz. Urz. Woj. Dolnośląskiego poz. 1949")
    assert result.channel == CHANNEL_GAZETTE_BY_NUMBER and result.status == "unavailable"
    assert result.reason_code == GAZETTE_LOOKUP_NOT_PERMITTED and "28.6" in result.message and "poz. 1949" in result.message
