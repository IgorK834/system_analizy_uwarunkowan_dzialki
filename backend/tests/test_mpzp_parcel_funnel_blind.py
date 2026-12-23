"""Lejek „od działki” na zbiorze ślepym (issue 371): odmowy, wyniki zbiorcze, zamrożenie, brak sieci.

Prawda „ślepa” w tych testach to przekształcony zestaw kontrolny z syntetycznymi dokumentami — nie zawiera i nie
udaje żadnej anotacji zbioru ślepego.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import socket
from pathlib import Path
from typing import Any

import pytest

from scripts import mpzp_parcel_funnel as funnel
from scripts import mpzp_parcel_funnel_blind as blind
from scripts.evaluate_mpzp_parcel_funnel import main as cli_main

EMPTY_RU = (
    '<?xml version="1.0" encoding="UTF-8"?><wfs:FeatureCollection '
    'xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="0" numberReturned="0"/>'
)
CASES = ("ctl-01-pelny-tor", "ctl-02-wartosc-bledna", "ctl-03-dokument-zly", "ctl-04-brak-linku",
         "ctl-09-brak-planu-poprawnie")


@pytest.fixture
def workspace(tmp_path: Path) -> tuple[Path, Path, dict[str, Any]]:
    """Katalog danych poza repozytorium, plik prawdy w formie „ślepej” i sama prawda."""
    root = tmp_path / "dane"
    for name in ("mpzp_parcel_funnel/control", "source_contracts/kimpzp"):
        shutil.copytree(funnel.FIXTURES_ROOT / name, root / name)
    (root / "ru").mkdir()
    (root / "ru" / "pusto__acts.xml").write_text(EMPTY_RU, "utf-8")
    truth = funnel.load_truth(funnel.FUNNEL_DIR / "control.json")
    truth["dataset"] = "mpzp-blind"
    truth.pop("expected_funnel")
    truth["cases"] = [case for case in truth["cases"] if case["case_id"] in CASES]
    for case in truth["cases"]:
        case["case_id"] = "blind-" + case["case_id"]
        case["annotation"].update(annotator="A+B", independent_human_review="completed")
        case["frozen"].pop("channels_complete", None)
        case["frozen"]["ru"] = {"dir": "ru", "case": "pusto"}
    path = tmp_path / "prawda.json"
    path.write_text(json.dumps(truth, ensure_ascii=False), "utf-8")
    return root, path, truth


def _args(root: Path, truth: Path, *extra: str) -> list[str]:
    return ["--blind", "--truth", str(truth), "--fixtures-root", str(root), *extra]


def test_blind_run_prints_aggregates_only_and_freezes_the_report(
    workspace: tuple[Path, Path, dict[str, Any]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, truth, _ = workspace
    attempts: list[Any] = []
    for owner, name in ((socket.socket, "connect"), (socket, "getaddrinfo")):
        monkeypatch.setattr(owner, name, lambda *args, **kwargs: attempts.append(args))
    output, details = tmp_path / "raport", tmp_path / "szczegoly"

    assert cli_main(_args(root, truth, "--output-dir", str(output), "--details-dir", str(details))) == 0

    assert attempts == []
    out = capsys.readouterr().out
    assert "[blind legacy] act 4/4" in out and "cały tor" in out
    report_text = (output / "report.json").read_text("utf-8")
    markdown = (output / "report.md").read_text("utf-8")
    for text in (out, report_text, markdown):
        assert "ctl-0" not in text and "KONTROLA/" not in text and "Gmina Alfa" not in text
    report = json.loads(report_text)
    assert report["data_label"] == "blind" and report["determinism"]["identical"]
    assert report["determinism"]["runs"] == 2 and set(report["results"]) == {"legacy", "v3"}
    for result in report["results"].values():
        assert "cases" not in result and "rows" not in result["negatives"] and "by_municipality" not in result
        assert all(stage["n"] >= stage["k"] and stage["wilson_level"] == 0.95 for stage in result["funnel"]["stages"].values())
        assert result["reason_summary"]
    assert "wyłącznie wyniki zbiorcze" in markdown
    assert "blind-ctl-03-dokument-zly" in (details / "details.json").read_text("utf-8")

    freeze = json.loads((output / "freeze.json").read_text("utf-8"))
    for directory, name in ((output, "report.json"), (output, "report.md"), (details, "details.json")):
        assert freeze["files_sha256"][name] == hashlib.sha256((directory / name).read_bytes()).hexdigest()
    assert freeze["determinism_digest"] == report["determinism_digest"]
    body = {key: value for key, value in freeze.items() if key != "freeze_sha256"}
    assert freeze["freeze_sha256"] == funnel.sha256_hex(funnel.canonical_json(body).encode("utf-8"))

    # zamrożonego raportu nie nadpisuje drugi bieg
    before = (output / "report.json").read_bytes()
    assert cli_main(_args(root, truth, "--output-dir", str(output), "--details-dir", str(details))) == 1
    assert "już istnieje" in capsys.readouterr().err
    assert (output / "report.json").read_bytes() == before


def test_blind_validate_only_never_runs_the_pipeline(
    workspace: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root, truth, _ = workspace

    def forbidden(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("--validate-only nie może uruchamiać toru")

    monkeypatch.setattr(funnel, "observe_case", forbidden)
    assert cli_main(_args(root, truth, "--validate-only")) == 0
    assert "można uruchomić pomiar" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda t: t["cases"][0]["annotation"].update(independent_human_review="pending"), "przegląd niezakończony"),
        (lambda t: t["cases"][0]["annotation"].update(annotator="A"), "dwie różne osoby"),
        (lambda t: t["cases"][0]["annotation"].update(annotator="A+pending_human"), "dwie różne osoby"),
        (lambda t: t["cases"][0]["truth"].update(status="partial"), "prawda niepełna"),
        (lambda t: t["cases"][0]["frozen"].pop("ru"), "usługi „ru”"),
        (lambda t: t["cases"][0]["frozen"].pop("kimpzp"), "usługi „kimpzp”"),
        (lambda t: t["cases"][0]["frozen"].update(gap="brak nagrania"), "luka"),
        (lambda t: t["cases"][0]["frozen"].update(channels_complete=True), "channels_complete"),
        (lambda t: t["cases"][0].update(municipality=""), "brak gminy"),
        (lambda t: t.update(document_urls={}), "document_urls"),
        (lambda t: t["cases"][0]["truth"]["zones"][0].update(expected=[]), "oczekiwanej wartości"),
        (lambda t: t.pop("dataset"), "dataset"),
        (lambda t: t["cases"][0]["truth"].update(document="brak"), "spójność"),
    ],
)
def test_blind_refuses_incomplete_or_unreviewed_truth(
    workspace: tuple[Path, Path, dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str],
    mutate: Any, message: str,
) -> None:
    root, path, original = workspace
    truth = copy.deepcopy(original)
    mutate(truth)
    path.write_text(json.dumps(truth, ensure_ascii=False), "utf-8")
    output = tmp_path / "raport"
    code = cli_main(_args(root, path, "--output-dir", str(output), "--details-dir", str(tmp_path / "szczegoly")))
    assert code == 1 and not output.exists()
    assert message in capsys.readouterr().err


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--case", "blind-ctl-01-pelny-tor"], "pojedyncze przypadki"),
        (["--json", "x.json"], "pojedyncze przypadki"),
        (["--markdown", "x.md"], "pojedyncze przypadki"),
        (["--mode", "v3"], "oba tryby"),
        (["--repeat", "1"], "dwóch biegów"),
        ([], "--output-dir i --details-dir"),
    ],
)
def test_blind_refuses_options_that_would_reveal_or_weaken(
    workspace: tuple[Path, Path, dict[str, Any]], capsys: pytest.CaptureFixture[str], extra: list[str], message: str
) -> None:
    root, truth, _ = workspace
    assert cli_main(_args(root, truth, *extra)) == 1
    assert message in capsys.readouterr().err


def test_blind_truth_is_refused_without_the_blind_flag(
    workspace: tuple[Path, Path, dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, path, truth = workspace
    for payload in (truth, {key: value for key, value in truth.items() if key != "dataset"}):
        path.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
        assert cli_main(["--truth", str(path), "--fixtures-root", str(root)]) == 1
        captured = capsys.readouterr()
        assert "tylko z --blind" in captured.err and "ctl-0" not in captured.out + captured.err


def test_details_must_stay_outside_the_repository_and_apart_from_the_report(tmp_path: Path) -> None:
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    for output, details in (
        (tmp_path / "raport", tmp_path / "repo" / "szczegoly"),
        (tmp_path / "raport", funnel.BACKEND_DIR / "szczegoly"),
        (tmp_path / "raport", tmp_path / "raport" / "szczegoly"),
    ):
        with pytest.raises(blind.BlindRefused):
            blind.check_targets(output, details)
    blind.check_targets(tmp_path / "repo" / "docs" / "raport", tmp_path / "szczegoly")


def test_blind_report_is_not_written_when_runs_differ(
    workspace: tuple[Path, Path, dict[str, Any]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, truth, _ = workspace
    real = funnel.run_corpus
    calls = iter(range(10))

    def drifting(*args: Any, **kwargs: Any) -> dict[str, Any]:
        report = real(*args, **kwargs)
        report["determinism_digest"] = str(next(calls))
        return report

    monkeypatch.setattr(funnel, "run_corpus", drifting)
    output = tmp_path / "raport"
    assert cli_main(_args(root, truth, "--output-dir", str(output), "--details-dir", str(tmp_path / "s"))) == 2
    assert not output.exists()


# --- nagrywanie działek zbioru ślepego -----------------------------------------------------------------------


def test_capture_records_given_parcels_and_writes_frozen_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Fałszywy transport: KIMPZP odpowiada, RU raz pada na transporcie (kanał brakuje), potem się udaje."""
    import httpx

    from scripts import capture_mpzp_funnel_fixtures as capture

    state = {"ru_down": True}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "rejestr-urbanistyczny.gov.pl":
            if state["ru_down"]:
                raise httpx.ConnectError("brak sieci", request=request)
            return httpx.Response(200, content=EMPTY_RU.encode(), headers={"content-type": "application/gml+xml"})
        return httpx.Response(200, content=b"<html>brak wyniku</html>", headers={"content-type": "text/html"})

    real_client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr(capture, "RETRY_PAUSE_SECONDS", 0)
    monkeypatch.chdir(tmp_path)
    parcels = tmp_path / "dzialki.json"
    parcels.write_text(json.dumps({"141801_4.0001.10/1": {
        "municipality": "Gmina Alfa", "wkt": "POLYGON((0 0,10 0,10 10,0 10,0 0))"}}), "utf-8")
    root = tmp_path / "dane"
    target = root / "recorded"
    args = [str(target), "--parcels", str(parcels), "--fixtures-root", str(root), "--pause", "0"]

    assert capture.main(args) == 1
    assert "BRAK odpowiedzi — 141801_4.0001.10/1: ru" in capsys.readouterr().out
    state["ru_down"] = False
    assert capture.main(args) == 0

    frozen = json.loads((target / "frozen.json").read_text("utf-8"))["141801_4.0001.10/1"]
    assert frozen["kimpzp"]["file"] == "recorded/kimpzp/gmina_alfa_141801_4.0001.10_1.html"
    assert frozen["ru"] == {"case": "gmina_alfa_141801_4.0001.10_1", "dir": "recorded/ru", "acts_http_status": 200}
    assert (root / frozen["kimpzp"]["file"]).is_file()
    assert (root / "recorded/ru/gmina_alfa_141801_4.0001.10_1__acts.xml").is_file()


def test_capture_requires_fixtures_root_around_target(tmp_path: Path) -> None:
    from scripts import capture_mpzp_funnel_fixtures as capture

    with pytest.raises(SystemExit):
        capture.main([str(tmp_path / "x"), "--parcels", str(tmp_path / "d.json")])
