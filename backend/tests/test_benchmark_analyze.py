"""Skrypt badania wydajności (Task 27.2, BK-605): statystyki, CSV/JSON, odtwarzanie wykresów, liczenie żądań — offline."""

from __future__ import annotations

import json
import random
from collections import Counter
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import httpx
import pytest

from scripts import benchmark_analyze as bench

TRACE_COLD = json.dumps([["parcel_lookup", "uldk.example", 1, 120.0], ["isok_flood", "isok.example", 2, 300.0], ["pog_ru_discovery", "ru.example", 3, 90.0]])
TRACE_WARM = json.dumps([["parcel_lookup", "uldk.example", 1, 110.0]])


def _obs(**kwargs: Any) -> bench.Observation:
    base: dict[str, Any] = {"scenario": "cold", "mode": "live", "parcel_id": "246101_1.0056.155/3", "stratum": "local_pog", "seq": 1, "cache_state": "force_refresh", "http_status": 200, "client_ms": 1000.0}
    base.update(kwargs)
    return bench.Observation(**base)


# --- statystyki ---------------------------------------------------------------------------------------------------


def test_percentile_interpolates_and_handles_empty() -> None:
    assert bench.percentile([], 0.5) is None
    assert bench.percentile([10.0], 0.95) == 10.0
    assert bench.percentile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5
    assert bench.percentile([0.0, 100.0], 0.95) == 95.0


def test_latency_stats_ignores_missing_values_instead_of_counting_zero() -> None:
    stats = bench.latency_stats([100.0, None, 300.0])
    assert stats["n"] == 2 and stats["p50"] == 200.0 and stats["max"] == 300.0
    assert bench.latency_stats([None, None])["p50"] is None and bench.latency_stats([])["n"] == 0


def test_recommend_budget_uses_margin_over_p95_but_never_below_max() -> None:
    assert bench.recommend_budget_s({"p95": 10_000.0, "max": 11_000.0}) == 15.0
    assert bench.recommend_budget_s({"p95": 1_000.0, "max": 31_000.0}) == 35.0
    assert bench.recommend_budget_s({"p95": None, "max": None}) is None


# --- nagłówki -----------------------------------------------------------------------------------------------------


def test_parse_server_timing_with_quoted_description_and_app() -> None:
    parsed = bench.parse_server_timing('app;dur=812.5, geometry;dur=3.2;desc="n=1", mpzp_ocr;dur=44.0;desc="n=2, x"')
    assert parsed == {"app_ms": 812.5, "stages": {"geometry": {"ms": 3.2, "n": 1}, "mpzp_ocr": {"ms": 44.0, "n": 1}}}
    assert bench.parse_server_timing(None) is None and bench.parse_server_timing("") is None
    assert bench.parse_server_timing("x;dur=abc") == {"app_ms": None, "stages": {}}


def test_parse_upstream_trace_rejects_garbage() -> None:
    assert bench.parse_upstream_trace(TRACE_COLD)[1] == {"stage": "isok_flood", "host": "isok.example", "count": 2, "ms": 300.0}
    assert bench.parse_upstream_trace("not json") is None and bench.parse_upstream_trace('{"a":1}') is None
    assert bench.parse_upstream_trace("[]") == []


@pytest.mark.parametrize(
    ("status", "error", "expected"),
    [
        (200, None, "ok"),
        (304, None, "ok"),
        (404, None, "http_4xx"),
        (429, None, "rate_limited"),
        (503, None, "http_5xx"),
        (None, httpx.ReadTimeout("t"), "timeout"),
        (None, httpx.ConnectError("c"), "transport_error"),
        (200, None, "invalid_body"),
    ],
)
def test_classify_outcome(status: int | None, error: BaseException | None, expected: str) -> None:
    assert bench.classify_outcome(status, error, body_valid=expected != "invalid_body") == expected


# --- CSV i agregacja ----------------------------------------------------------------------------------------------


def test_observation_csv_roundtrip_keeps_nulls_and_json(tmp_path: Path) -> None:
    items = [
        _obs(upstream_requests=6, upstream_ms=510.0, server_ms=900.5, stages={"geometry": {"ms": 3.0, "n": 1}}, upstream=bench.parse_upstream_trace(TRACE_COLD), analysis_id=7, analysis_status="partial", response_bytes=1234),
        _obs(outcome="timeout", http_status=None, error_class="ReadTimeout", client_ms=180000.0),
    ]
    path = tmp_path / "o.csv"
    bench.write_observations(path, items)
    loaded = bench.read_observations(path)
    assert loaded == items
    assert loaded[1].upstream_requests is None and loaded[1].stages is None  # brak pomiaru != 0
    with pytest.raises(bench.BenchmarkError):
        bench.read_observations(tmp_path / "missing.csv")


