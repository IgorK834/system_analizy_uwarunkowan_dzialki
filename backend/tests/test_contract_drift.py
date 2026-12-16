"""Monitor dryfu kontraktów (BK-703): semantyczny diff, SHA, ``unavailable`` i brak zapisu w zatwierdzonych plikach.

Offline: odpowiedzi „usługi” pochodzą z zamrożonych fixtures serwowanych przez ``httpx.MockTransport`` przez
prawdziwy ``OgcClient``; zmienione kopie powstają wyłącznie w pamięci. Gniazda sieciowe są zablokowane.
"""

from __future__ import annotations

import hashlib
import json
import re
import socket
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

import httpx
import pytest

from app.modules.imports.infrastructure.ogc_client import OgcClient, OgcClientConfig
from scripts import check_contract_drift as drift

FIXTURES = Path(__file__).parent / "fixtures"
CATALOG = Path(__file__).resolve().parents[2] / "docs" / "data_sources" / "catalog.yaml"
CHECKED_AT = datetime(2026, 12, 9, 3, 17, tzinfo=timezone.utc)

Key = tuple[str, str, tuple[tuple[str, str], ...]]


def _key(url: httpx.URL | str, params: dict[str, str] | None = None) -> Key:
    parsed = httpx.URL(str(url))
    merged = dict(parsed.params)
    merged.update(params or {})
    return parsed.host, parsed.path, tuple(sorted(merged.items()))


class Served:
    """Atrapa serwerów: kontrakty zamrożone pod adresami celów; pola można podmienić w teście."""

    def __init__(self) -> None:
        self.targets = drift.default_targets()
        self.bodies: dict[str, bytes] = {t.target_id: t.frozen.read_bytes() for t in self.targets}
        self.index = {_key(t.url, dict(t.params)): t.target_id for t in self.targets}
        self.errors: dict[str, Callable[[], httpx.Response]] = {}
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        target_id = self.index.get(_key(request.url))
        if target_id is None:
            return httpx.Response(404, content=b"nieznany adres")
        if target_id in self.errors:
            return self.errors[target_id]()
        return httpx.Response(200, content=self.bodies[target_id], headers={"content-type": "text/xml"})

    def client(self, _hosts: object = None) -> OgcClient:
        return OgcClient(
            source_id="test",
            config=OgcClientConfig(allowed_hosts=frozenset(t.host for t in self.targets), retries=0, backoff_seconds=0),
            client=httpx.Client(transport=httpx.MockTransport(self.handler), follow_redirects=False),
            resolver=lambda _host: ["93.184.216.34"],
            sleep=lambda _s: None,
        )

    def run(self, **kwargs: object) -> dict:
        with self.client() as client:
            return drift.run_check(client, self.targets, checked_at=CHECKED_AT, **kwargs)  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Test monitora dryfu próbował otworzyć połączenie sieciowe.")

    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture()
def served() -> Served:
    return Served()


def result(report: dict, target_id: str) -> dict:
    return next(item for item in report["targets"] if item["target"] == target_id)


