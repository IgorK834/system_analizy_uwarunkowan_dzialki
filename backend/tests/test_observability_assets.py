"""Zasoby obserwowalności (#341, Task 25.4): reguły alarmów, dashboard Grafany i opcjonalny stos Prometheus/Grafana.

Testy pilnują spójności z kodem: każda metryka użyta w regułach i na dashboardzie istnieje w rejestrze aplikacji, każdy alarm ma
test w ``deploy/prometheus/alerts.test.yml``, a stos monitoringu nie trafia do domyślnego ``docker-compose.yml``. Wykonanie testu
reguł (``promtool test rules``) wymaga Dockera na hoście — patrz ``test_promtool_alert_rules_pass_in_a_container`` (``docker_cli``).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from app.core import metrics
from tests.docker_compose_config import find_repo_root

PROMETHEUS_IMAGE = "prom/prometheus:v3.17.0"
METRIC_TOKEN = re.compile(r"\bdzialki_[a-z0-9_]+")
REQUIRED_ALERTS = {"AnalysisServerErrorSpike", "SourceUnavailable", "RuRequestBudgetExceeded"}


@pytest.fixture(scope="module")
def repo() -> Path:
    return find_repo_root()


def _registered_sample_names() -> set[str]:
    return {sample.name for family in metrics.registry.collect() for sample in family.samples} | {
        family.name for family in metrics.registry.collect()
    }


def _rules(repo: Path) -> list[dict]:
    document = yaml.safe_load((repo / "deploy" / "prometheus" / "alerts.yml").read_text(encoding="utf-8"))
    return [rule for group in document["groups"] for rule in group["rules"]]


def _dashboard(repo: Path) -> dict:
    return json.loads((repo / "deploy" / "grafana" / "dashboards" / "dzialki-slo.json").read_text(encoding="utf-8"))


def test_alert_rules_only_use_metrics_the_application_exports(repo: Path) -> None:
    known = _registered_sample_names()
    used = {token for rule in _rules(repo) for token in METRIC_TOKEN.findall(rule["expr"])}

    assert used, "reguły powinny odwoływać się do metryk dzialki_*"
    assert used <= known, f"metryki w regułach, których aplikacja nie eksportuje: {sorted(used - known)}"


def test_dashboard_only_uses_exported_metrics_and_recorded_rules(repo: Path) -> None:
    known = _registered_sample_names()
    recorded = {rule["record"] for rule in _rules(repo) if "record" in rule}
    expressions = [target["expr"] for panel in _dashboard(repo)["panels"] for target in panel.get("targets", [])]

    assert expressions
    for expr in expressions:
        assert set(METRIC_TOKEN.findall(expr)) <= known, expr
        for name in re.findall(r"dzialki:[a-z0-9_:]+", expr):
            assert name in recorded, f"{name} nie jest regułą nagrywającą"


def test_required_alerts_exist_with_severity_and_annotations(repo: Path) -> None:
    alerts = {rule["alert"]: rule for rule in _rules(repo) if "alert" in rule}

    assert REQUIRED_ALERTS <= set(alerts)
    for name, rule in alerts.items():
        assert rule["labels"]["severity"] in {"warning", "critical"}, name
        assert rule["annotations"]["summary"] and rule["annotations"]["description"], name


def test_every_alert_is_covered_by_a_rule_test(repo: Path) -> None:
    tested = yaml.safe_load((repo / "deploy" / "prometheus" / "alerts.test.yml").read_text(encoding="utf-8"))
    covered = {
        case["alertname"] for test in tested["tests"] for case in test.get("alert_rule_test", [])
    }
    alerts = {rule["alert"] for rule in _rules(repo) if "alert" in rule}

    assert alerts <= covered, sorted(alerts - covered)
    assert REQUIRED_ALERTS <= covered


def test_slo_thresholds_in_rules_match_the_documented_slo(repo: Path) -> None:
    text = (repo / "docs" / "operations" / "slo.md").read_text(encoding="utf-8")
    rules = {rule.get("alert") or rule.get("record"): rule for rule in _rules(repo)}

    assert "99%" in text and "20 s" in text
    assert "> 0.01" in rules["AnalysisAvailabilitySloBurn"]["expr"]
    assert "> 20" in rules["AnalysisLatencyP95AboveSlo"]["expr"]
    for alert in REQUIRED_ALERTS:
        assert alert in text, f"docs/operations/slo.md nie opisuje alarmu {alert}"


def test_dashboard_is_provisioned_with_the_prometheus_datasource(repo: Path) -> None:
    dashboard = _dashboard(repo)
    datasource = yaml.safe_load(
        (repo / "deploy" / "grafana" / "provisioning" / "datasources" / "prometheus.yml").read_text(encoding="utf-8")
    )["datasources"][0]

    assert dashboard["uid"] == "dzialki-slo"
    ids = [panel["id"] for panel in dashboard["panels"]]
    assert len(ids) == len(set(ids))
    for panel in dashboard["panels"]:
        if panel["type"] == "row":
            continue
        assert panel["datasource"]["uid"] == datasource["uid"]
        assert all(target["datasource"]["uid"] == datasource["uid"] for target in panel["targets"])


def test_monitoring_stack_is_optional_and_pinned_and_not_in_the_default_compose(repo: Path) -> None:
    default = yaml.safe_load((repo / "docker-compose.yml").read_text(encoding="utf-8"))
    optional = yaml.safe_load((repo / "deploy" / "docker-compose.observability.yml").read_text(encoding="utf-8"))

    assert not {"prometheus", "grafana"} & set(default["services"])
    assert {"prometheus", "grafana"} == set(optional["services"])
    for service in optional["services"].values():
        assert re.search(r"@sha256:[0-9a-f]{64}$", service["image"]), service["image"]
        for port in service["ports"]:
            assert port.startswith("127.0.0.1:"), "monitoring nasłuchuje wyłącznie na pętli zwrotnej"
    scrape = yaml.safe_load((repo / "deploy" / "prometheus" / "prometheus.yml").read_text(encoding="utf-8"))
    job = scrape["scrape_configs"][0]
    assert job["job_name"] == "dzialki-backend" and job["metrics_path"] == "/metrics"
    assert "credentials_file" in job["authorization"] and "credentials" not in job["authorization"]


def test_default_compose_passes_the_metrics_token_and_log_format_through(repo: Path) -> None:
    environment = yaml.safe_load((repo / "docker-compose.yml").read_text(encoding="utf-8"))["x-backend-environment"]

    assert environment["METRICS_TOKEN"] == "${METRICS_TOKEN:-}"  # puste = eksport wyłączony, nigdy domyślny sekret
    assert environment["LOG_FORMAT"] == "${LOG_FORMAT:-json}"


@pytest.mark.docker_cli
def test_promtool_alert_rules_pass_in_a_container(repo: Path) -> None:
    """``promtool check rules`` i ``promtool test rules`` na rzeczywistym Prometheusie (wstrzyknięta awaria źródła, skok 5xx, budżet RU)."""
    if shutil.which("docker") is None:
        pytest.skip("brak docker CLI na hoście")
    directory = repo / "deploy" / "prometheus"
    base = ["docker", "run", "--rm", "--entrypoint", "promtool", "-v", f"{directory}:/w:ro", "-w", "/w", PROMETHEUS_IMAGE]
    try:
        checked = subprocess.run([*base, "check", "rules", "alerts.yml"], capture_output=True, text=True, timeout=120)
        tested = subprocess.run([*base, "test", "rules", "alerts.test.yml"], capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        pytest.skip("docker nie odpowiedział w limicie czasu")
    if "Unable to find image" in (checked.stderr + tested.stderr) or "Cannot connect" in checked.stderr:
        pytest.skip("obraz Prometheusa albo demon Dockera niedostępny")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert tested.returncode == 0, tested.stdout + tested.stderr
    assert "SUCCESS" in tested.stdout