def test_summary_counts_errors_separately_and_keeps_them_in_all_latency() -> None:
    items = [_obs(client_ms=1000.0, upstream_requests=5), _obs(client_ms=3000.0, upstream_requests=7), _obs(outcome="timeout", http_status=None, client_ms=180000.0)]
    row = next(r for r in bench.summarize(items) if r["scope"] == "all")
    assert (row["n"], row["n_ok"], row["n_error"]) == (3, 2, 1)
    assert row["errors"] == {"timeout": 1}
    assert row["client_ms_ok"]["max"] == 3000.0 and row["client_ms_all"]["max"] == 180000.0
    assert row["upstream_requests"] == {"n": 2, "min": 5, "p50": 6.0, "max": 7, "total": 12}
    assert row["upstream_excluding_lookup"]["n"] == 0  # bez śladu brak pomiaru, nie zero
    traced = _obs(upstream=bench.parse_upstream_trace(TRACE_COLD), upstream_requests=6)
    assert bench.upstream_excluding_lookup(traced) == 5 and bench.upstream_excluding_lookup(_obs()) is None


def test_summary_has_stratum_and_parcel_scopes() -> None:
    items = [_obs(), _obs(parcel_id="146510_8.0502.1/3", stratum="external")]
    scopes = {(r["scope"], r["group"]) for r in bench.summarize(items)}
    assert ("stratum", "local_pog") in scopes and ("stratum", "external") in scopes and ("parcel", "146510_8.0502.1/3") in scopes


def test_process_cold_samples_are_a_separate_scope_and_legacy_labels_are_normalised() -> None:
    items = [
        _obs(note="process_cold", client_ms=5000.0),
        _obs(cache_state="restart+force_refresh", client_ms=6000.0),  # etykieta z wcześniejszego przebiegu
        _obs(seq=2, client_ms=1000.0),
    ]
    rows = {(r["scope"], r["group"]): r for r in bench.summarize(items) if r["scenario"] == "cold"}
    assert rows[("all", "all")]["n"] == 3 and rows[("process", "restarted_first_sample")]["n"] == 2
    assert rows[("process", "repeated_samples")]["client_ms_ok"]["p50"] == 1000.0
    assert not any(r["cache_state"] == "restart+force_refresh" for r in bench.summarize(items))


def test_stage_decomposition_attributes_upstream_requests_to_stages() -> None:
    items = [
        _obs(stages={"isok_flood": {"ms": 300.0, "n": 1}, "geometry": {"ms": 2.0, "n": 1}}, upstream=bench.parse_upstream_trace(TRACE_COLD), upstream_requests=6),
        _obs(stages={"isok_flood": {"ms": 500.0, "n": 1}}, upstream=bench.parse_upstream_trace(TRACE_COLD), upstream_requests=6),
    ]
    rows = {r["stage"]: r for r in bench.stage_decomposition(items)}
    assert rows["isok_flood"]["median_ms"] == 400.0 and rows["isok_flood"]["kind"] == "external"
    assert rows["isok_flood"]["upstream_requests_median"] == 2.0
    assert rows["geometry"]["n_observations"] == 1 and rows["geometry"]["n_total"] == 2 and rows["geometry"]["kind"] == "cpu"


def test_pog_budget_counts_only_pog_ru_stages() -> None:
    items = [_obs(upstream=bench.parse_upstream_trace(TRACE_COLD), upstream_requests=6)]
    rows = bench.pog_budget_rows(items, budget=6)
    assert rows[0]["requests_max"] == 3 and rows[0]["within_budget"] is True
    assert bench.pog_budget_rows(items, budget=2)[0]["within_budget"] is False
    assert bench.pog_budget_rows(items, budget=None)[0]["within_budget"] is None


