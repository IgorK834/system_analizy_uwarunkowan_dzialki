"""Rejestr awarii usług KIMPZP (Task 28.9): liczniki, próg 14 dni, failure injection i plik w repozytorium."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from scripts import kimpzp_outage_register as reg
from tests.docker_compose_config import find_repo_root

BIELSKO = "246101_1.0056.155/3"  # TERC 2461011
KRAKOW = "126105_9.0001.580/4"  # TERC 1261059
WARSZAWA = "146510_8.0502.1/3"  # TERC 1465108


def _case(parcel: str, status: str | None, codes: list[str] | None = None, http: int | None = 200) -> dict[str, Any]:
    return {
        "case_id": f"real-{parcel}",
        "parcel_identifier": parcel,
        "http_status": http,
        "body_valid": http == 200,
        "mpzp_discovery_status": status,
        "mpzp_channel_codes": codes or [],
        "warning_codes": [],
    }


def _smoke(run_date: str, cases: list[dict[str, Any]]) -> dict[str, Any]:
    return {"kind": "live-smoke", "schema_version": "1.0.0", "metadata": {"run_date": run_date}, "cases": cases}


FAIL = [_case(BIELSKO, "unavailable", ["kimpzp:KIMPZP_SERVICE_ERROR", "kimpzp:MPZP_DISCOVERY_UNAVAILABLE"])]
OK = [_case(BIELSKO, "available")]


def _apply(register: dict[str, Any], run_date: str, cases: list[dict[str, Any]], run_id: str | None = None) -> dict[str, Any]:
    day, observations, _ = reg.extract_observations(_smoke(run_date, cases))
    return reg.apply_run(register, day, observations, run_id=run_id)[0]


def test_three_frozen_runs_count_consecutive_failures_and_a_successful_read_resets_the_counter() -> None:
    register = reg.empty_register()
    register = _apply(register, "2026-12-01", FAIL, "1")
    register = _apply(register, "2026-12-08", FAIL, "2")
    entry = register["gminas"]["2461011"]
    assert (entry["code"], entry["first_seen"], entry["last_seen"], entry["consecutive_runs"]) == (
        "KIMPZP_SERVICE_ERROR",
        "2026-12-01",
        "2026-12-08",
        2,
    )

    register = _apply(register, "2026-12-15", OK, "3")
    entry = register["gminas"]["2461011"]
    assert entry["consecutive_runs"] == 0 and entry["first_seen"] is None and entry["last_success"] == "2026-12-15"
    assert reg.report_candidates(register, date(2026, 12, 15)) == []

    register = _apply(register, "2026-12-22", FAIL, "4")  # nowa seria zaczyna się od 1 i od nowej daty
    entry = register["gminas"]["2461011"]
    assert (entry["consecutive_runs"], entry["first_seen"]) == (1, "2026-12-22")


@pytest.mark.parametrize(("days", "listed"), [(13, False), (14, False), (15, True)])
def test_report_threshold_is_strictly_more_than_14_days(days: int, listed: bool) -> None:
    start = date(2026, 12, 1)
    register = _apply(reg.empty_register(), start.isoformat(), FAIL, "a")
    end = start + timedelta(days=days)
    register = _apply(register, end.isoformat(), FAIL, "b")

    assert (reg.report_candidates(register, end) == ["2461011"]) is listed
    assert ("Kandydaci do zgłoszenia" in reg.render_summary(register, end)) is listed


def test_warsaw_unverified_no_result_counts_as_an_outage_not_as_no_plan() -> None:
    cases = [_case(WARSZAWA, "unknown", ["kimpzp:KIMPZP_NO_RESULT_UNVERIFIED", "mpzp_ru:MPZP_RU_FEED_PRESENT"])]
    register = _apply(reg.empty_register(), "2026-12-21", cases, "w")
    assert register["gminas"]["1465108"]["code"] == "KIMPZP_NO_RESULT_UNVERIFIED"
    assert register["gminas"]["1465108"]["consecutive_runs"] == 1
    # zwykłe „brak wyniku dla obszaru” (no_match) pozostaje udanym odczytem
    cleared = _apply(register, "2026-12-28", [_case(WARSZAWA, "no_match", ["kimpzp:KIMPZP_NO_RESULT_FOR_AREA"])], "x")
    assert cleared["gminas"]["1465108"]["consecutive_runs"] == 0


def test_one_failing_parcel_is_not_masked_by_another_successful_parcel_of_the_same_gmina() -> None:
    cases = [_case(BIELSKO, "available"), _case("246101_1.0001.1", "unavailable", ["kimpzp:KIMPZP_SERVICE_ERROR"])]
    register = _apply(reg.empty_register(), "2026-12-01", cases)
    assert register["gminas"]["2461011"]["consecutive_runs"] == 1


def test_unobserved_parcels_change_nothing() -> None:
    register = _apply(reg.empty_register(), "2026-12-01", [*FAIL, _case(KRAKOW, "available")], "1")
    after = _apply(register, "2026-12-08", [_case(BIELSKO, None, http=None), _case(KRAKOW, "available")], "2")
    assert after["gminas"]["2461011"] == register["gminas"]["2461011"]  # ani reset, ani przyrost


NATIONAL = ["kimpzp:KIMPZP_SERVICE_ERROR", "kimpzp:KIMPZP_NATIONAL_SERVICE_ERROR", "kimpzp:MPZP_DISCOVERY_UNAVAILABLE"]


def test_national_outage_is_neither_a_failure_nor_a_success_of_the_gmina() -> None:
    cases = [_case(BIELSKO, "unavailable", NATIONAL), _case(KRAKOW, "available")]
    assert "2461011" not in _apply(reg.empty_register(), "2026-12-01", cases)["gminas"]
    register = _apply(reg.empty_register(), "2026-12-01", [*FAIL, _case(KRAKOW, "available")], "1")
    after = _apply(register, "2026-12-08", cases, "2")
    assert after["gminas"]["2461011"] == register["gminas"]["2461011"]  # wcześniejsza awaria gminy zostaje


@pytest.mark.parametrize("code", ["KIMPZP_MUNICIPAL_SERVICE_ERROR", "KIMPZP_UNRECOGNIZED_RESPONSE", "KIMPZP_NO_RESULT_UNVERIFIED"])
def test_gmina_failure_next_to_a_national_outage_still_counts(code: str) -> None:
    assert reg.classify_case(_case(BIELSKO, "unavailable", [*NATIONAL, f"kimpzp:{code}"]))[0] == "failed"


def test_only_national_outages_do_not_give_a_clean_register() -> None:
    with pytest.raises(reg.RegisterError):
        _apply(reg.empty_register(), "2026-12-01", [_case(BIELSKO, "unavailable", NATIONAL)])


def test_the_same_run_id_is_applied_only_once_and_older_runs_are_rejected() -> None:
    register = _apply(reg.empty_register(), "2026-12-01", FAIL, "1")
    day, observations, _ = reg.extract_observations(_smoke("2026-12-01", FAIL))
    again, applied = reg.apply_run(register, day, observations, run_id="1")
    assert applied is False and again == register
    with pytest.raises(reg.RegisterError):
        reg.apply_run(register, date(2026, 11, 1), observations, run_id="0")


def test_register_stores_only_non_personal_facts() -> None:
    register = _apply(reg.empty_register(), "2026-12-01", FAIL, "1")
    entry = register["gminas"]["2461011"]
    assert set(entry) == {"code", "codes", "first_seen", "last_seen", "consecutive_runs", "last_success"}
    assert "246101_1.0056" not in json.dumps(register)  # bez identyfikatorów działek i treści odpowiedzi


# ------------------------------------------------------------ failure injection (CLI)


def _write(path: Path, data: object) -> Path:
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def _cli(tmp_path: Path, smoke: object, register: object | None) -> tuple[int, Path, Path, Path]:
    smoke_path = _write(tmp_path / "smoke.json", smoke)
    register_in = _write(tmp_path / "in.json", register) if register is not None else tmp_path / "in.json"
    register_out, summary = tmp_path / "out.json", tmp_path / "summary.md"
    code = reg.main(
        [
            "--smoke-json", str(smoke_path), "--register-in", str(register_in),
            "--register-out", str(register_out), "--summary-out", str(summary), "--run-id", "9",
        ]
    )  # fmt: skip
    return code, register_in, register_out, summary


def _assert_unavailable_not_clean(code: int, register_out: Path, summary: Path) -> None:
    text = summary.read_text(encoding="utf-8")
    assert code == reg.EXIT_ERROR
    assert not register_out.exists()  # nie zapisujemy rejestru z niepewnego wejścia
    assert "NIEDOSTĘPNY" in text and "NIE oznacza braku awarii" in text
    assert "Żadna gmina nie przekroczyła" not in text and "Gmin z trwającą awarią: **0**" not in text


def test_cli_happy_path_writes_register_and_summary(tmp_path: Path) -> None:
    code, _, register_out, summary = _cli(tmp_path, _smoke("2026-12-01", FAIL), reg.empty_register())
    assert code == reg.EXIT_OK
    assert json.loads(register_out.read_text(encoding="utf-8"))["gminas"]["2461011"]["consecutive_runs"] == 1
    assert "2461011" in summary.read_text(encoding="utf-8")


def test_failure_injection_corrupt_register_file(tmp_path: Path) -> None:
    code, _, out, summary = _cli(tmp_path, _smoke("2026-12-01", FAIL), "{ to nie jest json")
    _assert_unavailable_not_clean(code, out, summary)


def test_failure_injection_register_schema_change(tmp_path: Path) -> None:
    broken = reg.empty_register()
    broken["schema_version"] = "2.0"
    code, _, out, summary = _cli(tmp_path, _smoke("2026-12-01", FAIL), broken)
    _assert_unavailable_not_clean(code, out, summary)


def test_failure_injection_register_entry_with_wrong_type(tmp_path: Path) -> None:
    broken = _apply(reg.empty_register(), "2026-12-01", FAIL)
    broken["gminas"]["2461011"]["consecutive_runs"] = "3"
    code, _, out, summary = _cli(tmp_path, _smoke("2026-12-08", FAIL), broken)
    _assert_unavailable_not_clean(code, out, summary)


def test_failure_injection_missing_register_without_init(tmp_path: Path) -> None:
    code, _, out, summary = _cli(tmp_path, _smoke("2026-12-01", FAIL), None)
    _assert_unavailable_not_clean(code, out, summary)


@pytest.mark.parametrize(
    "smoke",
    [
        _smoke("2026-12-01", []),  # pusty wynik
        {},  # pusty obiekt
        [],  # zły typ
        _smoke("2026-12-01", [_case(BIELSKO, None, http=None)]),  # brak odpowiedzi w całym zbiorze
        {**_smoke("2026-12-01", FAIL), "schema_version": "2.0.0"},  # zmiana schematu
        {**_smoke("2026-12-01", FAIL), "kind": "other"},
        _smoke("2026-12-01", [{"case_id": "x", "http_status": 200}]),  # pole zniknęło
        _smoke("niedziela", FAIL),
    ],
    ids=["empty-cases", "empty-object", "wrong-type", "no-observations", "schema-major", "kind", "field-missing", "bad-date"],
)
def test_failure_injection_bad_smoke_result_never_yields_no_outages(tmp_path: Path, smoke: object) -> None:
    existing = _apply(reg.empty_register(), "2026-11-24", FAIL, "0")
    code, register_in, out, summary = _cli(tmp_path, smoke, existing)
    _assert_unavailable_not_clean(code, out, summary)
    assert json.loads(register_in.read_text(encoding="utf-8")) == existing  # poprzedni rejestr nietknięty


def test_failure_injection_unreadable_smoke_file_and_unexpected_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    register_in = _write(tmp_path / "in.json", reg.empty_register())
    out, summary = tmp_path / "out.json", tmp_path / "summary.md"
    argv = [
        "--smoke-json", str(tmp_path / "brak.json"), "--register-in", str(register_in),
        "--register-out", str(out), "--summary-out", str(summary),
    ]  # fmt: skip
    assert reg.main(argv) == reg.EXIT_ERROR
    _assert_unavailable_not_clean(reg.EXIT_ERROR, out, summary)

    _write(tmp_path / "brak.json", _smoke("2026-12-01", FAIL))

    def boom(*_args: object, **_kwargs: object) -> None:
        raise ZeroDivisionError("boom")

    monkeypatch.setattr(reg, "apply_run", boom)
    assert reg.main(argv) == reg.EXIT_ERROR
    assert "nieoczekiwany błąd ZeroDivisionError" in summary.read_text(encoding="utf-8")
    assert not out.exists()


def test_init_creates_a_new_register_only_on_request(tmp_path: Path) -> None:
    smoke = _write(tmp_path / "s.json", _smoke("2026-12-01", FAIL))
    out = tmp_path / "new" / "r.json"
    args = [
        "--smoke-json", str(smoke), "--register-in", str(tmp_path / "none.json"),
        "--register-out", str(out), "--summary-out", str(tmp_path / "s.md"),
    ]  # fmt: skip
    assert reg.main([*args, "--init"]) == reg.EXIT_OK
    assert reg.validate_register(json.loads(out.read_text(encoding="utf-8")))


# ------------------------------------------------------------ pomocnicze i plik w repozytorium


def test_terc_is_taken_from_parcel_identifier_with_case_id_fallback() -> None:
    assert reg.terc_of_case({"parcel_identifier": "146510_8.0502.1/3"}) == "1465108"
    assert reg.terc_of_case({"case_id": "real-009-246101-1-0056-155-3"}) == "2461011"
    assert reg.terc_of_case({"parcel_identifier": "dziwny", "case_id": "x"}) is None


def test_status_fallbacks_and_non_failure_statuses() -> None:
    assert reg.classify_case(_case(BIELSKO, "unavailable")) == ("failed", {"KIMPZP_STATUS_UNAVAILABLE"})
    assert reg.classify_case(_case(BIELSKO, "unknown")) == ("failed", {"KIMPZP_STATUS_UNKNOWN"})
    assert reg.classify_case(_case(BIELSKO, "no_coverage"))[0] == "unobserved"
    assert reg.classify_case(_case(BIELSKO, "available", http=503))[0] == "unobserved"
    old = {**_case(BIELSKO, "unavailable"), "mpzp_channel_codes": None, "warning_codes": ["MPZP_DISCOVERY_UNAVAILABLE"]}
    assert reg.classify_case(old) == ("failed", {"MPZP_DISCOVERY_UNAVAILABLE"})


def test_unparsed_cases_are_counted_and_invalid_register_entries_rejected() -> None:
    cases = [_case(BIELSKO, "available"), {**_case("dziwny", "available"), "case_id": "x"}]
    _, _, stats = reg.extract_observations(_smoke("2026-12-01", cases))
    assert stats["unparsed_cases"] == 1
    register = _apply(reg.empty_register(), "2026-12-01", FAIL)
    for mutate in (
        lambda r: r["gminas"].__setitem__("12", {}),
        lambda r: r["gminas"]["2461011"].update(first_seen=None),
        lambda r: r["gminas"]["2461011"].update(first_seen="1.12.2026"),
        lambda r: r["gminas"]["2461011"].update(codes="x"),
        lambda r: r.update(kind="x"),
        lambda r: r.update(last_run="x"),
    ):
        broken = deepcopy(register)
        mutate(broken)
        with pytest.raises(reg.RegisterError):
            reg.validate_register(broken)


def test_committed_register_is_valid_and_fed_from_real_runs() -> None:
    register = reg.load_register(find_repo_root() / "docs" / "operations" / "kimpzp-outages.json")
    assert register["last_run"]["run_date"] >= "2026-12-14"
    assert "2461011" in register["gminas"]
