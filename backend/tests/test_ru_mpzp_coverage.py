"""Wykaz gmin zasilających RU aktami MPZP (pkt 3.6 rejestru decyzji): migawka, stan gminy, kanał RU."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.modules.imports.domain.ru_catalog import PLAN_TYPE_MPZP, RuCatalogError, parse_listing_page, parse_listing_row
from app.modules.planning.domain.ru_mpzp_coverage import (
    DEFAULT_COVERAGE_PATH,
    MAX_AGE_DAYS,
    build_coverage,
    candidate_terc6,
    load_coverage,
    municipality_state,
    parse_coverage,
)
from app.services import mpzp_acts
from tests.test_ru_published_client import BASE, Clock, _client

FETCHED = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _row(act_id: int, terc: str, status: str = "prawnie wiążący lub realizowany", published: str = "2025-01-02") -> dict:
    return {
        "publishedActId": act_id, "planType": PLAN_TYPE_MPZP, "tercCode": terc, "commune": f"Gmina {terc[:6]}",
        "district": "x", "voivodeship": "Y", "title": "miejscowy plan", "spatialPlanningActStatus": status,
        "publishDate": published, "validFrom": "2020-01-01", "validTo": None,
    }


def _coverage(rows: list[dict], *, complete: bool = True, fetched: datetime = FETCHED) -> dict:
    acts = [parse_listing_row(row, PLAN_TYPE_MPZP) for row in rows]
    return build_coverage(acts, fetched_at=fetched, complete=complete, incomplete_reason=None if complete else "pages_missing",
                          declared_total=len(rows))


def test_listing_rows_of_local_plans_parse_only_when_the_plan_type_is_requested() -> None:
    row = _row(1, "2461011")
    assert parse_listing_row(row, PLAN_TYPE_MPZP).teryt6 == "246101"
    with pytest.raises(RuCatalogError, match="innego rodzaju niż MUNICIPAL_GENERAL_PLAN"):
        parse_listing_row(row)  # domyślnie POG — akt MPZP w wykazie POG to błąd kontraktu
    page = parse_listing_page({"publishedActs": [row], "pageInfo": {"totalElements": 1, "totalPages": 1}}, PLAN_TYPE_MPZP)
    assert len(page.acts) == 1


def test_client_lists_local_plans_ascending_by_publish_date() -> None:
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        number = body["page"]["number"]
        rows = [_row(number * 10 + i, "1465011") for i in range(2)]
        return httpx.Response(200, json={"publishedActs": rows, "pageInfo": {"totalElements": 4, "totalPages": 2}})

    listing = _client(handler, Clock()).list_acts("CURRENT", plan_type=PLAN_TYPE_MPZP, sort_direction="asc")
    assert listing.complete and len(listing.acts) == 4
    assert [body["criteria"]["planTypeList"] for body in seen] == [[PLAN_TYPE_MPZP]] * 2
    assert {body["criteria"]["plansGroup"] for body in seen} == {PLAN_TYPE_MPZP}
    assert {body["page"]["sort"]["direction"] for body in seen} == {"asc"}
    assert BASE.endswith("/published")


def test_client_rejects_an_unknown_sort_direction() -> None:
    with pytest.raises(ValueError):
        _client(lambda request: httpx.Response(500), Clock()).list_acts(sort_direction="up")


def test_snapshot_counts_acts_per_municipality_once_and_keeps_the_latest_publication() -> None:
    rows = [
        _row(1, "2461011", published="2024-05-01"),
        _row(2, "2461011", status="w opracowaniu", published="2025-03-01"),
        _row(1, "2461011", published="2024-05-01"),  # powtórzony wiersz z przesuniętej strony
        _row(3, "1261011"),
    ]
    payload = _coverage(rows)
    assert payload["acts_total"] == 3 and payload["municipalities_total"] == 2
    bielsko = payload["municipalities"]["246101"]
    assert bielsko == {"commune": "Gmina 246101", "acts": 2, "binding_acts": 1, "latest_publish_date": "2025-03-01"}
    assert list(payload["municipalities"]) == sorted(payload["municipalities"])
    assert parse_coverage(json.loads(json.dumps(payload))).municipalities["246101"].acts == 2


@pytest.mark.parametrize(
    ("teryt", "expected"),
    [
        ("2461011", ("246101",)),
        ("246101_1", ("246101",)),
        ("146510_8", ("146510", "146501")),  # dzielnica Warszawy → kod miasta
        ("1261059", ("126105", "126101")),  # delegatura Krakowa → kod miasta
        ("12", ()),
        (None, ()),
    ],
)
def test_candidate_codes_include_the_city_for_districts_and_delegations(teryt: str | None, expected: tuple[str, ...]) -> None:
    assert candidate_terc6(teryt) == expected


def test_municipality_state_publishes_not_publishing_and_unknown() -> None:
    coverage = parse_coverage(_coverage([_row(1, "2461011"), _row(2, "1465011")]))
    today = date(2026, 12, 10)
    assert municipality_state(coverage, "2461011", today).state == "publishes"
    warsaw = municipality_state(coverage, "146510_8", today)
    assert (warsaw.state, warsaw.matched_terc6, warsaw.acts) == ("publishes", "146501", 1)
    absent = municipality_state(coverage, "0201011", today)
    assert (absent.state, absent.reason, absent.as_of) == ("not_publishing", "not_listed", date(2026, 12, 6))
    assert municipality_state(None, "0201011", today).reason == "no_coverage_snapshot"
    assert municipality_state(coverage, None, today).reason == "no_teryt"


def test_absence_is_never_claimed_from_an_incomplete_or_stale_snapshot() -> None:
    incomplete = parse_coverage(_coverage([_row(1, "2461011")], complete=False))
    assert municipality_state(incomplete, "0201011", date(2026, 12, 7)).reason == "coverage_incomplete"
    # obecność gminy wolno odczytać także z niepełnego wykazu
    assert municipality_state(incomplete, "2461011", date(2026, 12, 7)).state == "publishes"
    fresh = parse_coverage(_coverage([_row(1, "2461011")]))
    limit = FETCHED.date().toordinal() + MAX_AGE_DAYS
    assert municipality_state(fresh, "0201011", date.fromordinal(limit)).state == "not_publishing"
    assert municipality_state(fresh, "0201011", date.fromordinal(limit + 1)).reason == "coverage_stale"


def test_missing_or_broken_snapshot_file_gives_none(tmp_path: Path) -> None:
    assert load_coverage(tmp_path / "missing.json") is None
    broken = tmp_path / "broken.json"
    broken.write_text('{"version": "ru-mpzp-coverage/0"}', encoding="utf-8")
    assert load_coverage(broken) is None


def test_committed_snapshot_is_readable_and_complete() -> None:
    coverage = load_coverage(DEFAULT_COVERAGE_PATH)
    assert coverage is not None and coverage.complete
    assert coverage.acts_total >= 1000 and len(coverage.municipalities) >= 500


@pytest.mark.parametrize(
    ("nearby", "teryt", "expected"),
    [
        (True, "0201011", mpzp_acts.MPZP_RU_FEED_PRESENT),
        (False, "2461011", mpzp_acts.MPZP_RU_FEED_PRESENT),
        (False, "0201011", mpzp_acts.MPZP_RU_FEED_ABSENT),
        (False, None, mpzp_acts.MPZP_RU_FEED_UNCONFIRMED),
    ],
)
def test_feed_code_uses_nearby_acts_first_and_the_snapshot_second(
    monkeypatch: pytest.MonkeyPatch, nearby: bool, teryt: str | None, expected: str
) -> None:
    coverage = parse_coverage(_coverage([_row(1, "2461011")]))
    monkeypatch.setattr(mpzp_acts, "_ru_coverage", lambda: coverage)
    assert mpzp_acts._feed_code(nearby, teryt, date(2026, 12, 8)) == expected


def test_feed_code_without_a_snapshot_stays_unconfirmed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mpzp_acts, "_ru_coverage", lambda: None)
    assert mpzp_acts._feed_code(False, "0201011", date(2026, 12, 8)) == mpzp_acts.MPZP_RU_FEED_UNCONFIRMED