def test_single_flight_rows_sum_upstream_over_concurrent_requests() -> None:
    items = [
        _obs(scenario="single_flight", cache_state="singleflight_on", note="r1", seq=i, upstream_requests=n, analysis_id=9)
        for i, n in ((1, 12), (2, 0), (3, 0))
    ] + [
        _obs(scenario="single_flight", cache_state="singleflight_off", note="r1", seq=i, upstream_requests=12, analysis_id=20 + i)
        for i in (1, 2, 3)
    ]
    rows = {r["variant"]: r for r in bench.single_flight_rows(items)}
    assert rows["singleflight_on"]["upstream_total"] == 12 and rows["singleflight_on"]["distinct_analysis_ids"] == 1
    assert rows["singleflight_off"]["upstream_total"] == 36 and rows["singleflight_off"]["distinct_analysis_ids"] == 3


# --- wykresy i odtwarzanie ----------------------------------------------------------------------------------------


def _sample_observations() -> list[bench.Observation]:
    stages = {"isok_flood": {"ms": 300.0, "n": 1}, "pog_local_release": {"ms": 20.0, "n": 1}}
    items: list[bench.Observation] = []
    for parcel, stratum in (("246101_1.0056.155/3", "local_pog"), ("146510_8.0502.1/3", "external")):
        for seq, ms in enumerate((9000.0, 11000.0, 10000.0), start=1):
            items.append(_obs(parcel_id=parcel, stratum=stratum, seq=seq, client_ms=ms, upstream_requests=6, stages=stages, upstream=bench.parse_upstream_trace(TRACE_COLD), response_bytes=50000, analysis_status="partial", analysis_id=seq))
        for seq in (1, 2):
            items.append(_obs(scenario="warm", parcel_id=parcel, stratum=stratum, seq=seq, cache_state="cache_hit", client_ms=300.0, upstream_requests=1, upstream=bench.parse_upstream_trace(TRACE_WARM)))
        items.append(_obs(scenario="pdf", parcel_id=parcel, stratum=stratum, cache_state="snapshot", client_ms=2500.0, response_bytes=400000, upstream_requests=0, upstream=[], stages={"report_pdf_render": {"ms": 2000.0, "n": 1}}))
    items.append(_obs(outcome="timeout", http_status=None, client_ms=180000.0))
    for state, cache, ms in (("first_request", "MISS", 80.0), ("repeat_request", "HIT", 5.0), ("revalidate_304", "HIT", 3.0)):
        items.append(_obs(scenario="mvt", parcel_id="246101_1.0056.155/3", cache_state=state, tile_cache=cache, client_ms=ms, response_bytes=0 if "304" in state else 9000, tile="13/1/1"))
    for variant, totals in (("singleflight_on", (6, 0, 0)), ("singleflight_off", (6, 6, 6))):
        for seq, count in enumerate(totals, start=1):
            items.append(_obs(scenario="single_flight", cache_state=variant, note="r1", seq=seq, upstream_requests=count, analysis_id=1 if variant.endswith("on") else seq))
    return items


META = {"label": "test", "mode": "live", "seed": 1, "started_at": "2026-12-10T10:00:00Z", "conditions": {"ru_pog_request_budget": 6}, "not_measured": [{"scenario": "async_analysis", "reason": "brak #338"}]}


def test_outputs_are_complete_and_charts_are_valid_svg(tmp_path: Path) -> None:
    items = _sample_observations()
    bench.write_observations(tmp_path / bench.OBSERVATIONS_FILE, items)
    results = bench.write_outputs(tmp_path, items, META)
    for name in (bench.RESULTS_FILE, bench.SUMMARY_CSV_FILE, bench.STAGES_CSV_FILE, bench.SUMMARY_MD_FILE):
        assert (tmp_path / name).stat().st_size > 0
    charts = sorted(path.name for path in tmp_path.glob("chart-*.svg"))
    assert charts == ["chart-analyze-latency.svg", "chart-mvt-tiles.svg", "chart-pdf-latency.svg", "chart-single-flight.svg", "chart-stage-decomposition.svg"]
    for path in tmp_path.glob("chart-*.svg"):
        ET.fromstring(path.read_text(encoding="utf-8"))  # poprawny XML
    assert results["counts"]["errors"] == 1 and "timeout" in (tmp_path / bench.SUMMARY_MD_FILE).read_text(encoding="utf-8")
    assert "brak #338" in (tmp_path / bench.SUMMARY_MD_FILE).read_text(encoding="utf-8")
    assert results["time_budget_recommendations"]["cold:force_refresh"]["recommended_budget_s"] == 20.0