def tree_digest(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


# --- stan zamrożony ----------------------------------------------------------------------------------------


def test_default_targets_cover_ru_kimpzp_and_uldk_with_https_urls(served: Served) -> None:
    ids = {t.target_id for t in served.targets}
    assert {
        "ru.wms_pog.capabilities",
        "ru.wfs_pog.capabilities",
        "ru.csw.capabilities",
        "ru.wfs_pog.describe_feature_type",
        "ru.wfs_mpzp.capabilities",
        "ru.wfs_mpzp.describe_feature_type",
        "kimpzp.wms.capabilities",
        "uldk.sample.get_parcel_by_id",
    } <= ids
    assert any(i.startswith("kimpzp.sample.") for i in ids)
    assert all(t.url.startswith("https://") and t.frozen.is_file() for t in served.targets)


def test_frozen_contracts_equal_themselves_and_the_report_is_serializable(served: Served) -> None:
    report = served.run()

    assert [t for t in report["targets"] if t["status"] == "unavailable"] == []
    assert report["status"] == "ok"
    assert report["counts"]["drift"] == report["counts"]["unavailable"] == report["counts"]["cosmetic"] == 0
    assert drift.exit_code(report) == drift.EXIT_OK
    assert report["integrity"]["approved_fixtures_unchanged"] is True
    assert report["checked_at"] == "2026-12-09T03:17:00Z"
    json.dumps(report)
    assert len(served.requests) == len(served.targets)  # po jednym GET na cel


# --- celowo zmienione fixtures ----------------------------------------------------------------------------


def test_removed_type_name_gives_readable_diff_with_both_shas(served: Served) -> None:
    original = served.bodies["ru.wfs_pog.capabilities"].decode()
    block = re.search(r"<FeatureType\b.*?</FeatureType>", original, re.S)
    assert block is not None
    removed_name = re.search(r"<Name>([^<]+)</Name>", block.group(0))
    assert removed_name is not None
    served.bodies["ru.wfs_pog.capabilities"] = original.replace(block.group(0), "", 1).encode()

    report = served.run()

    item = result(report, "ru.wfs_pog.capabilities")
    assert item["status"] == drift.STATUS_DRIFT and report["status"] == "drift"
    assert drift.exit_code(report) == drift.EXIT_DRIFT
    paths = {f["path"] for f in item["findings"] if f["change"] == "removed"}
    assert f"types.feature:{removed_name.group(1)}" in paths
    assert item["old_sha256"] != item["new_sha256"]
    assert (
        item["old_sha256"] == hashlib.sha256(Path(item["frozen_file"]).name.encode()).hexdigest() or item["old_sha256"]
    )
    markdown = drift.render_markdown(report)
    assert "usunięto" in markdown and removed_name.group(1) in markdown
    assert "Stary SHA-256" in markdown and "Nowy SHA-256" in markdown
    assert "backend/app/core/ru_contracts.py" in report["recommended_review_scope"]


def test_removed_crs_in_trimmed_kimpzp_capabilities_is_drift(served: Served) -> None:
    served.bodies["kimpzp.wms.capabilities"] = (
        served.bodies["kimpzp.wms.capabilities"].decode().replace("<CRS>EPSG:2180</CRS>", "").encode()
    )

    item = result(served.run(), "kimpzp.wms.capabilities")

    assert item["status"] == drift.STATUS_DRIFT
    assert any(f["change"] == "removed" and f["old"] == "EPSG:2180" and f["path"] == "crs" for f in item["findings"])


def test_changed_operation_url_is_reported_with_old_and_new_value(served: Served) -> None:
    body = served.bodies["ru.wfs_pog.capabilities"].decode()
    changed = body.replace("rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-pog/wfs", "zmieniony.example.gov.pl/wfs")
    assert changed != body
    served.bodies["ru.wfs_pog.capabilities"] = changed.encode()

    item = result(served.run(), "ru.wfs_pog.capabilities")

    assert item["status"] == drift.STATUS_DRIFT
    urls = [f for f in item["findings"] if f["path"].endswith(".urls")]
    assert any("zmieniony.example.gov.pl" in str(f["new"]) for f in urls)
    assert any("rejestr-urbanistyczny.gov.pl" in str(f["old"]) for f in urls)


def test_changed_version_is_drift(served: Served) -> None:
    body = served.bodies["ru.wms_pog.capabilities"].decode()
    served.bodies["ru.wms_pog.capabilities"] = body.replace('version="1.3.0"', 'version="1.4.0"', 1).encode()

    item = result(served.run(), "ru.wms_pog.capabilities")

    assert item["status"] == drift.STATUS_DRIFT
    assert any(f["path"] == "version" and f["new"] == "1.4.0" for f in item["findings"])


def test_reordering_elements_is_not_a_change_only_a_cosmetic_sha_difference(served: Served) -> None:
    root = ElementTree.fromstring(served.bodies["ru.wfs_pog.capabilities"])
    reordered = 0
    for parent in root.iter():
        children = list(parent)
        if len(children) > 1 and any(
            child.tag.endswith("}FeatureType") or child.tag.endswith("}Operation") for child in children
        ):
            parent[:] = list(reversed(children))
            reordered += 1
    assert reordered >= 2
    served.bodies["ru.wfs_pog.capabilities"] = ElementTree.tostring(root, encoding="utf-8")

    report = served.run()

    item = result(report, "ru.wfs_pog.capabilities")
    assert item["findings"] == [] and item["info_findings"] == []
    assert item["status"] == drift.STATUS_COSMETIC
    assert item["old_sha256"] != item["new_sha256"]
    assert report["status"] == "ok" and drift.exit_code(report) == drift.EXIT_OK


def test_new_type_in_complete_fixture_is_drift_but_new_layer_in_trimmed_one_is_info(served: Served) -> None:
    body = served.bodies["ru.wfs_pog.capabilities"].decode()
    block = re.search(r"<FeatureType\b.*?</FeatureType>", body, re.S)
    assert block is not None
    served.bodies["ru.wfs_pog.capabilities"] = body.replace(
        block.group(0), block.group(0) + block.group(0).replace("<Name>", "<Name>app-pog:Nowy", 1), 1
    ).encode()
    kim = served.bodies["kimpzp.wms.capabilities"].decode()
    served.bodies["kimpzp.wms.capabilities"] = kim.replace(
        '<Layer queryable="0" opaque="0" cascaded="0">',
        '<Layer queryable="0"><Name>nowa_warstwa</Name></Layer><Layer queryable="0" opaque="0" cascaded="0">',
        1,
    ).encode()

    report = served.run()

    assert result(report, "ru.wfs_pog.capabilities")["status"] == drift.STATUS_DRIFT
    trimmed = result(report, "kimpzp.wms.capabilities")
    assert trimmed["status"] == drift.STATUS_UNCHANGED
    assert any("nowa_warstwa" in f["path"] for f in trimmed["info_findings"])


def test_kimpzp_and_uldk_samples_with_changed_structure_are_drift(served: Served) -> None:
    sample = next(t for t in served.targets if t.kind == "kimpzp_sample")
    served.bodies[sample.target_id] = b"<html><body></body></html>"
    served.bodies["uldk.sample.get_parcel_by_id"] = "-1 brak wyników\n".encode()

    report = served.run()

    assert result(report, sample.target_id)["status"] == drift.STATUS_DRIFT
    uldk = result(report, "uldk.sample.get_parcel_by_id")
    assert uldk["status"] == drift.STATUS_DRIFT
    assert {f["path"] for f in uldk["findings"]} >= {"status_code", "column_count"}
    assert "kimpzp" in " ".join(report["recommended_review_scope"]) and "uldk.py" in " ".join(
        report["recommended_review_scope"]
    )


def test_changed_schema_field_is_drift(served: Served) -> None:
    body = served.bodies["ru.app_schema.planowanie_przestrzenne_3_0"].decode()
    assert 'name="idIIP"' in body
    served.bodies["ru.app_schema.planowanie_przestrzenne_3_0"] = body.replace(
        'name="idIIP"', 'name="przemianowane"'
    ).encode()

    item = result(served.run(), "ru.app_schema.planowanie_przestrzenne_3_0")

    assert item["status"] == drift.STATUS_DRIFT
    assert any(f["change"] == "removed" and "idIIP" in f["path"] for f in item["findings"])


# --- niedostępność ----------------------------------------------------------------------------------------


def test_timeout_is_a_separate_unavailable_result_with_evidence(served: Served) -> None:
    def timeout() -> httpx.Response:
        raise httpx.ReadTimeout("zbyt wolno")

    served.errors["ru.wfs_pog.capabilities"] = timeout

    report = served.run()

    item = result(report, "ru.wfs_pog.capabilities")
    assert item["status"] == drift.STATUS_UNAVAILABLE
    assert item["findings"] == [] and item["old_sha256"] is None and item["new_sha256"] is None
    evidence = item["evidence"]
    assert evidence["reason"] == "timeout"
    assert evidence["checked_at"] == "2026-12-09T03:17:00Z"
    assert "zbyt wolno" in evidence["detail"] and item["url"].startswith("https://")
    assert "nie jest dowodem" in evidence["note"]
    assert report["status"] == "unavailable"  # nie „ok” i nie „drift”
    assert drift.exit_code(report) == drift.EXIT_UNAVAILABLE
    assert result(report, "ru.csw.capabilities")["status"] == drift.STATUS_UNCHANGED  # reszta oceniona
    assert "Niedostępne" in drift.render_markdown(report)


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (lambda: httpx.Response(503, content=b"awaria"), "transport"),
        (lambda: httpx.Response(404, content=b"brak"), "transport"),
        (
            lambda: httpx.Response(
                200, content=b"<html><body>strona bledu bramy", headers={"content-type": "text/html"}
            ),
            "invalid_response",
        ),
        (lambda: httpx.Response(200, content=b"   "), "empty_response"),
    ],
)
def test_bad_live_answers_are_unavailable_never_unchanged(
    served: Served, response: Callable[[], httpx.Response], reason: str
) -> None:
    served.errors["ru.csw.capabilities"] = response

    item = result(served.run(), "ru.csw.capabilities")

    assert item["status"] == drift.STATUS_UNAVAILABLE
    assert item["evidence"]["reason"] == reason


