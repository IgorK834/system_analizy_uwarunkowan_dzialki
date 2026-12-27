"""R1a z geometrią (mpzp-act-precedence/1.2): uchylenie działa tylko w granicach aktu uchylającego (ADR-036).

Geometrie są syntetyczne. Przypadek 98/2 odwzorowuje proporcje z działki, na której akt obejmujący prawie całą
działkę wskazywał jako uchylający akt obejmujący jej skraj, i był przez to odrzucany w całości.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from shapely import box
from shapely.geometry.base import BaseGeometry

from app.modules.planning.domain.mpzp_acts import (
    ActAmendment,
    ActIntersection,
    MpzpActRecord,
    apply_precedence,
)
from app.schemas.analyze import MpzpStatus
from app.services import mpzp_acts as service
from app.services.mpzp_document_candidate import select_document_candidate

PARCEL_AREA = 1000.0
AS_OF = date(2026, 12, 27)


def _act(number: str, geometry: BaseGeometry | None, *repealed_by: str, **kwargs: Any) -> MpzpActRecord:
    intersection = (
        ActIntersection(round(geometry.area, 2), round(geometry.area / PARCEL_AREA * 100, 2), geometry)
        if geometry is not None
        else None
    )
    url = f"https://example.gov.pl/{number.replace('/', '_')}.pdf"
    base: dict[str, Any] = {
        "act_identifier": None,
        "title": f"Plan {number}",
        "resolution_number": number,
        "resolution_number_basis": "document_number",
        "effective_from": date(2010, 1, 1),
        "effective_to": None,
        "legal_status": "binding",
        "raw_status": None,
        "document_url": url,
        "document_kind": "adopting",
        "legend_url": None,
        "drawing_url": None,
        "sources": ("mpzp_ru",),
        "intersection": intersection,
        "ru_document_url": url,
        "document_channel": "mpzp_ru",
        "repeals": tuple(ActAmendment(resolution_number=item, source="mpzp_ru") for item in repealed_by),
    }
    base.update(kwargs)
    return MpzpActRecord(**base)


def _strip(x_from: float, x_to: float) -> BaseGeometry:
    """Pas działki 100 m x 10 m od ``x_from`` do ``x_to`` metrów."""
    return box(x_from, 0, x_to, 10)


def _by_number(records: list[MpzpActRecord]) -> dict[str, MpzpActRecord]:
    return {item.resolution_number or "": item for item in apply_precedence(records)}


def _resolution(records: list[MpzpActRecord]) -> service.MpzpActsResolution:
    resolved = apply_precedence(records)
    return service.MpzpActsResolution(
        records=tuple(resolved),
        rejected=(),
        channels=(service.ChannelOutcome("mpzp_ru", "available", (), len(resolved)),),
        sources={},
        agreement="none",
        warnings=(),
        as_of=AS_OF,
    )


def test_successor_on_the_edge_does_not_remove_the_act_covering_the_rest() -> None:
    old = _act("A/1/2009", _strip(0, 98), "B/2/2011")
    new = _act("B/2/2011", _strip(98, 100))
    resolution = _resolution([old, new])
    acts = {item.resolution_number: item for item in resolution.records}

    assert acts["A/1/2009"].precedence == "complementary" and acts["B/2/2011"].precedence == "complementary"
    assert "MPZP_ACT_REPEAL_PARTIAL" in acts["A/1/2009"].reason_codes
    assert "MPZP_ACT_SUPERSEDED_BY_REPEAL" not in acts["A/1/2009"].reason_codes
    assert "MPZP_ACT_REPEAL_DOCUMENT_UNMATCHED" not in acts["A/1/2009"].reason_codes
    assert acts["A/1/2009"].manual_review_required is True
    assert acts["A/1/2009"].intersection is not None and acts["A/1/2009"].intersection.pct == 98.0
    assert resolution.selected is None  # pierwszeństwo bez zmian: żaden akt nie jest sam dla działki
    # 98% działki: tekst A czytany z zastrzeżeniem o pozostałych 2% (reguła aktu dominującego, ADR-036).
    candidate = select_document_candidate(resolution)
    assert candidate.act is not None and candidate.act.resolution_number == "A/1/2009"
    assert candidate.chain.outcome == "complementary_parts" and candidate.chain.dominant is not None
    assert "Nie dotyczą pozostałych 2,00% działki" in candidate.chain.dominant.message
    # Poniżej progu dalej brak wyboru tekstu i informacja o częściowym uchyleniu.
    below = select_document_candidate(
        _resolution([_act("A/1/2009", _strip(0, 90), "B/2/2011"), _act("B/2/2011", _strip(90, 100))])
    )
    assert below.outcome == "complementary_parts" and below.url is None and below.act is None
    assert below.message is not None and "uchylająca A/1/2009 obejmuje tylko część" in below.message
    status = service.build_mpzp_status(resolution, has_zones=False, manual_zone_required=False)
    assert isinstance(status, MpzpStatus) and status.precedence_rule_version == "mpzp-act-precedence/1.2"
    assert status.status == "available"


@pytest.mark.parametrize("successor", [_strip(0, 100), _strip(0, 99.96)], ids=["full", "boundary-noise"])
def test_successor_covering_the_whole_part_supersedes_the_act(successor: BaseGeometry) -> None:
    acts = _by_number([_act("A/1/2009", _strip(0, 100), "B/2/2011"), _act("B/2/2011", successor)])
    assert acts["A/1/2009"].precedence == "superseded" and acts["B/2/2011"].precedence == "applies"
    assert "MPZP_ACT_SUPERSEDED_BY_REPEAL" in acts["A/1/2009"].reason_codes


def test_successor_covering_the_act_part_only_supersedes_it_without_covering_the_parcel() -> None:
    acts = _by_number([_act("A/1/2009", _strip(0, 30), "B/2/2011"), _act("B/2/2011", _strip(0, 40))])
    assert acts["A/1/2009"].precedence == "superseded"


def test_partial_overlap_keeps_the_older_act_only_outside_the_successor() -> None:
    resolution = _resolution([_act("A/1/2009", _strip(0, 100), "B/2/2011"), _act("B/2/2011", _strip(60, 100))])
    acts = {item.resolution_number: item for item in resolution.records}
    old = acts["A/1/2009"]
    assert old.precedence == "complementary" and "MPZP_ACT_REPEAL_PARTIAL" in old.reason_codes
    assert old.intersection is not None
    assert old.intersection.area_sqm == 600.0 and old.intersection.pct == 60.0
    assert old.intersection.geometry.intersection(_strip(60, 100)).area == 0.0
    assert acts["B/2/2011"].intersection is not None and acts["B/2/2011"].intersection.pct == 40.0
    candidate = select_document_candidate(resolution)
    assert candidate.url is None and candidate.symbols == ()
    contract = {item.resolution_number: item for item in service.acts_to_contract(resolution)}
    assert contract["A/1/2009"].intersection_pct == 60.0 and contract["A/1/2009"].intersection_area_sqm == 600.0


@pytest.mark.parametrize("unknown", ["older", "successor"])
def test_unknown_geometry_claims_neither_repeal_nor_complement(unknown: str) -> None:
    old = _act("A/1/2009", None if unknown == "older" else _strip(0, 100), "B/2/2011")
    new = _act("B/2/2011", None if unknown == "successor" else _strip(0, 100))
    acts = _by_number([old, new])
    assert {item.precedence for item in acts.values()} == {"unresolved"}
    assert "MPZP_ACT_REPEAL_SCOPE_UNKNOWN" in acts["A/1/2009"].reason_codes
    assert acts["A/1/2009"].manual_review_required is True
    candidate = select_document_candidate(_resolution([old, new]))
    assert candidate.outcome == "chain_unresolved" and candidate.url is None


def test_mutual_repeal_decides_nothing() -> None:
    acts = _by_number(
        [_act("A/1/2009", _strip(0, 100), "B/2/2011"), _act("B/2/2011", _strip(0, 100), "A/1/2009")]
    )
    assert {item.precedence for item in acts.values()} == {"unresolved"}
    assert all("MPZP_ACT_REPEAL_DOCUMENT_UNMATCHED" in item.reason_codes for item in acts.values())


def test_repeal_cycle_of_three_acts_decides_nothing() -> None:
    area = _strip(0, 100)
    acts = _by_number(
        [_act("A/1/2009", area, "B/2/2011"), _act("B/2/2011", area, "C/3/2015"), _act("C/3/2015", area, "A/1/2009")]
    )
    assert {item.precedence for item in acts.values()} == {"unresolved"}


def test_chain_of_three_acts_over_the_same_area_leaves_the_last_one() -> None:
    area = _strip(0, 100)
    acts = _by_number([_act("A/1/2009", area, "B/2/2011"), _act("B/2/2011", area, "C/3/2015"), _act("C/3/2015", area)])
    assert [acts[n].precedence for n in ("A/1/2009", "B/2/2011", "C/3/2015")] == ["superseded", "superseded", "applies"]


def test_area_repealed_by_an_intermediate_act_does_not_return_to_the_oldest_one() -> None:
    # A uchylony przez B na 0–50; B w całości zastąpiony przez C (0–50): A zostaje tylko na 50–100.
    acts = _by_number(
        [
            _act("A/1/2009", _strip(0, 100), "B/2/2011"),
            _act("B/2/2011", _strip(0, 50), "C/3/2015"),
            _act("C/3/2015", _strip(0, 50)),
        ]
    )
    assert acts["B/2/2011"].precedence == "superseded"
    assert acts["A/1/2009"].precedence == "complementary" and acts["C/3/2015"].precedence == "complementary"
    assert acts["A/1/2009"].intersection is not None and acts["A/1/2009"].intersection.pct == 50.0


def test_two_successors_together_covering_the_part_supersede_the_act() -> None:
    acts = _by_number(
        [
            _act("A/1/2009", _strip(0, 100), "B/2/2011", "C/3/2015"),
            _act("B/2/2011", _strip(0, 50)),
            _act("C/3/2015", _strip(50, 100)),
        ]
    )
    assert acts["A/1/2009"].precedence == "superseded"
    assert acts["B/2/2011"].precedence == "complementary" and acts["C/3/2015"].precedence == "complementary"


def test_one_matched_and_one_unrelated_repeal_document_keep_both_reasons() -> None:
    acts = _by_number(
        [_act("A/1/2009", _strip(0, 98), "XXXVI/440/21", "B/2/2011"), _act("B/2/2011", _strip(98, 100))]
    )
    codes = acts["A/1/2009"].reason_codes
    assert "MPZP_ACT_REPEAL_PARTIAL" in codes and "MPZP_ACT_REPEAL_DOCUMENT_UNMATCHED" in codes


def test_third_act_overlapping_the_remaining_part_stays_unresolved() -> None:
    acts = _by_number(
        [
            _act("A/1/2009", _strip(0, 100), "B/2/2011"),
            _act("B/2/2011", _strip(80, 100)),
            _act("C/3/2015", _strip(0, 20)),
        ]
    )
    assert acts["A/1/2009"].precedence == "unresolved" and acts["C/3/2015"].precedence == "unresolved"
    assert acts["B/2/2011"].precedence == "complementary"