def test_report_mode_regenerates_identical_artifacts_from_csv_and_json_alone(tmp_path: Path) -> None:
    source = tmp_path / "run"
    bench.write_observations(source / bench.OBSERVATIONS_FILE, _sample_observations())
    bench.write_outputs(source, _sample_observations(), META)
    names = [bench.RESULTS_FILE, bench.SUMMARY_CSV_FILE, bench.STAGES_CSV_FILE, bench.SUMMARY_MD_FILE, "chart-analyze-latency.svg", "chart-stage-decomposition.svg"]
    original = {name: (source / name).read_bytes() for name in names}
    for name in list((source).glob("chart-*.svg")) + [source / bench.SUMMARY_MD_FILE, source / bench.SUMMARY_CSV_FILE]:
        name.unlink()
    assert bench.main(["report", "--input-dir", str(source)]) == bench.EXIT_OK
    assert {name: (source / name).read_bytes() for name in names} == original
    copy = tmp_path / "copy"
    bench.regenerate(source, copy)
    assert (copy / bench.OBSERVATIONS_FILE).read_bytes() == (source / bench.OBSERVATIONS_FILE).read_bytes()
    assert (copy / "chart-analyze-latency.svg").read_bytes() == original["chart-analyze-latency.svg"]


def test_report_without_inputs_is_a_usage_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert bench.main(["report", "--input-dir", str(tmp_path)]) == bench.EXIT_USAGE
    assert "Brak pliku wyniku" in capsys.readouterr().err


def test_svg_chart_handles_missing_values_and_linear_scale() -> None:
    svg = bench.svg_grouped_hbars("t & <u>", "s", [("a", [("p50", None), ("p95", 10.0)]), ("b", [("p50", 5.0), ("p95", 20.0)])], unit="ms")
    ET.fromstring(svg)
    assert "brak danych" in svg and "t &amp; &lt;u&gt;" in svg
    ET.fromstring(bench.svg_grouped_hbars("empty", "s", [], unit="ms", log_scale=True))


# --- wybór działek, kafle -----------------------------------------------------------------------------------------


def test_default_parcels_are_fixed_and_strata_follow_the_demo_communes() -> None:
    assert bench.select_parcels(None, None, None, seed=1) == list(bench.DEFAULT_PARCELS)
    assert bench.select_parcels(["a_b"], None, None, seed=1) == ["a_b"]
    assert [bench.stratum_of(p) for p in bench.DEFAULT_PARCELS] == ["local_pog", "local_pog", "external", "external"]


def test_random_parcels_are_deterministic_for_a_seed(tmp_path: Path) -> None:
    manifest = tmp_path / "m.json"
    manifest.write_text(json.dumps({"cases": [{"parcel_identifier": f"146510_8.0502.{i}"} for i in range(20)]}), encoding="utf-8")
    first = bench.select_parcels(None, manifest, 5, seed=7)
    assert first == bench.select_parcels(None, manifest, 5, seed=7) and len(set(first)) == 5
    assert first != bench.select_parcels(None, manifest, 5, seed=8)
    with pytest.raises(bench.BenchmarkError):
        bench.select_parcels(None, manifest, 50, seed=1)
    with pytest.raises(bench.BenchmarkError):
        bench.select_parcels(None, tmp_path / "none.json", 2, seed=1)


def test_tile_math_and_neighbours() -> None:
    assert bench.tile_xy(0.0, 0.0, 1) == (1, 1)
    assert bench.tile_xy(-180.0, 85.0, 3) == (0, 0)
    x, y = bench.tile_xy(19.94, 50.06, 13)
    tiles = bench.neighbour_tiles(x, y, 13, random.Random(1), count=3)
    assert tiles[0] == (x, y) and len(set(tiles)) == 3
    assert all(abs(tx - x) <= 1 and abs(ty - y) <= 1 for tx, ty in tiles)
    assert tiles == bench.neighbour_tiles(x, y, 13, random.Random(1), count=3)
    assert bench.geojson_center({"type": "Polygon", "coordinates": [[[10.0, 50.0], [12.0, 50.0], [12.0, 52.0]]]}) == (11.0, 51.0)
    assert bench.geojson_center({"coordinates": []}) is None
    feature = {"type": "Feature", "geometry": {"type": "MultiPolygon", "coordinates": [[[[10.0, 50.0], [12.0, 50.0], [12.0, 52.0]]]]}}
    assert bench.geojson_center(feature) == (11.0, 51.0)  # kształt zwracany przez API


def test_observations_are_appended_incrementally_so_an_aborted_run_keeps_them(tmp_path: Path) -> None:
    path = tmp_path / "o.csv"
    bench.append_observation(path, _obs(seq=1))
    bench.append_observation(path, _obs(seq=2, outcome="timeout", http_status=None))
    loaded = bench.read_observations(path)
    assert [item.seq for item in loaded] == [1, 2] and loaded[1].outcome == "timeout"