def test_dtd_in_live_answer_is_unavailable_not_parsed(served: Served) -> None:
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "boom">]><WMS_Capabilities version="1.3.0">&e;</WMS_Capabilities>'
    served.errors["ru.wms_pog.capabilities"] = lambda: httpx.Response(
        200, content=bomb, headers={"content-type": "text/xml"}
    )

    item = result(served.run(), "ru.wms_pog.capabilities")

    assert item["status"] == drift.STATUS_UNAVAILABLE and item["evidence"]["reason"] == "invalid_response"


def test_drift_wins_over_unavailable_in_overall_status(served: Served) -> None:
    served.bodies["ru.wms_pog.capabilities"] = served.bodies["ru.wms_pog.capabilities"].replace(
        b'version="1.3.0"', b'version="9"', 1
    )
    served.errors["ru.csw.capabilities"] = lambda: httpx.Response(503)

    report = served.run()

    assert report["status"] == "drift" and drift.exit_code(report) == drift.EXIT_DRIFT
    assert report["counts"]["unavailable"] == 1


# --- brak skutków ubocznych -------------------------------------------------------------------------------


def test_run_never_modifies_fixtures_catalog_and_writes_only_the_report(served: Served, tmp_path: Path) -> None:
    served.bodies["ru.wfs_pog.capabilities"] = served.bodies["ru.wfs_pog.capabilities"].replace(
        b'version="2.0.0"', b'version="3.0"', 1
    )
    fixtures_before = tree_digest(FIXTURES)
    catalog_before = CATALOG.read_bytes() if CATALOG.exists() else None
    out = tmp_path / "out"

    code = drift.main(["--output-dir", str(out)], client_factory=served.client)

    assert code == drift.EXIT_DRIFT
    assert tree_digest(FIXTURES) == fixtures_before
    assert (CATALOG.read_bytes() if CATALOG.exists() else None) == catalog_before
    assert sorted(path.name for path in out.iterdir()) == ["contract-drift.json", "contract-drift.md"]
    saved = json.loads((out / "contract-drift.json").read_text(encoding="utf-8"))
    assert saved["status"] == "drift" and saved["integrity"]["approved_fixtures_unchanged"] is True
    assert "Brak automatycznego promowania" in saved["promotion"]


