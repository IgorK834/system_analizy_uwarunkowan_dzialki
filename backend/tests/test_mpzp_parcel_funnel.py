"""Ewaluator lejka „od działki” (MP-02): arytmetyka, kody przyczyn, determinizm, brak sieci, zgodność z orkiestratorem."""

from __future__ import annotations

import asyncio
import copy
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from scripts import mpzp_parcel_funnel as funnel
from scripts.evaluate_mpzp_parcel_funnel import main as cli_main

FIXTURE_DIR = funnel.FUNNEL_DIR
CONTROL = FIXTURE_DIR / "control.json"
LIVE = FIXTURE_DIR / "truth_live.json"


def _reader() -> funnel.FixtureReader:
    return funnel.FixtureReader(funnel.FIXTURES_ROOT)


def _case(truth: dict[str, Any], case_id: str) -> dict[str, Any]:
    return next(case for case in truth["cases"] if case["case_id"] == case_id)


@pytest.fixture(scope="module")
def control_runs() -> dict[str, Any]:
    return funnel.run_corpus(CONTROL, ["legacy", "v3"])["results"]


@pytest.fixture(scope="module")
def live_runs() -> dict[str, Any]:
    return funnel.run_corpus(LIVE, ["legacy", "v3"])["results"]


# --- statystyka --------------------------------------------------------------------------------------------


def test_wilson_interval_matches_hand_values() -> None:
    assert funnel.wilson_interval(6, 7) == pytest.approx((0.4865, 0.9743), abs=1e-3)
    assert funnel.wilson_interval(0, 5) == (0.0, pytest.approx(0.4345, abs=1e-3))
    assert funnel.wilson_interval(5, 5) == (pytest.approx(0.5655, abs=1e-3), 1.0)
    assert funnel.wilson_interval(0, 0) is None


def test_bootstrap_is_seeded_and_resamples_whole_municipalities() -> None:
    items = [{"m": f"g{i % 5}", "ok": 1.0 if i % 5 < 3 else 0.0} for i in range(40)]

    def statistic(rows: Any) -> dict[str, float | None]:
        return {"rate": sum(r["ok"] for r in rows) / len(rows) if rows else None}

    first = funnel.bootstrap_by_group(items, "m", statistic)
    assert first == funnel.bootstrap_by_group(items, "m", statistic)
    low, high = first["rate"]  # type: ignore[misc]
    assert 0.0 <= low <= 0.6 <= high <= 1.0
    # gmina jest jednostką losowania: cała gmina jest zawsze w próbie albo poza nią
    assert funnel.bootstrap_by_group(items[:8], "m", statistic, resamples=50, seed=1) == funnel.bootstrap_by_group(
        items[:8], "m", statistic, resamples=50, seed=1
    )


def test_bootstrap_needs_two_municipalities() -> None:
    items = [{"m": "jedna", "ok": 1.0}] * 5
    assert funnel.bootstrap_by_group(items, "m", lambda rows: {"rate": 1.0}) == {"rate": None}


# --- zestaw kontrolny z ręcznie policzonym lejkiem ----------------------------------------------------------


@pytest.mark.parametrize("mode", ["legacy", "v3"])
def test_control_funnel_equals_hand_computation(control_runs: dict[str, Any], mode: str) -> None:
    expected = json.loads(CONTROL.read_text("utf-8"))["expected_funnel"][mode]
    result = control_runs[mode]
    stages = result["funnel"]["stages"]
    assert {name: [stages[name]["k"], stages[name]["n"]] for name in funnel.STAGES} == expected["stages"]
    assert {name: stages[name]["not_evaluable"] for name in funnel.STAGES if stages[name]["not_evaluable"]} == expected[
        "not_evaluable"
    ]
    assert {name: stages[name]["reasons"] for name in funnel.STAGES} == expected["reasons"]
    assert [result["funnel"]["end_to_end"]["k"], result["funnel"]["end_to_end"]["n"]] == expected["end_to_end"]
    assert result["funnel"]["product_of_rates"] == pytest.approx(expected["product_of_rates"], abs=1e-4)
    values = result["values"]["reached_stage_value"]
    assert [values["matched"], values["expected"]] == expected["values"]
    assert [result["negatives"]["correct"], result["negatives"]["n"]] == expected["negatives"]
    assert len(result["observed_only"]) == 1


def test_stage_counts_are_nested_and_cumulative_matches_product(control_runs: dict[str, Any]) -> None:
    for result in control_runs.values():
        stages = result["funnel"]["stages"]
        entering = result["funnel"]["cases"]
        for name in funnel.STAGES:
            assert stages[name]["entering"] == entering
            assert stages[name]["k"] + sum(stages[name]["reasons"].values()) == stages[name]["n"]
            assert stages[name]["n"] + stages[name]["not_evaluable"] <= entering
            entering = stages[name]["k"]
        lower = result["funnel"]["end_to_end"]
        assert lower["rate"] <= result["funnel"]["product_of_rates"]
        assert lower["wilson"][0] <= lower["rate"] <= lower["wilson"][1]