def test_counters_delta_never_turns_missing_counters_into_zero() -> None:
    assert bench.counters_delta(None, {"a": 1}) is None
    assert bench.counters_delta({"a": 1, "b": 5}, {"a": 4, "b": 5, "c": 2}) == {"a": 3, "c": 2}


# --- pomiar przez HTTP na atrapie backendu ------------------------------------------------------------------------


class FakeBackend:
    """Atrapa backendu: liczniki żądań wychodzących jak w ``app.core.timing`` (nagłówki), cache w pamięci."""

    def __init__(self, *, fail_pdf: bool = False) -> None:
        self.cached: set[str] = set()
        self.tiles: set[str] = set()
        self.fail_pdf = fail_pdf

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/health/ready":
            return httpx.Response(200, json={"status": "ok"})
        if path == "/health/upstream":
            return httpx.Response(200, json={"counters": {"analysis_singleflight.leader": 3}})
        if path == "/analyze":
            identifier = json.loads(request.content)["parcel_identifier"]
            force = request.url.params.get("force_refresh") == "true"
            hit = identifier in self.cached and not force
            self.cached.add(identifier)
            trace = TRACE_WARM if hit else TRACE_COLD
            body = {"status": "partial", "analysis_id": 5, "access_token": "SECRET-TOKEN", "parcel": {"geometry_geojson": {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[19.9, 50.0], [20.0, 50.1], [19.9, 50.1]]]}}}}
            return httpx.Response(200, json=body, headers={"server-timing": 'app;dur=500.0, geometry;dur=2.0;desc="n=1"', "x-upstream-requests": "1" if hit else "6", "x-upstream-trace": trace})
        if path.startswith("/report/"):
            if self.fail_pdf:
                return httpx.Response(500, json={"error": "X"})
            assert request.headers["x-analysis-token"] == "SECRET-TOKEN"
            return httpx.Response(200, content=b"%PDF" + b"0" * 1000, headers={"content-type": "application/pdf", "server-timing": "app;dur=900.0", "x-upstream-requests": "0", "x-upstream-trace": "[]"})
        if path == "/api/v1/map/pog/state":
            return httpx.Response(200, json={"state_id": 4})
        if path.endswith(".mvt"):
            etag = '"abc"'
            if request.headers.get("if-none-match") == etag:
                return httpx.Response(304, headers={"etag": etag, "x-tile-cache": "HIT"})
            state = "HIT" if path in self.tiles else "MISS"
            self.tiles.add(path)
            return httpx.Response(200, content=b"m" * 300, headers={"etag": etag, "x-tile-cache": state, "x-pog-tile-features": "7"})
        if path == "/api/v1/search/addresses":
            return httpx.Response(200, json={"results": [{"label": "x"}], "total_returned": 1})
        return httpx.Response(404, json={"error": "NOT_FOUND"})


def _patch_client(monkeypatch: pytest.MonkeyPatch, backend: FakeBackend) -> None:
    real = httpx.Client

    def factory(**kwargs: Any) -> httpx.Client:
        kwargs.pop("transport", None)
        return real(transport=httpx.MockTransport(backend), **kwargs)

    monkeypatch.setattr(httpx, "Client", factory)


