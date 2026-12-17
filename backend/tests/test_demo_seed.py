"""Zasilenie demo (AU-014): plan, orkiestracja kroków, kody wyjścia, idempotencja i kontrola przez API — bez sieci i bazy."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Sequence
from typing import Any

import httpx
import pytest

from app.demo_seed import __main__ as cli
from app.demo_seed.adapters import HttpApi, subprocess_runner
from app.demo_seed.plan import DEMO_COMMUNES, DemoCommune, covers, merge_address_scopes, terc_arguments
from app.demo_seed.runner import (
    ADDRESS_SOURCE_ID,
    ApiError,
    CommandResult,
    SeedOptions,
    check_address_formats,
    parse_last_json,
    run_demo_seed,
    seed_addresses,
    seed_pog,
    verify,
)

BIELSKO = DEMO_COMMUNES[0]


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


class FakeApi:
    """Atrapa API: zachowuje się jak backend po poprawnym zasileniu, z możliwością psucia wybranych odpowiedzi."""

    def __init__(self, communes: Sequence[DemoCommune] = DEMO_COMMUNES) -> None:
        self.communes = list(communes)
        self.calls: list[tuple[str, dict[str, Any] | None]] = []
        self.fail: set[str] = set()
        self.address_ready = True
        self.address_scopes: list[str] = [c.teryt for c in communes]
        self.imported = {c.terc for c in communes}
        self.map_ready = True
        self.source_id = ADDRESS_SOURCE_ID
        self.health_failures = 0

    def _by_terc(self, terc: str) -> DemoCommune:
        return next(c for c in self.communes if c.terc == terc)

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:  # noqa: C901
        self.calls.append((path, params))
        if any(path.startswith(prefix) for prefix in self.fail):
            raise ApiError(f"{path}: HTTP 503")
        if path == "/health/ready":
            if self.health_failures:
                self.health_failures -= 1
                raise ApiError("down")
            return {"status": "ok"}
        if path == "/api/v1/map/pog/state":
            return {
                "state_id": 7,
                "act_count": len(self.imported),
                "map_ready": self.map_ready,
                "coverage_areas": [{"teryt": c.terc + "1", "act_id": 1} for c in self.communes if c.terc in self.imported],
            }
        if path.startswith("/api/v1/coverage/pog/commune/"):
            terc = path.rsplit("/", 1)[1]
            status = "imported" if terc in self.imported else "in_ru_not_imported"
            return {"terc": terc, "status": status, "detail": "d"}
        if path == "/api/v1/coverage/pog":
            commune = next(c for c in self.communes if c.name == params["q"])  # type: ignore[index]
            acts = [{"zone_count": 10}] if commune.terc in self.imported else []
            return {"communes": [{"terc": commune.terc, "imported_acts": acts}]}
        if path == "/api/v1/search/addresses/status":
            return {"ready": self.address_ready, "scopes": self.address_scopes, "entry_count": 123, "version_label": "sln-x"}
        if path == "/api/v1/search/addresses":
            return {"results": self._search(str(params["q"]), params.get("types"))}  # type: ignore[index]
        raise AssertionError(path)

    def _search(self, query: str, types: str | None) -> list[dict[str, Any]]:
        city = next((c.city for c in self.communes if c.city.casefold() in query.casefold()), None)
        if city is None:
            return []
        item = {
            "address_parts": {"city": city, "street": "Cieszyńska", "house_number": "12"},
            "source": {"source_id": self.source_id},
        }
        if types == "house_number":
            return [{"address_parts": {"city": city, "street": None, "house_number": "1"}, "source": {"source_id": self.source_id}}, item]
        return [item]


def _runner(pog_exit: int = 0, address_exit: int = 0, address_status: str = "published") -> tuple[Any, list[list[str]]]:
    calls: list[list[str]] = []

    def run(arguments: Sequence[str]) -> CommandResult:
        calls.append(list(arguments))
        if "pog-national" in arguments:
            return CommandResult(pog_exit, json.dumps({"status": "succeeded", "plan": {"to_import": 3}, "counts": {"succeeded": 3}}))
        return CommandResult(address_exit, "ostrzeżenie\n" + json.dumps({"status": address_status, "release_id": 5}))

    return run, calls


def _seed(api: FakeApi, run: Any, options: SeedOptions = SeedOptions()) -> tuple[int, dict[str, Any], list[str]]:
    messages: list[str] = []
    code, summary = run_demo_seed(
        DEMO_COMMUNES, options, run_command=run, api=api, emit=messages.append, clock=Clock(), sleep=lambda _s: None
    )
    return code, summary, messages


# --- plan -------------------------------------------------------------------------------------------------------


def test_demo_communes_are_three_to_five_with_consistent_codes() -> None:
    assert 3 <= len(DEMO_COMMUNES) <= 5
    assert BIELSKO.terc == "246101" and BIELSKO.teryt == "2461011"
    assert len({c.terc for c in DEMO_COMMUNES}) == len(DEMO_COMMUNES)


def test_warsaw_is_in_the_demo_plan_with_consistent_codes() -> None:
    """D-19 (#389): Warszawa jest gminą demo; Cieszyn i Sejny zostają w planie."""
    by_terc = {c.terc: c for c in DEMO_COMMUNES}

    warsaw = by_terc["146501"]
    assert warsaw.teryt == "1465011" and warsaw.name == "Warszawa" and warsaw.city == "Warszawa"
    assert {"240301", "200901"} <= set(by_terc)
    assert covers("1465", warsaw.teryt) and not covers("2461", warsaw.teryt)


def test_seed_addresses_syncs_the_warsaw_scope_with_the_other_demo_scopes() -> None:
    scopes = [c.teryt for c in DEMO_COMMUNES]
    assert "1465011" in scopes

    synced, missing = merge_address_scopes([], scopes)

    assert synced == scopes and missing == scopes


@pytest.mark.parametrize(("terc", "teryt"), [("24610", "2461011"), ("246101", "246101"), ("246101", "2462011"), ("24610a", "24610a1")])
def test_commune_rejects_inconsistent_codes(terc: str, teryt: str) -> None:
    with pytest.raises(ValueError):
        DemoCommune(terc, teryt, "x", "x", "x")


def test_terc_arguments_repeat_flag_per_commune() -> None:
    assert terc_arguments(DEMO_COMMUNES) == ["--terc", "246101", "--terc", "026201", "--terc", "146501", "--terc", "240301", "--terc", "200901"]


def test_covers_is_prefix_based() -> None:
    assert covers("24", "2461011") and covers("2461", "2461011") and covers("2461011", "2461011")
    assert not covers("26", "2461011")


def test_merge_scopes_keeps_existing_and_adds_only_missing() -> None:
    assert merge_address_scopes([], ["2461011", "0262011"]) == (["2461011", "0262011"], ["2461011", "0262011"])
    assert merge_address_scopes(["24", "14"], ["2461011", "0262011"]) == (["24", "14", "0262011"], ["0262011"])
    assert merge_address_scopes(["24", "02"], ["2461011", "0262011"]) == (["24", "02"], [])


# --- parsowanie i kroki -----------------------------------------------------------------------------------------


def test_parse_last_json_ignores_noise_and_non_objects() -> None:
    assert parse_last_json('szum\n{"a": 1}\n[1]\nnie json\n') == {"a": 1}
    assert parse_last_json("") == {}
    assert parse_last_json("[1, 2]") == {}


@pytest.mark.parametrize(("code", "status"), [(0, "ok"), (3, "incomplete"), (1, "failed"), (2, "failed")])
def test_seed_pog_maps_exit_codes(code: int, status: str) -> None:
    run, calls = _runner(pog_exit=code)
    result = seed_pog(DEMO_COMMUNES, run, lambda _m: None, Clock())
    assert result.status == status and result.detail["exit_code"] == code
    assert calls[0][:4] == ["python", "-m", "app.modules.imports", "pog-national"]
    assert calls[0].count("--terc") == 5 and "200901" in calls[0] and "146501" in calls[0]


def test_seed_addresses_imports_when_index_is_empty() -> None:
    api = FakeApi()
    api.address_ready = False
    run, calls = _runner()
    result = seed_addresses(DEMO_COMMUNES, run, api, lambda _m: None, Clock())
    assert result.status == "ok" and result.detail["release_status"] == "published"
    args = calls[0]
    assert args[3:6] == ["sync", "--mode", "full"]
    assert [args[i + 1] for i, v in enumerate(args) if v == "--scope"] == ["2461011", "0262011", "1465011", "2403011", "2009011"]


def test_seed_addresses_skips_when_active_release_covers_demo() -> None:
    api = FakeApi()
    api.address_scopes = ["24", "02", "14", "20"]
    run, calls = _runner()
    result = seed_addresses(DEMO_COMMUNES, run, api, lambda _m: None, Clock())
    assert result.status == "skipped" and result.detail["reason"] == "already_covered" and calls == []


def test_seed_addresses_never_narrows_an_existing_wider_index() -> None:
    api = FakeApi()
    api.address_scopes = ["24"]
    run, calls = _runner()
    result = seed_addresses(DEMO_COMMUNES, run, api, lambda _m: None, Clock())
    assert result.status == "ok"
    assert [calls[0][i + 1] for i, v in enumerate(calls[0]) if v == "--scope"] == ["24", "0262011", "1465011", "2009011"]


def test_seed_addresses_fails_on_nonzero_exit_or_unknown_release_status() -> None:
    api = FakeApi()
    api.address_ready = False
    assert seed_addresses(DEMO_COMMUNES, _runner(address_exit=1)[0], api, lambda _m: None, Clock()).status == "failed"
    assert seed_addresses(DEMO_COMMUNES, _runner(address_status="weird")[0], api, lambda _m: None, Clock()).status == "failed"


def test_seed_addresses_reports_unreachable_status_endpoint() -> None:
    api = FakeApi()
    api.fail = {"/api/v1/search/addresses/status"}
    result = seed_addresses(DEMO_COMMUNES, _runner()[0], api, lambda _m: None, Clock())
    assert result.status == "failed" and "status indeksu" in result.detail["error"]


# --- kontrola przez API -----------------------------------------------------------------------------------------


def test_verify_passes_for_complete_data_and_checks_both_address_formats() -> None:
    api = FakeApi()
    checks = verify(DEMO_COMMUNES, api, lambda _m: None)
    assert all(c.ok for c in checks), [c for c in checks if not c.ok]
    queries = [p["q"] for path, p in api.calls if path == "/api/v1/search/addresses" and p.get("types") is None]
    assert "Bielsko-Biała, Cieszyńska 12" in queries and "Cieszyńska 12 Bielsko-Biała" in queries


def test_verify_flags_commune_without_local_pog() -> None:
    api = FakeApi()
    api.imported.discard("026201")
    bad = [c for c in verify(DEMO_COMMUNES, api, lambda _m: None) if not c.ok]
    assert [c.name for c in bad] == ["pog:026201"] and "in_ru_not_imported" in bad[0].detail


def test_verify_flags_imported_commune_without_zones_or_map_area() -> None:
    api = FakeApi()
    original = api.get_json

    def patched(path: str, params: dict[str, Any] | None = None) -> Any:
        body = original(path, params)
        if path == "/api/v1/coverage/pog" and params["q"] == "Legnica":  # type: ignore[index]
            body["communes"][0]["imported_acts"] = [{"zone_count": 0}]
        if path == "/api/v1/map/pog/state":
            body["coverage_areas"] = [a for a in body["coverage_areas"] if not a["teryt"].startswith("200901")]
        return body

    api.get_json = patched  # type: ignore[method-assign]
    bad = {c.name: c.detail for c in verify(DEMO_COMMUNES, api, lambda _m: None) if not c.ok}
    assert "bez stref" in bad["pog:026201"] and "nie zawiera obszaru" in bad["pog:200901"]


def test_verify_flags_map_not_ready_and_unreachable_apis() -> None:
    api = FakeApi()
    api.map_ready = False
    assert not next(c for c in verify(DEMO_COMMUNES, api, lambda _m: None) if c.name == "pog:state").ok
    broken = FakeApi()
    broken.fail = {"/api/v1/map/pog/state", "/api/v1/coverage", "/api/v1/search"}
    checks = verify(DEMO_COMMUNES, broken, lambda _m: None)
    assert not any(c.ok for c in checks) and len(checks) == 1 + 5 + 1 + 5


def test_verify_flags_index_not_ready_or_missing_scope() -> None:
    api = FakeApi()
    api.address_ready = False
    assert "nie jest gotowy" in next(c for c in verify(DEMO_COMMUNES, api, lambda _m: None) if c.name == "address:index").detail
    api = FakeApi()
    api.address_scopes = ["2461011"]
    detail = next(c for c in verify(DEMO_COMMUNES, api, lambda _m: None) if c.name == "address:index").detail
    assert "0262011" in detail and "2009011" in detail


def test_address_check_rejects_results_from_fallback_source() -> None:
    api = FakeApi()
    api.source_id = "emuia_uug"
    checks = check_address_formats(BIELSKO, api)
    assert len(checks) == 2 and not any(c.ok for c in checks)
    assert all("lokalnego indeksu" in c.detail for c in checks)


def test_address_check_fails_without_street_sample() -> None:
    api = FakeApi()
    api._search = lambda query, types: []  # type: ignore[method-assign]
    [check] = check_address_formats(BIELSKO, api)
    assert not check.ok and "brak adresów" in check.detail


def test_address_check_reports_search_error_in_second_step() -> None:
    api = FakeApi()
    original = api.get_json
    state = {"n": 0}

    def flaky(path: str, params: dict[str, Any] | None = None) -> Any:
        if path == "/api/v1/search/addresses":
            state["n"] += 1
            if state["n"] == 2:
                raise ApiError("HTTP 503")
        return original(path, params)

    api.get_json = flaky  # type: ignore[method-assign]
    checks = check_address_formats(BIELSKO, api)
    assert [c.ok for c in checks] == [False, True]


# --- przebieg całości i kody wyjścia ----------------------------------------------------------------------------


def test_full_run_succeeds_and_summary_has_timings() -> None:
    api = FakeApi()
    api.address_ready = False
    base, calls = _runner()

    def run(arguments: Sequence[str]) -> CommandResult:
        if "sync" in arguments:
            api.address_ready = True  # po imporcie indeks jest gotowy
        return base(arguments)

    code, summary, messages = _seed(api, run)
    assert code == 0 and summary["status"] == "ready" and summary["exit_code"] == 0
    assert set(summary["steps"]) == {"pog", "address"} and summary["total_seconds"] > 0
    assert len(calls) == 2 and messages[-1].startswith("[demo] GOTOWE")
    assert all(c["ok"] for c in summary["verification"]["checks"])


def test_second_run_is_idempotent_and_does_not_reimport_addresses() -> None:
    api = FakeApi()
    run, calls = _runner()
    code, summary, _ = _seed(api, run)
    assert code == 0 and summary["steps"]["address"]["status"] == "skipped"
    assert sum("pog-national" in c for c in calls) == 1  # polecenie POG jest przyrostowe, ale zawsze wywoływane


def test_incomplete_pog_import_exits_3_even_when_checks_fail() -> None:
    api = FakeApi()
    api.imported.clear()
    code, summary, messages = _seed(api, _runner(pog_exit=3)[0])
    assert code == 3 and summary["status"] == "incomplete" and summary["steps"]["pog"]["status"] == "incomplete"
    assert messages[-1].startswith("[demo] NIEPEŁNE")


def test_failed_step_exits_1() -> None:
    code, summary, _ = _seed(FakeApi(), _runner(pog_exit=1)[0])
    assert code == 1 and summary["status"] == "failed"


def test_failed_check_with_complete_steps_exits_1() -> None:
    api = FakeApi()
    api.imported.discard("246101")
    code, summary, _ = _seed(api, _runner()[0])
    assert code == 1 and any(not c["ok"] for c in summary["verification"]["checks"])


def test_verify_only_and_skip_flags_do_not_run_commands() -> None:
    run, calls = _runner()
    assert _seed(FakeApi(), run, SeedOptions(verify_only=True))[0] == 0 and calls == []
    assert _seed(FakeApi(), run, SeedOptions(skip_pog=True))[0] == 0 and all("pog-national" not in c for c in calls)
    calls.clear()
    assert _seed(FakeApi(), run, SeedOptions(skip_address=True))[0] == 0 and len(calls) == 1


def test_waits_for_api_then_gives_up_with_clear_error() -> None:
    api = FakeApi()
    api.health_failures = 2
    assert _seed(api, _runner()[0])[0] == 0
    down = FakeApi()
    down.fail = {"/health/ready"}
    run, calls = _runner()
    code, summary, messages = _seed(down, run)
    assert code == 1 and "API backendu nie odpowiada" in summary["error"] and calls == []
    assert messages == ["[demo] czekam na API backendu…"]


# --- adaptery i CLI ---------------------------------------------------------------------------------------------


def _http(handler: Any) -> HttpApi:
    client = httpx.Client(base_url="http://api.test", transport=httpx.MockTransport(handler))
    sleeps: list[float] = []
    api = HttpApi("http://api.test", client=client, sleep=sleeps.append)
    api.sleeps = sleeps  # type: ignore[attr-defined]
    return api


def test_http_api_returns_json_and_passes_params() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    assert _http(handler).get_json("/x", {"q": "a b"}) == {"ok": True}
    assert seen[0].url.params["q"] == "a b"


def test_http_api_retries_429_with_retry_after_then_succeeds() -> None:
    answers = iter([httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(429, headers={"Retry-After": "bad"}), httpx.Response(200, json=[1])])
    api = _http(lambda request: next(answers))
    assert api.get_json("/x") == [1]
    assert api.sleeps == [7.0, 60.0]  # type: ignore[attr-defined]


def test_http_api_gives_up_after_repeated_429() -> None:
    api = _http(lambda request: httpx.Response(429, headers={"Retry-After": "1"}))
    with pytest.raises(ApiError, match="429"):
        api.get_json("/x")


@pytest.mark.parametrize("response", [httpx.Response(503), httpx.Response(200, text="not json")])
def test_http_api_raises_api_error_for_bad_responses(response: httpx.Response) -> None:
    with pytest.raises(ApiError):
        _http(lambda request: response).get_json("/x")


def test_http_api_wraps_transport_errors() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(ApiError, match="ConnectError"):
        _http(boom).get_json("/x")


def test_http_api_builds_default_client_from_base_url() -> None:
    assert isinstance(HttpApi("http://backend:8000/")._client, httpx.Client)


def test_subprocess_runner_captures_stdout_and_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured.update(command=command, **kwargs)
        return subprocess.CompletedProcess(command, 3, stdout='{"a": 1}\n')

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = subprocess_runner(["python", "-m", "app.modules.imports", "pog-national"])
    assert result == CommandResult(3, '{"a": 1}\n')
    assert captured["command"][0] == sys.executable and captured["stderr"] is None


def test_subprocess_runner_keeps_non_python_executables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", lambda command, **kw: subprocess.CompletedProcess(command, 0, stdout=""))
    assert subprocess_runner(["true"]) == CommandResult(0, "")


def test_cli_prints_single_json_line_and_returns_exit_code(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    seen: dict[str, Any] = {}

    def fake(communes: Any, options: SeedOptions, **kwargs: Any) -> tuple[int, dict[str, Any]]:
        seen.update(communes=communes, options=options, api=kwargs["api"])
        kwargs["emit"]("postęp")
        return 3, {"status": "incomplete", "exit_code": 3}

    monkeypatch.setattr(cli, "run_demo_seed", fake)
    code = cli.main(["--verify-only", "--skip-pog", "--api-base-url", "http://x:1"])
    out, err = capsys.readouterr()
    assert code == 3 and json.loads(out) == {"status": "incomplete", "exit_code": 3} and err == "postęp\n"
    assert seen["options"] == SeedOptions(skip_pog=True, skip_address=False, verify_only=True)
    assert seen["communes"] == DEMO_COMMUNES


def test_cli_uses_environment_default_for_api_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_API_BASE_URL", "http://env:9")
    assert cli._parser().parse_args([]).api_base_url == "http://env:9"
    with pytest.raises(SystemExit) as exc:
        cli._parser().parse_args(["--nieznany"])
    assert exc.value.code == 2