def test_control_reasons_per_case(control_runs: dict[str, Any]) -> None:
    rows = {row["case_id"]: row["stages"] for row in control_runs["v3"]["cases"]}
    assert rows["ctl-03-dokument-zly"]["document"]["code"] == "DOCUMENT_WRONG"
    assert rows["ctl-04-brak-linku"]["document"]["code"] == "DOCUMENT_URL_MISSING"
    assert rows["ctl-05-usluga-niedostepna"]["act"]["code"] == "DISCOVERY_UNAVAILABLE"
    assert rows["ctl-06-symbol-bledny"]["symbol"] == {
        **rows["ctl-06-symbol-bledny"]["symbol"],
        "code": "SYMBOL_MISMATCH",
        "got": ["3MN"],
        "wanted": ["1MN"],
    }
    assert rows["ctl-08-luka-fixtures"]["act"]["status"] == funnel.NOT_EVALUABLE
    legacy = {row["case_id"]: row["stages"] for row in control_runs["legacy"]["cases"]}
    assert legacy["ctl-07-sekcja"]["section"]["code"] == "ZONE_EVIDENCE_OUTSIDE_SECTION"
    assert rows["ctl-07-sekcja"]["value"]["status"] == funnel.PASS


def test_negative_cases(control_runs: dict[str, Any]) -> None:
    rows = {row["case_id"]: row for row in control_runs["v3"]["negatives"]["rows"]}
    assert rows["ctl-09-brak-planu-poprawnie"]["status"] == funnel.PASS
    assert rows["ctl-10-brak-planu-falszywy-akt"]["code"] == "ACT_CLAIMED_WITHOUT_PLAN"


# --- determinizm i brak sieci ------------------------------------------------------------------------------


def test_two_runs_give_identical_digest_and_output() -> None:
    first = funnel.run_corpus(CONTROL, ["v3"])
    second = funnel.run_corpus(CONTROL, ["v3"])
    assert first["determinism_digest"] == second["determinism_digest"]
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
    assert funnel.run_corpus(CONTROL, ["legacy"])["determinism_digest"] != first["determinism_digest"]