def test_full_run_on_a_fake_backend_measures_every_scenario(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _patch_client(monkeypatch, FakeBackend())
    out = tmp_path / "out"
    code = bench.main(
        [
            "run", "--base-url", "http://fake.test", "--output-dir", str(out), "--samples", "2", "--pause-seconds", "0", "--seed", "5",
            "--parcels", "246101_1.0056.155/3,146510_8.0502.1/3", "--no-singleflight-url", "http://fake-off.test", "--admin-key", "k", "--ru-pog-budget", "6",
            "--note", "atrapa", "--shuffle",
        ]
    )
    assert code == bench.EXIT_OK
    assert json.loads(capsys.readouterr().out)["errors"] == 0
    results = json.loads((out / bench.RESULTS_FILE).read_text(encoding="utf-8"))
    by_scenario = results["counts"]["by_scenario"]
    assert by_scenario["cold"] == 4 and by_scenario["warm"] == 4 and by_scenario["pdf"] == 4 and by_scenario["address"] == 4
    assert by_scenario["single_flight"] == 12 and by_scenario["mvt"] > 0
    warm = next(r for r in results["summary"] if r["scenario"] == "warm" and r["scope"] == "all")
    assert warm["upstream_requests"]["max"] == 1  # tylko identyfikacja działki; reszta z cache
    assert warm["upstream_excluding_lookup"] == {"n": 4, "min": 0, "max": 0, "total": 0}
    cold = next(r for r in results["summary"] if r["scenario"] == "cold" and r["scope"] == "all")
    assert cold["upstream_requests"]["min"] == 6
    assert results["pog_budget"][0]["within_budget"] is True
    assert results["meta"]["conditions"]["instrumented"] is True and results["meta"]["counters_before"] == {"analysis_singleflight.leader": 3}
    assert results["meta"]["counters_delta"] == {}
    assert any(item["scenario"] == "async_analysis" for item in results["meta"]["not_measured"])
    tile_states = {r["cache_state"]: r.get("tile_cache") for r in results["summary"] if r["scenario"] == "mvt" and r["scope"] == "all"}
    # Obie działki atrapy mają tę samą geometrię, więc część „pierwszych” żądań trafia w cache: o stanie decyduje nagłówek, nie kolejność.
    assert sum(tile_states["first_request"].values()) == 18 and tile_states["first_request"]["MISS"] == 15
    assert tile_states["revalidate_304"] == {"HIT": 18}
    csv_text = (out / bench.OBSERVATIONS_FILE).read_text(encoding="utf-8")
    assert "SECRET-TOKEN" not in csv_text and "SECRET-TOKEN" not in (out / bench.RESULTS_FILE).read_text(encoding="utf-8")
    assert sorted(path.name for path in out.glob("chart-*.svg"))


class FlakyBackend(FakeBackend):
    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/search/addresses":
            raise httpx.ReadTimeout("slow", request=request)
        return super().__call__(request)


def test_errors_and_timeouts_are_kept_as_observations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_client(monkeypatch, FlakyBackend(fail_pdf=True))
    out = tmp_path / "out"
    code = bench.main(["run", "--base-url", "http://fake.test", "--output-dir", str(out), "--samples", "1", "--pause-seconds", "0", "--scenarios", "pdf,address", "--parcels", "246101_1.0056.155/3"])
    assert code == bench.EXIT_FAILED  # błędy => niezerowy kod, ale wynik jest zapisany w całości
    observations = bench.read_observations(out / bench.OBSERVATIONS_FILE)
    outcomes = Counter((item.scenario, item.outcome) for item in observations)
    assert outcomes[("pdf", "http_5xx")] == 1 and outcomes[("address", "timeout")] == 2
    results = json.loads((out / bench.RESULTS_FILE).read_text(encoding="utf-8"))
    address = next(r for r in results["summary"] if r["scenario"] == "address" and r["scope"] == "all")
    assert address["n_ok"] == 0 and address["n_error"] == 2 and address["client_ms_all"]["n"] == 2 and address["client_ms_ok"]["p50"] is None


def test_unknown_scenario_and_bad_arguments_are_usage_errors(capsys: pytest.CaptureFixture[str]) -> None:
    assert bench.main(["run", "--base-url", "http://x", "--output-dir", "/tmp/x", "--scenarios", "nope"]) == bench.EXIT_USAGE
    assert "Nieznane scenariusze" in capsys.readouterr().err
    assert bench.main(["run", "--base-url", "http://x", "--output-dir", "/tmp/x", "--samples", "0"]) == bench.EXIT_USAGE


def test_backend_without_timing_headers_is_reported_as_not_measured_not_zero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health/ready":
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"status": "complete", "analysis_id": 1, "access_token": "t"})

    _patch_client(monkeypatch, handler)  # type: ignore[arg-type]
    out = tmp_path / "out"
    assert bench.main(["run", "--base-url", "http://fake.test", "--output-dir", str(out), "--samples", "1", "--pause-seconds", "0", "--scenarios", "cold", "--parcels", "246101_1.0056.155/3"]) == bench.EXIT_OK
    results = json.loads((out / bench.RESULTS_FILE).read_text(encoding="utf-8"))
    cold = next(r for r in results["summary"] if r["scenario"] == "cold" and r["scope"] == "all")
    assert cold["upstream_requests"]["n"] == 0 and cold["upstream_requests"]["total"] is None
    assert any(item["scenario"] == "upstream_requests_and_stages" for item in results["meta"]["not_measured"])
    assert results["stages"] == []
