"""Metryki z pełnego, lokalnego przebiegu ``POST /analyze`` na zamrożonych odpowiedziach usług (#341, Task 25.4).

Sieć zewnętrzna jest podmieniona przez ``respx`` (zamrożone, rzeczywiste odpowiedzi z ``tests/fixtures``; harness z BK-604),
baza to PostGIS testów. Test sprawdza to, co zobaczy operator po scrape'ie ``GET /metrics`` z tokenem: żądania HTTP per trasa,
czasy etapów orkiestratora, żądania do źródeł per źródło i wynik, wyniki sekcji per źródło oraz awarię wstrzykniętą w jednym
źródle (te same serie, na których działa alarm ``SourceUnavailable`` — patrz ``deploy/prometheus/alerts.test.yml``).
Przebieg na żywych usługach NIE jest wykonywany.
"""

from __future__ import annotations

import pytest
from pydantic import SecretStr

from app.core import metrics
from app.core.settings import settings
from app.modules.planning.composition import clear_ru_pog_query_cache
from tests import failure_matrix as fm
from tests import test_failure_injection_analyze as injection
from tests.test_failure_injection_analyze import Harness, client

pytestmark = pytest.mark.integration

# Fixtures harnessu BK-604: sieć tylko przez ``respx`` oraz sprzątanie wierszy testowych działki kontrolnej.
make_env = injection.make_env
cleanup_rows = injection.cleanup_rows

TOKEN = "metrics-token-0123456789"


def _value(name: str, **labels: str) -> float:
    value = metrics.registry.get_sample_value(name, labels)
    return 0.0 if value is None else value


def _scrape(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    """Treść ``GET /metrics`` z tokenem jako ``{"nazwa{etykiety}": wartość}``."""
    monkeypatch.setattr(settings, "metrics_token", SecretStr(TOKEN))
    response = client.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 200
    samples: dict[str, float] = {}
    for line in response.text.splitlines():
        if line and not line.startswith("#"):
            key, _, raw = line.rpartition(" ")
            samples[key] = float(raw)
    return samples


def _analyze(harness: Harness) -> dict:
    exchange = harness.post(force_refresh=True)
    assert exchange.status_code == 200, exchange.body
    return exchange.body


def test_analysis_run_metrics_appear_in_the_authenticated_scrape(make_env, monkeypatch: pytest.MonkeyPatch) -> None:
    harness = make_env("", "")
    clear_ru_pog_query_cache()
    before = _scrape(monkeypatch)

    body = _analyze(harness)
    after = _scrape(monkeypatch)

    def delta(key: str) -> float:
        return after.get(key, 0.0) - before.get(key, 0.0)

    analyze_ok = 'dzialki_http_requests_total{method="POST",route="/analyze",status_class="2xx"}'
    assert delta(analyze_ok) == 1
    assert delta('dzialki_http_request_duration_seconds_count{method="POST",route="/analyze"}') == 1
    assert delta(f'dzialki_analyses_total{{cache="miss",status="{body["status"]}"}}') == 1
    assert delta('dzialki_analysis_duration_seconds_count{cache="miss"}') == 1
    # Etapy orkiestratora mają własne histogramy (także bez REQUEST_TIMING_ENABLED).
    for stage_name in ("parcel_lookup", "geometry", "save_analysis"):
        assert delta(f'dzialki_stage_duration_seconds_count{{stage="{stage_name}"}}') >= 1, stage_name
    # Żądania wychodzące per źródło: tylko znane hosty mają własną etykietę.
    for source in ("uldk", "isok", "gdos", "ru"):
        assert delta(f'dzialki_source_requests_total{{outcome="2xx",source="{source}"}}') >= 1, source
        assert delta(f'dzialki_source_request_duration_seconds_count{{source="{source}"}}') >= 1, source
    # Wynik każdej sekcji z macierzy jakości trafia do metryki per sekcja, źródło i status.
    section_keys = [key for key in after if key.startswith("dzialki_section_results_total{") and delta(key) > 0]
    assert len(section_keys) >= len(body["section_quality"]["sections"]) // 2
    # Brak danych osobowych i identyfikatorów w etykietach: ani identyfikator działki, ani adres.
    assert fm.PARCEL_ID not in "\n".join(after)


def test_injected_source_failure_is_visible_as_5xx_outcome_and_unavailable_sections(make_env, monkeypatch: pytest.MonkeyPatch) -> None:
    harness = make_env("http_5xx", "isok")
    clear_ru_pog_query_cache()
    fault = fm.fault_for("isok", "http_5xx")
    assert fault is not None and not isinstance(fault, fm.NotApplicable)
    harness.upstream.faults["isok"] = fault
    before = _scrape(monkeypatch)

    body = _analyze(harness)  # awaria źródła nie jest 5xx analizy: wynik jest częściowy, sekcja niedostępna
    after = _scrape(monkeypatch)

    def delta(key: str) -> float:
        return after.get(key, 0.0) - before.get(key, 0.0)

    assert delta('dzialki_source_requests_total{outcome="5xx",source="isok"}') >= 1
    assert delta('dzialki_source_requests_total{outcome="2xx",source="uldk"}') >= 1
    assert delta('dzialki_http_requests_total{method="POST",route="/analyze",status_class="5xx"}') == 0
    failed_sections = [
        key
        for key in after
        if key.startswith("dzialki_section_results_total{") and 'status="unavailable"' in key and delta(key) > 0
    ]
    assert failed_sections, "sekcja zależna od niedostępnego źródła musi mieć status unavailable w metrykach"
    assert body["status"] in {"partial", "complete"}


def test_ru_budget_exhaustion_is_counted(make_env, monkeypatch: pytest.MonkeyPatch) -> None:
    harness = make_env("", "")
    clear_ru_pog_query_cache()
    monkeypatch.setattr(settings, "ru_pog_request_budget", 1)  # dyskretny budżet: cztery typy obiektów POG nie zmieszczą się
    before = _value("dzialki_ru_budget_exceeded_total")

    _analyze(harness)

    assert _value("dzialki_ru_budget_exceeded_total") == before + 1
    assert _value("dzialki_events_total", event="ru_pog.budget_exceeded") >= 1