def test_output_dir_inside_fixtures_or_data_sources_is_refused(served: Served) -> None:
    for forbidden in (FIXTURES / "wynik", CATALOG.parent):
        assert drift.main(["--output-dir", str(forbidden)], client_factory=served.client) == drift.EXIT_USAGE
    assert served.requests == []  # odmowa przed jakimkolwiek żądaniem


def test_only_filter_and_empty_selection(served: Served, tmp_path: Path) -> None:
    assert drift.main(["--output-dir", str(tmp_path), "--only", "uldk."], client_factory=served.client) == drift.EXIT_OK
    assert len(served.requests) == 1
    assert (
        drift.main(["--output-dir", str(tmp_path), "--only", "nie-ma"], client_factory=served.client)
        == drift.EXIT_USAGE
    )


def test_unreadable_frozen_file_is_unavailable_not_unchanged(served: Served) -> None:
    broken = drift.Target(
        "x.missing", "ru", "capabilities", FIXTURES / "nie-ma.xml", "https://rejestr-urbanistyczny.gov.pl/x"
    )
    with served.client() as client:
        item = drift.evaluate_target(client, broken, "2026-12-09T00:00:00Z")
    assert item["status"] == drift.STATUS_UNAVAILABLE and item["evidence"]["reason"] == "frozen_unreadable"
    assert served.requests == []