def _block_network(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Każda próba wyjścia do sieci jest zapisywana i kończy się błędem (nawet gdyby tor go przechwycił)."""
    attempts: list[str] = []

    def blocker(name: str) -> Any:
        def blocked(*_args: Any, **_kwargs: Any) -> None:
            attempts.append(name)
            raise AssertionError(f"ewaluator nie może łączyć się z siecią ({name})")

        return blocked

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, blocker(name))
    for name in ("getaddrinfo", "gethostbyname", "create_connection"):
        monkeypatch.setattr(socket, name, blocker(name))
    return attempts


@pytest.mark.parametrize("truth_path", [CONTROL, LIVE], ids=["control", "live"])
def test_runs_without_network_and_restores_http_client(monkeypatch: pytest.MonkeyPatch, truth_path: Path) -> None:
    attempts = _block_network(monkeypatch)
    before = httpx.AsyncClient
    report = funnel.run_repeated(truth_path, list(funnel.PARSER_MODES), 2)
    assert attempts == []
    assert httpx.AsyncClient is before
    assert report["determinism"] == {"runs": 2, "identical": True, "digests": [report["determinism_digest"]] * 2}


def test_network_guard_of_the_test_is_effective(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = _block_network(monkeypatch)
    with pytest.raises(AssertionError), socket.socket() as sock:
        sock.connect(("192.0.2.1", 80))
    assert attempts == ["connect"]


def test_separate_processes_with_different_hash_seeds_give_the_same_digest(tmp_path: Path) -> None:
    digests = []
    for seed in ("1", "2"):
        target = tmp_path / f"seed{seed}.json"
        subprocess.run(
            [sys.executable, "-m", "scripts.evaluate_mpzp_parcel_funnel", "--truth", str(CONTROL), "--repeat", "1",
             "--json", str(target)],
            cwd=funnel.BACKEND_DIR, env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONDONTWRITEBYTECODE": "1"},
            check=True, capture_output=True, timeout=120,
        )
        digests.append(json.loads(target.read_text("utf-8"))["determinism_digest"])
    assert digests[0] == digests[1]


# --- liczniki, mianowniki, przedziały i kody ----------------------------------------------------------------


@pytest.mark.parametrize("mode", ["legacy", "v3"])
def test_control_hand_table_matches_expected_and_computed(control_runs: dict[str, Any], mode: str) -> None:
    expected = json.loads(CONTROL.read_text("utf-8"))["expected_funnel"]
    table = expected["hand_computation_per_case"][mode]
    letters = {funnel.PASS: "P", funnel.FAIL: "F", funnel.NOT_EVALUABLE: "N", funnel.NOT_REACHED: "-"}
    computed = {
        row["case_id"]: "".join(letters[row["stages"][name]["status"]] for name in funnel.STAGES)
        for row in control_runs[mode]["cases"]
    }
    assert computed == table
    for index, name in enumerate(funnel.STAGES):
        column = [row[index] for row in table.values()]
        assert [column.count("P"), column.count("P") + column.count("F")] == expected[mode]["stages"][name]


@pytest.mark.parametrize("mode", ["legacy", "v3"])
def test_every_stage_has_fraction_and_wilson_from_the_hand_table(control_runs: dict[str, Any], mode: str) -> None:
    intervals = json.loads(CONTROL.read_text("utf-8"))["expected_funnel"]["hand_computation_wilson"]["przedzialy"]
    result = control_runs[mode]["funnel"]
    for item in [*result["stages"].values(), result["end_to_end"], result["path_decided"]]:
        assert item["wilson_level"] == 0.95 and item["null_reason"] is None
        assert item["wilson"] == pytest.approx(tuple(intervals[f"{item['k']}/{item['n']}"]), abs=1e-4)
    assert [f"{f['k']}/{f['n']}" for f in result["product"]["factors"]] == [
        f"{stage['k']}/{stage['n']}" for stage in result["stages"].values()
    ]
    # ctl-08 jest nie do oceny, więc iloczyn nie jest proporcją z próby
    assert result["product"]["wilson"] is None
    assert result["product"]["wilson_null_reason"].startswith("PRODUCT_IS_NOT_A_SAMPLE_PROPORTION")


def test_product_without_gaps_is_a_fraction_with_wilson_interval() -> None:
    rows = [_row("PPPPP"), _row("PPPPF"), _row("F----")]
    counts = funnel.funnel_counts(rows)
    assert (counts["product"]["k"], counts["product"]["n"]) == (1, 3)
    assert counts["product"]["rate"] == counts["end_to_end"]["rate"] == 0.3333
    assert counts["product"]["wilson"] == funnel.wilson_interval(1, 3)


def _row(letters: str) -> dict[str, Any]:
    codes = {"act": "ACT_WRONG", "document": "DOCUMENT_WRONG", "symbol": "SYMBOL_MISMATCH",
             "section": "PARSER_FAILED", "value": "VALUE_WRONG"}
    statuses = {"P": funnel.PASS, "F": funnel.FAIL, "N": funnel.NOT_EVALUABLE, "-": funnel.NOT_REACHED}
    stages = {}
    for name, letter in zip(funnel.STAGES, letters):
        code = codes[name] if letter == "F" else "FROZEN_RESPONSE_MISSING" if letter == "N" else None
        stages[name] = {"status": statuses[letter], "code": code}
    return {"stages": stages}


@pytest.mark.parametrize(
    ("rows", "stage", "reason", "product_reason"),
    [
        ([], "act", "NO_CASES_IN_FUNNEL", "EMPTY_DENOMINATOR_AT_STAGE:act"),
        (["N----"], "act", "ALL_ENTERING_CASES_NOT_EVALUABLE", "EMPTY_DENOMINATOR_AT_STAGE:act"),
        (["F----"], "value", "NO_CASE_PASSED_EARLIER_STAGES", "EMPTY_DENOMINATOR_AT_STAGE:document"),
    ],
)
def test_empty_denominator_is_null_with_a_reason_never_zero(
    rows: list[str], stage: str, reason: str, product_reason: str
) -> None:
    counts = funnel.funnel_counts([_row(item) for item in rows])
    empty = counts["stages"][stage]
    assert (empty["k"], empty["n"], empty["rate"], empty["wilson"], empty["null_reason"]) == (0, 0, None, None, reason)
    assert counts["product"]["rate"] is None and counts["product"]["null_reason"] == product_reason
    assert funnel._negatives_summary([])["null_reason"] == "NO_EVALUABLE_NO_PLAN_CASES"
    assert funnel._value_metrics([])["reached_stage_value"]["rate"] is None


def test_unknown_reason_code_is_an_error_not_a_new_group() -> None:
    bad = _row("F----")
    bad["stages"]["act"]["code"] = "COS_INNEGO"
    with pytest.raises(funnel.FunnelError, match="nieznany kod przyczyny"):
        funnel.funnel_counts([bad])
    with pytest.raises(funnel.FunnelError, match="nieznany kod zatrzymania"):
        funnel.production_code_for("act", "MPZP_CALKIEM_NOWY")
    assert funnel.production_code_for("symbol", "MPZP_SOURCE_UNAVAILABLE") is None


def test_every_production_gate_code_is_registered() -> None:
    from app.services import mpzp_document_candidate

    registered = frozenset().union(*funnel.PRODUCTION_CODES.values())
    declared = {
        getattr(module, name)
        for module in (funnel.mpzp_status, funnel.mpzp_act_chain, mpzp_document_candidate)
        for name in dir(module)
        if name.startswith(("MPZP_", "KIMPZP_")) and isinstance(getattr(module, name), str)
    }
    not_gates = {
        "MPZP_STATUS_SCHEMA_VERSION", funnel.mpzp_status.MPZP_STATUS_SCHEMA_VERSION, "MPZP_ZONES_INTERSECTED", "MPZP_MANUAL_ZONE_REQUIRED",
        "MPZP_MANUAL_ZONE_SELECTED", "MPZP_ACT_FOUND", "MPZP_ACTS_UNRESOLVED", "MPZP_ACT_CHAIN_RESOLVED",
        "MPZP_ACT_CHAIN_NO_ACT", "MPZP_ACT_TEXT_MAY_BE_AMENDED", "MPZP_NOT_FOUND",
        "MPZP_ACT_REPEAL_PARTIAL",  # opis aktu w komunikacie, nie zatrzymanie
        "MPZP_DOMINANT_ACT_PARTIAL_COVERAGE",  # tekst jest czytany — to zastrzeżenie, nie zatrzymanie
    }
    assert declared - not_gates == registered


def test_reason_summary_covers_every_drop_out_with_pipeline_codes(control_runs: dict[str, Any]) -> None:
    for result in control_runs.values():
        summary = result["reason_summary"]
        stages = result["funnel"]["stages"]
        for name in funnel.STAGES:
            assert sum(i["count"] for i in summary if i["stage"] == name and i["status"] == funnel.FAIL) == (
                stages[name]["n"] - stages[name]["k"]
            )
        codes = {(i["stage"], i["code"]): i["mpzp_code"] for i in summary}
        assert codes[("act", "DISCOVERY_UNAVAILABLE")] == "MPZP_SOURCE_UNAVAILABLE"
        assert codes[("document", "DOCUMENT_URL_MISSING")] == "MPZP_DOCUMENT_OR_SYMBOL_MISSING"
        assert codes[("symbol", "SYMBOL_NOT_PROVIDED")] == "MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL"
        # cicha pomyłka: tor nie zgłosił nic, błąd widać tylko w porównaniu z prawdą
        assert codes[("document", "DOCUMENT_WRONG")] is None and codes[("value", "VALUE_WRONG")] is None


def test_development_report_is_labelled_and_repeats_no_percentage_without_denominator() -> None:
    report = funnel.run_repeated(CONTROL, ["v3"], 2)
    assert report["data_label"] == "development"
    assert report["confidence"] == {"method": "wilson", "level": 0.95, "z": funnel.WILSON_Z}
    text = funnel.render_markdown(report)
    assert "Dane rozwojowe" in text and "poziom ufności 95%" in text
    assert "8/9 × 6/8 × 4/6 × 4/4 × 3/4 = 33.3%" in text
    assert "`MPZP_SOURCE_UNAVAILABLE`" in text


def test_rejects_non_deterministic_modes() -> None:
    with pytest.raises(funnel.FunnelError, match="deterministyczny"):
        funnel.score_corpus(funnel.load_truth(CONTROL), "hybrid", _reader())


# --- zbiór z działek mpzp_live ------------------------------------------------------------------------------


def test_live_truth_is_marked_pending_and_never_verified() -> None:
    truth = funnel.load_truth(LIVE)
    for case in truth["cases"]:
        assert case["annotation"]["annotator"] == "pending_human"
        assert case["annotation"]["independent_human_review"] == "pending"
    assert funnel.validate_truth(truth, _reader()) == []
    manifest = json.loads((funnel.FIXTURES_ROOT / "mpzp_live" / "manifest.json").read_text("utf-8"))
    corpus_parcels = {
        zone["corpus_parcel"] for doc in manifest["documents"] for zone in doc["zones"] if zone.get("corpus_parcel")
    }
    complete = {c["parcel_identifier"] for c in truth["cases"] if c["truth"]["status"] == "complete"}
    assert complete <= corpus_parcels
    assert {"126105_9.0001.580/4", "281603_4.0001.496/5", "126105_9.0001.540/15"} <= complete


def test_live_funnel_example(live_runs: dict[str, Any]) -> None:
    for mode, result in live_runs.items():
        # 5 przypadków z prawdą (mpzp_live) + 29 obserwacyjnych (8 historycznych + 21 nagranych 2026-11-25, MP-02)
        assert result["truth_review"] == {"pending": 34}
        rows = {row["case_id"]: row["stages"] for row in result["cases"]}
        assert rows["live-pisz-496-5"]["act"]["status"] == funnel.PASS
        assert rows["live-pisz-496-5"]["document"]["code"] == "DOCUMENT_URL_MISSING"
        # nagrania z 2026-11-25 (recorded/): Kraków 540/15 ma teraz KIMPZP, a 49/2 i 181/10 — oba kanały
        assert rows["live-krakow-540-15"]["act"]["status"] == funnel.PASS
        assert rows["live-krakow-540-15"]["symbol"]["code"] == "SYMBOL_INCOMPLETE"  # KIMPZP zna tylko ZP.4, nie U.9
        for case_id in ("live-krakow-49-2", "live-krakow-181-10"):
            assert [rows[case_id][s]["status"] for s in ("act", "document", "symbol")] == [funnel.PASS] * 3, case_id
        assert [rows["live-krakow-580-4"][s]["status"] for s in ("act", "document", "symbol")] == [funnel.PASS] * 3, mode
    # v3 czyta sekcję KP.1 z właściwych stron; legacy bierze zakazy z przepisów ogólnych (str. 11)
    v3 = {row["case_id"]: row["stages"] for row in live_runs["v3"]["cases"]}
    assert v3["live-krakow-181-10"]["value"]["code"] == "VALUE_NOT_RETURNED"  # ZPb.9: sekcja znaleziona, wartości brak
    legacy = {row["case_id"]: row["stages"] for row in live_runs["legacy"]["cases"]}
    assert v3["live-krakow-580-4"]["value"]["status"] == funnel.PASS
    assert legacy["live-krakow-580-4"]["section"]["code"] == "VALUES_OUTSIDE_SECTION"


def test_live_observed_only_cases_show_pipeline_behaviour(live_runs: dict[str, Any]) -> None:
    observed = {row["case_id"]: row["observation"] for row in live_runs["v3"]["observed_only"]}
    assert len(observed) == 29
    # nagrane odpowiedzi: 11 z 30 działek korpusu ma błąd usługi KIMPZP (Bielsko-Biała, Warszawa), RU nie wskazuje aktu w 26
    codes = [row["observation"]["production_gate_code"] for row in live_runs["v3"]["observed_only"]]
    assert codes.count("MPZP_SOURCE_UNAVAILABLE") == 8  # Warszawa 146510_8.0502.1/3: od 2026-12-16 „unknown”, nie błąd
    assert observed["obs-warszawa-8-0309-1-4"]["ru"]["status"] == "unavailable"  # RU: HTTP 400 z raportem OWS
    # MP-05: RU wskazuje akt z łączem do tekstu i tor produkcyjny bierze z niego adres; symbolu żaden kanał nie podaje
    bielsko = observed["obs-bielsko-biala"]
    assert bielsko["selected_act"] == "LIII/749/1998"
    assert bielsko["document_url"] == bielsko["ru_document_url"] and bielsko["document_channel"] == "mpzp_ru"
    assert bielsko["symbols"] == [] and bielsko["production_gate_code"] == "MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL"
    # kilka aktów w punkcie bez jawnego sygnału: lista aktów z kodem zamiast pustego wyniku
    gora = observed["obs-gora-kalwaria"]
    assert gora["selected_act"] is None and gora["listed_acts"] == ["576/XLVII/2010", "IV/30/2024"]
    assert gora["production_gate_code"] == "MPZP_ACT_CHAIN_UNRESOLVED" and gora["chain_outcome"] == "unresolved"
    assert observed["obs-kalety"]["production_gate_code"] == "MPZP_ACT_CHAIN_UNRESOLVED"
    assert observed["obs-warszawa"]["discovery"]["status"] == "unknown"  # „m. Warszawa: brak wyniku” ≠ brak planu
    assert observed["obs-warszawa"]["production_gate_code"] == "MPZP_NOT_DETERMINED"
    assert observed["obs-dygowo"]["discovery"]["status"] == "no_coverage"
    assert observed["obs-dygowo"]["production_gate_code"] == "KIMPZP_NO_SERVICE_FOR_AREA"
    assert observed["obs-ruciane-nida"]["production_gate_code"] == "MPZP_NO_ACT_AT_PARCEL"
    # żaden przypadek nie kończy toru bez kodu
    assert all(row["production_gate_code"] or row["candidate_outcome"] == "ready" for row in observed.values())


def test_control_ru_cases_take_the_address_from_ru_before_kimpzp(control_runs: dict[str, Any]) -> None:
    rows = {row["case_id"]: row["stages"] for row in control_runs["v3"]["cases"]}
    # ctl-12: KIMPZP zawodzi, RU wskazuje akt i łącze; symbolu nie ma skąd wziąć
    assert [rows["ctl-12-ru-adres-bez-symbolu"][name]["status"] for name in funnel.STAGES[:3]] == [
        funnel.PASS,
        funnel.PASS,
        funnel.FAIL,
    ]
    assert rows["ctl-12-ru-adres-bez-symbolu"]["symbol"]["code"] == "SYMBOL_NOT_PROVIDED"
    assert rows["ctl-12-ru-adres-bez-symbolu"]["symbol"]["production_code"] == "MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL"
    # ctl-13: KIMPZP podaje błędny adres (doc-b), ale RU ma pierwszeństwo, a symbol pochodzi z KIMPZP
    assert all(rows["ctl-13-ru-adres-przed-kimpzp"][name]["status"] == funnel.PASS for name in funnel.STAGES)


def test_markdown_report_warns_about_unverified_truth(live_runs: dict[str, Any]) -> None:
    report = {
        "truth_file": "truth_live.json",
        "truth_sha256": "0" * 64,
        "determinism_digest": "1" * 64,
        "results": live_runs,
    }
    text = funnel.render_markdown(report)
    assert "niezweryfikowaną prawdę podstawową" in text
    assert "VALUES_OUTSIDE_SECTION" in text and "DOCUMENT_URL_MISSING" in text


# --- zgodność z kodem produkcyjnym --------------------------------------------------------------------------


_SILENT_GATES = {
    "MPZP_SOURCE_UNAVAILABLE",
    "KIMPZP_NO_SERVICE_FOR_AREA",
    "MPZP_NOT_DETERMINED",
    "MPZP_NO_CHANNEL_QUERIED",
}


def _kimpzp_case(name: str) -> dict[str, Any]:
    manifest = json.loads(_reader().read("source_contracts/kimpzp/manifest.json").decode("utf-8"))["files"][f"{name}.html"]
    return {
        "parcel": {"point_epsg2180": manifest["point_epsg2180"], "buffer_m": 5},
        "kimpzp": {"file": f"source_contracts/kimpzp/{name}.html"},
    }


@pytest.mark.parametrize(
    "name",
    [
        "warszawa_146510_8.0502.1_3",
        "dygowo_321606_2.0029.362",
        "ruciane_nida_281604_5.0011.107",
        "gora_kalwaria_141801_4.0701.23_8",
        "pisz_281603_4.0001.496_5",
        "legnica_026201_1.0009.1319_4",
    ],
)
def test_candidate_gate_matches_orchestrator(name: str) -> None:
    """Kod kandydata (ta sama funkcja, którą woła ewaluator) musi dawać to samo ostrzeżenie co orkiestrator — i z kandydatem, i bez."""
    from app.services.analysis_orchestrator import _analyze_mpzp_best_effort
    from app.services.mpzp_acts import RuChannelResult, resolve_mpzp_acts
    from app.services.mpzp_document_candidate import select_document_candidate

    reader = _reader()
    frozen = _kimpzp_case(name)
    parcel = funnel._parcel_geometry(frozen, reader)
    discovery = asyncio.run(funnel._discover(frozen, parcel, reader))
    assert discovery is not None
    candidate = select_document_candidate(resolve_mpzp_acts(discovery, RuChannelResult(queried=False)))
    gate = candidate.gate_code
    assert gate is not None
    for explicit in (None, candidate):
        zones, warnings, sources, _status = asyncio.run(
            _analyze_mpzp_best_effort(discovery, 500.0, "TEST", None, candidate=explicit)  # type: ignore[arg-type]
        )
        assert zones == [] and sources == []
        codes = [warning.code for warning in warnings]
        if gate == "MPZP_NO_ACT_AT_PARCEL":
            assert codes == ["MPZP_NOT_FOUND"]
        elif gate in _SILENT_GATES:
            assert codes == []
        else:
            assert codes[0] == gate  # każde zatrzymanie toru ma kod, także brak rozstrzygnięcia między aktami


def test_candidate_passes_exactly_when_orchestrator_fetches_the_document() -> None:
    from app.services.analysis_orchestrator import _analyze_mpzp_best_effort
    from app.services.mpzp_acts import RuChannelResult, resolve_mpzp_acts
    from app.services.mpzp_document_candidate import select_document_candidate

    reader = _reader()
    frozen = {
        "parcel": {"point_epsg2180": [567007.596, 244240.787], "buffer_m": 5},
        "kimpzp": {"file": "source_contracts/kimpzp/krakow_126105_9.0001.580_4.html"},
    }
    discovery = asyncio.run(funnel._discover(frozen, funnel._parcel_geometry(frozen, reader), reader))
    assert discovery is not None
    candidate = select_document_candidate(resolve_mpzp_acts(discovery, RuChannelResult(queried=False)))
    assert candidate.ready and candidate.gate_code is None and candidate.url_channel == "kimpzp"
    fake = AsyncMock(return_value=(None, None, None, []))
    with patch("app.services.analysis_orchestrator._parse_document_with_audit", new=fake):
        asyncio.run(_analyze_mpzp_best_effort(discovery, 500.0, "TEST", None, candidate=candidate))  # type: ignore[arg-type]
    args = fake.await_args
    assert args is not None
    assert args.args == (discovery.uchwala_url, discovery.candidate_zone_symbols)
    assert candidate.url == discovery.uchwala_url and list(candidate.symbols) == discovery.candidate_zone_symbols


def test_evaluator_does_not_keep_a_copy_of_the_production_gate() -> None:
    """Ewaluator wywołuje ``select_document_candidate``; kopie bramki i wyboru aktu zostały usunięte (MP-05)."""
    assert not hasattr(funnel, "production_gate")
    assert not hasattr(funnel, "discovery_with_selected_act")
    assert not hasattr(funnel, "production_document_url")
    assert funnel.select_document_candidate.__module__ == "app.services.mpzp_document_candidate"


# --- walidacja prawdy i ocena wartości ----------------------------------------------------------------------


def test_validate_truth_accepts_both_files() -> None:
    assert funnel.validate_truth(funnel.load_truth(CONTROL), _reader()) == []
    assert funnel.validate_truth(funnel.load_truth(LIVE), _reader()) == []


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda t: t["cases"][0]["truth"]["zones"][0]["expected"][0].update(quote="cytat spoza dokumentu"), "cytat nie występuje"),
        (lambda t: t["cases"][0]["truth"].update(document="brak-dokumentu"), "nie jest w rejestrze"),
        (lambda t: t["cases"][0]["annotation"].update(independent_human_review="verified"), "independent_human_review"),
        (lambda t: t["cases"][0]["frozen"].update(as_of="wczoraj"), "as_of"),
        (lambda t: t["cases"][0]["truth"]["zones"][0].update(expected_reason="ZONE_NOT_IN_DOCUMENT"), "dokładnie jedno"),
        (lambda t: t["cases"][1].update(case_id=t["cases"][0]["case_id"]), "powtórzony"),
        (lambda t: t["document_urls"].update(x={"document": "ctl-doc-a", "error": "E"}), "dokładnie jedno"),
        (lambda t: t.update(schema="inny"), "schema"),
    ],
)
def test_validate_truth_reports_inconsistencies(mutate: Any, message: str) -> None:
    truth = copy.deepcopy(funnel.load_truth(CONTROL))
    mutate(truth)
    errors = funnel.validate_truth(truth, _reader())
    assert any(message in error for error in errors), errors


def _zone(section: tuple[int, int] = (3, 4)) -> dict[str, Any]:
    return {"symbol": "1MN", "section": {"first_page": section[0], "last_page": section[1]}}


def _expected(value: float | None = 10.0, quote: str = "wysokość zabudowy do 10 m") -> dict[str, Any]:
    return {"name": "max_building_height_m", "normalized_value": value, "page": 3, "quote": quote}


def _result(value: float, page: int | None, text: str) -> dict[str, Any]:
    return {"parameters": [{"name": "max_building_height_m", "value": value, "page": page, "source_text": text}]}


def test_value_check_reason_codes() -> None:
    zone, expected = _zone(), _expected()
    assert funnel._check_value(zone, expected, _result(10.0, 3, "Wysokość zabudowy do 10 m."))["ok"] is True
    assert funnel._check_value(zone, expected, {"parameters": []})["code"] == "VALUE_NOT_RETURNED"
    assert funnel._check_value(zone, expected, _result(12.0, 3, "wysokość zabudowy do 12 m"))["code"] == "VALUE_WRONG"
    assert funnel._check_value(zone, expected, _result(10.0, 9, "wysokość zabudowy do 10 m"))["code"] == "CITATION_PAGE_OUTSIDE_SECTION"
    assert funnel._check_value(zone, expected, _result(10.0, None, "wysokość zabudowy do 10 m"))["code"] == "CITATION_PAGE_OUTSIDE_SECTION"
    assert funnel._check_value(zone, expected, _result(10.0, 3, "powierzchnia biologicznie czynna"))["code"] == "CITATION_TEXT_MISMATCH"


def test_descriptive_value_is_matched_by_quote() -> None:
    expected = _expected(None, "zakaz lokalizacji nowej zabudowy")
    result = {"parameters": [{"name": "max_building_height_m", "value": "zakaz lokalizacji nowej zabudowy", "page": 4, "source_text": "zakaz lokalizacji nowej zabudowy"}]}
    assert funnel._check_value(_zone(), expected, result)["ok"] is True
    other = {"parameters": [{"name": "max_building_height_m", "value": "zakaz parkowania", "page": 4, "source_text": "zakaz parkowania"}]}
    assert funnel._check_value(_zone(), expected, other)["code"] == "VALUE_WRONG"


def test_symbol_key_ignores_separators_and_case() -> None:
    assert funnel.symbol_key("MW/U.4") == funnel.symbol_key("mw u 4")
    assert funnel.symbol_key("1MN") != funnel.symbol_key("2MN")


def test_reason_zone_passes_only_without_values_and_with_warning() -> None:
    zone = {"symbol": "2MN", "expected_reason": "ZONE_NOT_IN_DOCUMENT"}
    parse = {"warning_codes": ["ZONE_NOT_IN_DOCUMENT"], "zone_warning_codes": {"2MN": ["ZONE_NOT_IN_DOCUMENT"]}}
    assert funnel._section_code(zone, {"symbol": "2MN", "parameters": []}, parse) is None
    assert funnel._section_code(zone, {"symbol": "2MN", "parameters": [{"page": 1}]}, parse) == "ZONE_VALUES_RETURNED_FOR_ABSENT_ZONE"
    assert funnel._section_code(zone, None, {"warning_codes": [], "zone_warning_codes": {}}) == "ZONE_REASON_NOT_REPORTED"


# --- polecenie ---------------------------------------------------------------------------------------------


def test_cli_writes_reports_and_checks_determinism(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    json_path, md_path = tmp_path / "wynik.json", tmp_path / "wynik.md"
    code = cli_main(["--truth", str(CONTROL), "--mode", "v3", "--repeat", "2", "--json", str(json_path), "--markdown", str(md_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert "determinizm (2 biegi): identyczne" in out and "cały tor 3/10" in out
    report = json.loads(json_path.read_text("utf-8"))
    assert report["results"]["v3"]["funnel"]["end_to_end"]["k"] == 3
    assert "Lejek" in md_path.read_text("utf-8")


def test_cli_validate_only_and_invalid_truth(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["--truth", str(CONTROL), str(LIVE), "--validate-only"]) == 0
    broken = json.loads(CONTROL.read_text("utf-8"))
    broken["schema"] = "zły"
    path = tmp_path / "zly.json"
    path.write_text(json.dumps(broken), "utf-8")
    assert cli_main(["--truth", str(path)]) == 1
    assert "niespójna" in capsys.readouterr().err


def test_cli_reports_non_identical_runs(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from scripts import evaluate_mpzp_parcel_funnel as cli

    calls = iter(range(10))
    real = funnel.run_corpus

    def drifting(*args: Any, **kwargs: Any) -> dict[str, Any]:
        report = real(*args, **kwargs)
        report["determinism_digest"] = str(next(calls))
        return report

    monkeypatch.setattr(funnel, "run_corpus", drifting)
    assert cli.main(["--truth", str(CONTROL), "--mode", "v3", "--repeat", "2"]) == 2
    assert "RÓŻNE" in capsys.readouterr().out


# --- nagrania z 2026-11-25 (recorded/) --------------------------------------------------------------------


def test_recorded_responses_match_manifest_hashes() -> None:
    """Każde nagranie ma w manifeście URL z dozwolonego hosta, czas UTC i SHA-256 zgodny z plikiem; porażki mają status."""
    import hashlib
    from urllib.parse import urlsplit

    for channel, host in (("kimpzp", "mapy.geoportal.gov.pl"), ("ru", "rejestr-urbanistyczny.gov.pl")):
        base = funnel.FUNNEL_DIR / "recorded" / channel
        manifest = json.loads((base / "manifest.json").read_text("utf-8"))
        assert manifest["files"], channel
        for name, entry in manifest["files"].items():
            assert urlsplit(entry["request_url"]).hostname == host and entry["request_url"].startswith("https://")
            assert entry["fetched_at"].endswith("+00:00")
            assert entry["status"] in {"ok", "service_exception", "http_error", "transport_error", "too_large"}
            if "sha256" in entry:
                assert hashlib.sha256((base / name).read_bytes()).hexdigest() == entry["sha256"], name
            else:
                assert not (base / name).exists() and entry["status"] in {"transport_error", "too_large"}
