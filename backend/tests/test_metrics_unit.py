"""Metryki Prometheus, ``GET /metrics`` i logi JSON (#341, Task 25.4) — testy jednostkowe bez bazy i sieci."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.core import metrics, rate_limit
from app.core.logging import JsonFormatter, SecretRedactionFilter, configure_logging, log_analysis_event
from app.core.request_id import request_id_var
from app.core.settings import Settings, settings
from app.core.timing import stage
from app.main import app

client = TestClient(app, raise_server_exceptions=False)
TOKEN = "metrics-token-0123456789"


def sample(name: str, **labels: str) -> float:
    value = metrics.registry.get_sample_value(name, labels)
    return 0.0 if value is None else value


# --- uwierzytelnienie GET /metrics -------------------------------------------------------------------------------


def test_metrics_endpoint_is_disabled_without_a_configured_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "metrics_token", None)

    assert client.get("/metrics").status_code == 404
    assert client.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 404


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong-token-0123456789"}, {"Authorization": TOKEN}, {"Authorization": "Basic abc"}],
)
def test_metrics_endpoint_rejects_missing_or_wrong_credentials(monkeypatch: pytest.MonkeyPatch, headers: dict[str, str]) -> None:
    monkeypatch.setattr(settings, "metrics_token", SecretStr(TOKEN))

    response = client.get("/metrics", headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert "dzialki_" not in response.text


def test_metrics_endpoint_serves_prometheus_text_with_a_valid_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "metrics_token", SecretStr(TOKEN))
    metrics.upstream_metrics.increment("probe.event")

    response = client.get("/metrics", headers={"Authorization": f"bearer {TOKEN}"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["cache-control"] == "no-store"
    assert 'dzialki_events_total{event="probe.event"}' in response.text
    assert "# TYPE dzialki_http_requests_total counter" in response.text


def test_metrics_route_is_documented_but_does_not_count_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "metrics_token", SecretStr(TOKEN))
    before = metrics.registry.get_sample_value("dzialki_http_requests_total", {"method": "GET", "route": "/metrics", "status_class": "2xx"})

    client.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}"})

    after = metrics.registry.get_sample_value("dzialki_http_requests_total", {"method": "GET", "route": "/metrics", "status_class": "2xx"})
    assert before == after
    assert "/metrics" in app.openapi()["paths"]


@pytest.mark.parametrize("value", ["short", "x" * 15])
def test_short_metrics_token_is_a_configuration_error(value: str) -> None:
    with pytest.raises(ValidationError):
        Settings(metrics_token=value)  # type: ignore[arg-type]


def test_blank_metrics_token_means_disabled() -> None:
    assert Settings(metrics_token="").metrics_token is None  # type: ignore[arg-type]
    assert Settings(metrics_token=TOKEN).metrics_token is not None  # type: ignore[arg-type]


# --- metryki HTTP ---------------------------------------------------------------------------------------------------


def test_http_requests_are_counted_per_route_template_and_status_class() -> None:
    labels = {"method": "GET", "route": "/health/live", "status_class": "2xx"}
    before = sample("dzialki_http_requests_total", **labels)

    assert client.get("/health/live").status_code == 200

    assert sample("dzialki_http_requests_total", **labels) == before + 1
    assert sample("dzialki_http_request_duration_seconds_count", method="GET", route="/health/live") >= 1


def test_unmatched_paths_share_one_label_and_unhandled_errors_count_as_5xx(monkeypatch: pytest.MonkeyPatch) -> None:
    before = sample("dzialki_http_requests_total", method="GET", route="unmatched", status_class="4xx")

    assert client.get("/no/such/path/123").status_code == 404
    assert client.get("/no/such/path/456").status_code == 404

    assert sample("dzialki_http_requests_total", method="GET", route="unmatched", status_class="4xx") == before + 2
    rendered = metrics.render_metrics().decode()
    assert "/no/such/path" not in rendered  # kardynalność: ścieżka z żądania nigdy nie jest etykietą

    from app.routers import health

    def boom() -> Any:
        raise RuntimeError("awaria testowa")

    monkeypatch.setattr(health, "_llm_health", boom)
    before_5xx = sample("dzialki_http_requests_total", method="GET", route="/health", status_class="5xx")
    assert client.get("/health").status_code == 500
    assert sample("dzialki_http_requests_total", method="GET", route="/health", status_class="5xx") == before_5xx + 1


# --- etapy, żądania wychodzące, zdarzenia ---------------------------------------------------------------------


def test_stage_duration_is_recorded_without_a_request_trace() -> None:
    before = sample("dzialki_stage_duration_seconds_count", stage="probe_stage_341")

    with stage("probe_stage_341"):
        pass

    assert sample("dzialki_stage_duration_seconds_count", stage="probe_stage_341") == before + 1


def test_outgoing_requests_are_labelled_by_known_source_and_outcome() -> None:
    metrics.observe_outgoing("uldk.gugik.gov.pl", 0.2, 200, None)
    metrics.observe_outgoing("rejestr-urbanistyczny.gov.pl", 0.2, 503, None)
    metrics.observe_outgoing("rejestr-urbanistyczny.gov.pl", 30.0, None, httpx.ReadTimeout("t"))
    metrics.observe_outgoing("wody.isok.gov.pl", 0.1, None, httpx.ConnectError("c"))
    metrics.observe_outgoing("www.bip.example.pl", 0.1, 200, None)  # host dokumentu aktu: dowolny, więc ``other``

    rendered = metrics.render_metrics().decode()
    assert 'dzialki_source_requests_total{outcome="2xx",source="uldk"}' in rendered
    assert 'dzialki_source_requests_total{outcome="5xx",source="ru"}' in rendered
    assert 'dzialki_source_requests_total{outcome="timeout",source="ru"}' in rendered
    assert 'dzialki_source_requests_total{outcome="error",source="isok"}' in rendered
    assert 'dzialki_source_requests_total{outcome="2xx",source="other"}' in rendered
    assert "bip.example.pl" not in rendered


def test_upstream_counters_feed_prometheus_including_the_alarm_events() -> None:
    budget_before = sample("dzialki_ru_budget_exceeded_total")
    degraded_before = sample("dzialki_rate_limit_degraded_total")

    metrics.upstream_metrics.increment("ru_pog.budget_exceeded")
    metrics.upstream_metrics.increment("rate_limit.degraded", 2)
    metrics.upstream_metrics.increment("uldk.response.-1")
    metrics.upstream_metrics.increment("noop", 0)

    assert sample("dzialki_ru_budget_exceeded_total") == budget_before + 1
    assert sample("dzialki_rate_limit_degraded_total") == degraded_before + 2
    assert sample("dzialki_events_total", event="uldk.response.-1") >= 1
    assert metrics.upstream_metrics.snapshot()["rate_limit.degraded"] >= 2  # ``/health/upstream`` nadal działa


def test_event_label_cardinality_is_capped() -> None:
    registry = metrics.CounterRegistry()
    for index in range(metrics.MAX_EVENT_NAMES + 20):
        registry.increment(f"flood.event.{index}")

    assert sample("dzialki_events_total", event=metrics.OTHER_EVENT) >= 20


def test_limiter_degradation_to_the_local_counter_is_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenStore:
        def hit(self, *_args: Any) -> None:
            return None  # baza niedostępna

    monkeypatch.setattr(settings, "rate_limit_backend", "postgres")
    monkeypatch.setattr(rate_limit, "shared_store", lambda: BrokenStore())
    before = sample("dzialki_rate_limit_degraded_total")

    decision = asyncio.run(rate_limit._decide(rate_limit.FixedWindowRateLimiter(5, 60, name="t341"), "client"))

    assert decision.allowed
    assert sample("dzialki_rate_limit_degraded_total") == before + 1


def test_section_and_analysis_observations_are_exported() -> None:
    metrics.observe_analysis("miss", "partial", 3.2)
    metrics.observe_section("flood", "isok_wfs", "unavailable")
    metrics.observe_section("terrain", None, "available")

    assert sample("dzialki_analyses_total", cache="miss", status="partial") >= 1
    assert sample("dzialki_analysis_duration_seconds_bucket", cache="miss", le="5.0") >= 1
    assert sample("dzialki_section_results_total", section="flood", source="isok_wfs", status="unavailable") >= 1
    assert sample("dzialki_section_results_total", section="terrain", source="none", status="available") >= 1


# --- logi JSON z request_id ------------------------------------------------------------------------------------


def _record(message: str = "hello", **extra: Any) -> logging.LogRecord:
    record = logging.LogRecord("app.test", logging.WARNING, __file__, 1, message, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_json_formatter_emits_one_json_object_with_request_id() -> None:
    token = request_id_var.set("req-abc12345")
    try:
        from app.core.request_id import RequestIdLogFilter

        record = _record("zdarzenie")
        RequestIdLogFilter().filter(record)
    finally:
        request_id_var.reset(token)

    payload = json.loads(JsonFormatter().format(record))

    assert payload["request_id"] == "req-abc12345"
    assert payload["level"] == "WARNING" and payload["logger"] == "app.test" and payload["message"] == "zdarzenie"
    assert payload["ts"].endswith("+00:00")


def test_json_formatter_includes_extra_fields_exceptions_and_redacts_secrets() -> None:
    try:
        raise RuntimeError("blad Authorization: Bearer abcdefghijklmnop")
    except RuntimeError:
        import sys

        record = logging.LogRecord("app.test", logging.ERROR, __file__, 1, "key=AIzaSyA1234567890abcdefghijkl", None, sys.exc_info())
    record.feature_type = "planning_zone"
    SecretRedactionFilter().filter(record)

    payload = json.loads(JsonFormatter().format(record))

    assert payload["request_id"] == "-"
    assert payload["extra"] == {"feature_type": "planning_zone"}
    assert "AIza" not in payload["message"] and "abcdefghijklmnop" not in payload["exc"]
    assert "RuntimeError" in payload["exc"]


def test_analysis_events_are_structured_and_keep_the_text_message(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="app.analysis")

    log_analysis_event("complete", analysis_id=7, status="partial", elapsed_ms=12, database_url="postgresql://x:y@db/z")

    record = next(item for item in caplog.records if item.name == "app.analysis")
    assert "analysis_event=complete" in record.getMessage()
    payload = json.loads(JsonFormatter().format(record))
    assert payload["event"] == "complete"
    assert payload["fields"] == {"analysis_id": 7, "elapsed_ms": 12, "status": "partial"}
    assert "database_url" not in json.dumps(payload)


def test_configure_logging_defaults_to_the_json_formatter(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import patch

    for fmt, expected in (("json", "json"), ("text", "default")):
        monkeypatch.setattr(settings, "log_format", fmt)
        with patch("app.core.logging.dictConfig") as mock_config:
            configure_logging()
        config = mock_config.call_args.args[0]
        assert config["handlers"]["console"]["formatter"] == expected
    assert Settings().log_format == "json"