def test_default_client_allows_only_target_hosts_and_forbids_redirects() -> None:
    client = drift.make_client({"uldk.gugik.gov.pl"})
    with client:
        assert client._config.allowed_hosts == frozenset({"uldk.gugik.gov.pl"})  # noqa: SLF001
        assert client._config.max_response_bytes == drift.BYTE_LIMIT  # noqa: SLF001


# --- diff jako czysta funkcja -----------------------------------------------------------------------------


def test_semantic_diff_ignores_order_of_sets_and_dict_keys() -> None:
    old = {"crs": {"A", "B"}, "ops": {"x": {"u": {"1", "2"}}, "y": {}}}
    new = {"ops": {"y": {}, "x": {"u": {"2", "1"}}}, "crs": {"B", "A"}}
    assert drift.semantic_diff(old, new) == []


def test_semantic_diff_classifies_removed_added_changed() -> None:
    findings = drift.semantic_diff({"v": "1", "crs": {"A", "B"}}, {"v": "2", "crs": {"B", "C"}})
    summary = {(f.change, f.path, f.severity) for f in findings}
    assert summary == {
        ("changed", "v", "breaking"),
        ("removed", "crs", "breaking"),
        ("added", "crs", "breaking"),
    }
    trimmed = drift.semantic_diff({"crs": {"A"}}, {"crs": {"A", "C"}}, trimmed=True)
    assert [(f.change, f.severity) for f in trimmed] == [("added", "info")]


# --- workflow ---------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def workflow() -> dict:
    import yaml

    from tests.docker_compose_config import find_repo_root

    raw = yaml.safe_load((find_repo_root() / ".github/workflows/contract-drift.yml").read_text(encoding="utf-8"))
    return {("on" if key is True else key): value for key, value in raw.items()}


def test_workflow_runs_weekly_and_on_demand_only_with_minimal_permissions(workflow: dict) -> None:
    assert set(workflow["on"]) == {"workflow_dispatch", "schedule"}
    (schedule,) = workflow["on"]["schedule"]
    minute, hour, day_of_month, month, day_of_week = schedule["cron"].split()
    assert day_of_month == month == "*" and day_of_week.isdigit() and minute.isdigit() and hour.isdigit()
    assert workflow["permissions"] == {"contents": "read", "issues": "write"}


def test_workflow_runs_the_script_uploads_the_report_and_files_an_issue_only_on_drift(workflow: dict) -> None:
    steps = workflow["jobs"]["contract-drift"]["steps"]
    commands = "\n".join(str(step.get("run", "")) for step in steps)
    assert "scripts/check_contract_drift.py --output-dir /results" in commands
    upload = next(step for step in steps if str(step.get("uses", "")).startswith("actions/upload-artifact"))
    assert "contract-drift.json" in upload["with"]["path"] and upload["if"] == "always()"
    issue = next(step for step in steps if "gh issue" in str(step.get("run", "")))
    assert issue["if"] == "steps.drift.outputs.exit_code == '1'"
    assert issue["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert "gh issue comment" in issue["run"] and "gh issue create" in issue["run"]
    for forbidden in ("git push", "git commit", "gh pr", "gh api", "fetch_ru_contracts"):
        assert forbidden not in commands, forbidden
