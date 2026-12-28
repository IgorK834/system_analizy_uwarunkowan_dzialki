"""Failure injection całej ścieżki ``POST /analyze`` (BK-604, AU-601).

Każda komórka macierzy (źródło × awaria, definicja w ``tests/failure_matrix.py``) uruchamia PRAWDZIWĄ aplikację
FastAPI na PostGIS; ``respx`` podmienia wyłącznie sieć. Sprawdzane jest to, co użytkownik i raport dostają, a nie
zachowanie pojedynczego adaptera:

* HTTP nigdy nie jest 5xx z wyjątku (ULDK: kontrolowany błąd identyfikacji ``ErrorResponse`` z ``request_id``);
* sekcja dotknięta awarią kończy jako ``unavailable``/``unknown`` — nigdy ``no_match``, ``available`` ani zerowe wartości;
* pozostałe źródła nadal oddają dane (odcisk niezależnych sekcji = odcisk analizy zdrowej);
* zapisany snapshot i macierz jakości sekcji zgadzają się z odpowiedzią, a trafienie w cache nie „leczy” awarii;
* awaria nie jest utrwalona jako poprawny pusty wynik: po powrocie usługi ``force_refresh`` daje dane;
* raport z ``GET /report/{id}`` nie twierdzi „brak ograniczeń”/„sprawdzono” dla sekcji, której nie sprawdzono.
  Prawdziwy PDF powstaje dla jednej komórki na źródło (``PDF_CELLS``) i dla raportu odniesienia; pozostałe komórki
  sprawdzają HTML, który zasila ten PDF (ten sam endpoint, podmieniony tylko ostatni krok ``_html_to_pdf``).

Przypadki kontrolne (poprawna, pusta odpowiedź usługi) mają dawać ``no_match`` — to odróżnia awarię od braku obiektów.
Komórki N/A są częścią macierzy z uzasadnieniem. Gdy ustawiono ``FAILURE_INJECTION_OUT``, po przebiegu powstają
pliki wyników (``results.json``, ``results.csv``, ``README.md``); testy poza tym zapisują wyłącznie do ``tmp_path``.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import types
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pymupdf
import pytest
import respx
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy import text as sql_text

from app.core.access_control import make_analysis_token
from app.core.settings import settings
from app.db.session import SessionLocal, engine
from app.main import app
from app.models.analysis import Analysis
from app.models.analysis_pending_document import AnalysisPendingDocument
from app.models.infrastructure import Infrastructure
from app.models.mpzp_parameter import MpzpParameter
from app.models.mpzp_zone import MpzpZone
from app.models.parcel import Parcel
from app.models.pog_data import PogData
from app.models.risk import Risk
from app.models.source_record import SourceRecord
from app.modules.analysis import composition as analysis_composition
from app.modules.imports.infrastructure.ogc_client import OgcClient
from app.modules.planning import composition as planning_composition
from app.services import mpzp_fetch, uldk
from app.services import report as report_service
from app.modules.planning.composition import clear_ru_pog_query_cache
from app.services.kiut_coverage import clear_kiut_coverage_cache
from app.services.persistence import build_analyze_response_from_analysis
from tests import failure_matrix as fm

pytestmark = pytest.mark.integration

client = TestClient(app)
RESULTS: list[fm.CellResult] = []

#: Komórki, których raport jest renderowany do prawdziwego PDF — po jednej na źródło z raportem (ULDK nie ma raportu);
#: ``kiut_preview`` ma dwie, bo ``_check_report`` ma dla niego dwie różne reguły.
PDF_CELLS: frozenset[tuple[str, str]] = frozenset(
    {
        ("kimpzp", "timeout"),
        ("ru_mpzp", "timeout"),
        ("ru_pog", "timeout"),
        ("isok", "timeout"),
        ("gdos", "timeout"),
        ("nmt_rest", "timeout"),
        ("nmt_wcs", "timeout"),
        ("mpzp_document", "timeout"),
        ("kiut_preview", "timeout"),
        ("kiut_preview", "empty_body"),
        ("kiut_vector", "no_local_data"),
        ("egib", "no_local_data"),
        ("pog_local", "db_connection_lost"),
        ("bdot_road", "db_connection_lost"),
        ("bdot_buildings", "db_connection_lost"),
        ("land_cover", "db_connection_lost"),
        ("bdot_release", "db_connection_lost"),
        ("accessibility", "db_connection_lost"),
        ("permits", "db_connection_lost"),
        ("mpzp_vector", "db_connection_lost"),
    }
)


# --- infrastruktura ---------------------------------------------------------------------------------------------


def _cleanup() -> None:
    with SessionLocal() as db:
        parcel_ids = select(Parcel.id).where(Parcel.parcel_identifier == fm.PARCEL_ID)
        analysis_ids = select(Analysis.id).where(Analysis.parcel_id.in_(parcel_ids))
        zone_ids = select(MpzpZone.id).where(MpzpZone.analysis_id.in_(analysis_ids))
        db.execute(delete(MpzpParameter).where(MpzpParameter.mpzp_zone_id.in_(zone_ids)))
        for model in (SourceRecord, PogData, MpzpZone, Infrastructure, Risk, AnalysisPendingDocument):
            db.execute(delete(model).where(model.analysis_id.in_(analysis_ids)))
        db.execute(delete(Analysis).where(Analysis.id.in_(analysis_ids)))
        db.execute(delete(Parcel).where(Parcel.id.in_(parcel_ids)))
        db.commit()


@pytest.fixture(autouse=True)
def cleanup_rows():
    _cleanup()
    yield
    _cleanup()


class Upstream:
    """Router sieci zewnętrznej: zdrowe odpowiedzi z fixtures, awaria na wskazanej trasie, ewidencja żądań."""

    def __init__(self) -> None:
        self.faults: dict[str, fm.Fault] = {}
        self.calls: Counter[str] = Counter()
        self.unrouted: list[str] = []
        self.foreign: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == fm.EVIL_HOST:
            self.foreign.append(str(request.url))
            return httpx.Response(599, text="host spoza allowlisty nie może być odpytany", request=request)
        route = fm.route_of(request)
        if route is None:
            self.unrouted.append(str(request.url)[:200])
            return httpx.Response(599, text="niezamrożone żądanie", request=request)
        self.calls[route] += 1
        fault = self.faults.get(route)
        if fault is not None and fault.matches(request):
            return fault.apply(request)
        return fm.HEALTHY[route](request).response(request)


@dataclass
class Exchange:
    status_code: int
    body: dict[str, Any]
    request_id: str | None


class Harness:
    def __init__(self, upstream: Upstream) -> None:
        self.upstream = upstream

    def post(self, *, force_refresh: bool = False) -> Exchange:
        suffix = "?force_refresh=true&wait=true" if force_refresh else "?wait=true"
        response = client.post(
            f"/analyze{suffix}", json={"method": "parcel_id", "parcel_identifier": fm.PARCEL_ID}
        )
        try:
            body = response.json()
        except ValueError:
            body = {"_raw": response.text[:200]}
        return Exchange(response.status_code, body, response.headers.get("x-request-id"))

    def report_text(self, analysis_id: int, *, render_pdf: bool) -> str:
        """Tekst raportu z ``GET /report/{id}``: z prawdziwego PDF albo z HTML, który WeasyPrint dostałby na wejściu."""
        url = f"/report/{analysis_id}?access_token={make_analysis_token(analysis_id)}"
        rendered_html: list[str] = []

        def skip_pdf(html: str) -> bytes:
            rendered_html.append(html)
            return b"%PDF-skipped"

        with pytest.MonkeyPatch.context() as patch:
            if not render_pdf:
                patch.setattr(report_service, "_html_to_pdf", skip_pdf)
            response = client.get(url)
        assert response.status_code == 200, response.text[:300]
        assert response.headers["content-type"] == "application/pdf"
        if not render_pdf:
            assert len(rendered_html) == 1, "endpoint raportu nie przeszedł przez podmieniony krok renderowania PDF"
            return fm.squash(_html_text(rendered_html[0]))
        with pymupdf.open(stream=response.content, filetype="pdf") as doc:
            return fm.squash(" ".join(page.get_text() for page in doc))

    def snapshot(self, analysis_id: int) -> dict[str, Any]:
        with SessionLocal() as db:
            row = db.get(Analysis, analysis_id)
            assert row is not None
            return json.loads(build_analyze_response_from_analysis(row, db).model_dump_json())

    def age_analysis(self, analysis_id: int, *, days: int) -> None:
        with SessionLocal() as db:
            db.execute(
                update(Analysis)
                .where(Analysis.id == analysis_id)
                .values(analyzed_at=datetime.now(timezone.utc) - timedelta(days=days))
            )
            db.commit()

    def analysis_rows(self) -> int:
        with SessionLocal() as db:
            return len(
                db.execute(
                    select(Analysis.id).join(Parcel, Analysis.parcel_id == Parcel.id).where(
                        Parcel.parcel_identifier == fm.PARCEL_ID
                    )
                ).all()
            )


def _html_text(html: str) -> str:
    """Tekst treści raportu: bez nagłówka dokumentu, stylów i podpowiedzi SVG (nie trafiają na strony PDF)."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["head", "style", "script", "title"]):
        tag.decompose()
    return soup.get_text(" ")


def _fake_addrinfo(host: str, _port: Any = None, *_a: Any, **_k: Any) -> list[tuple[Any, ...]]:
    ip = fm.PRIVATE_IP if host == fm.EVIL_HOST else fm.PUBLIC_IP
    return [(2, 1, 6, "", (ip, 0))]


@pytest.fixture
def make_env(monkeypatch: pytest.MonkeyPatch):
    """Fabryka środowiska: sieć tylko przez ``respx``, źródła RU/WCS włączone, DNS i opóźnienia ponowień zerowe."""

    routers: list[Any] = []

    def build(scenario: str = "", source: str = "") -> Harness:
        monkeypatch.setattr(OgcClient, "_system_resolver", staticmethod(lambda host: (fm.PUBLIC_IP,)))
        monkeypatch.setitem(OgcClient.__init__.__kwdefaults__, "sleep", lambda _s: None)
        monkeypatch.setattr(uldk, "ULDK_BACKOFF_S", 0.0)
        monkeypatch.setattr(uldk, "ULDK_NO_RESULTS_RETRY_DELAY_S", 0.0)
        monkeypatch.setattr(
            mpzp_fetch,
            "socket",
            types.SimpleNamespace(getaddrinfo=_fake_addrinfo, gaierror=OSError),
        )
        monkeypatch.setattr(settings, "ru_mpzp_acts_enabled", True)
        monkeypatch.setattr(settings, "ru_pog_discovery_enabled", True)
        monkeypatch.setattr(settings, "terrain_relief_enabled", True)
        for name, value in fm.settings_overrides(source, scenario).items():
            monkeypatch.setattr(settings, name, value)
        if scenario == "catalog_guard":
            _block_catalog(monkeypatch, source)
        upstream = Upstream()
        router = respx.mock(assert_all_called=False)
        router.start()
        router.route().mock(side_effect=upstream)
        routers.append(router)
        return Harness(upstream)

    yield build
    for router in routers:
        router.stop()


def _block_catalog(monkeypatch: pytest.MonkeyPatch, source: str) -> None:
    """Guard katalogu odmawia uruchomienia źródła (jak zmiana ``production_ready``/kontraktu w katalogu)."""
    from app.core.data_sources import CatalogError

    wanted = {"ru_mpzp": "mpzp_ru", "ru_pog": "pog_app", "nmt_wcs": "nmt_wcs"}.get(source)
    if wanted is None:
        return

    def make(real):
        def guarded(source_id: str, *args: Any, **kwargs: Any):
            if source_id == wanted:
                raise CatalogError(f"injected: źródło {source_id} nie jest uruchamialne")
            return real(source_id, *args, **kwargs)

        return guarded

    for module in (planning_composition, analysis_composition):
        if hasattr(module, "ensure_source_runnable"):
            monkeypatch.setattr(module, "ensure_source_runnable", make(module.ensure_source_runnable))


# Punkt odniesienia jest liczony osobno dla każdego profilu zasiewu bazy (``None`` = pusta baza testowa).
_BASELINES: dict[str | None, dict[str, Any]] = {}


def baseline(harness: Harness, profile: str | None = None) -> dict[str, Any]:
    """Odpowiedź analizy zdrowej (wszystkie usługi odpowiadają poprawnie) i jej raport PDF — punkt odniesienia."""
    if profile not in _BASELINES:
        saved = dict(harness.upstream.faults)
        harness.upstream.faults.clear()
        # Pamięci procesu mogą trzymać poprawny wynik poprzedniego testu (np. KIUT „brak pokrycia” z kontroli pustej
        # odpowiedzi), którego ``force_refresh`` nie omija; odniesienie nie może zależeć od kolejności testów.
        asyncio.run(clear_kiut_coverage_cache())
        clear_ru_pog_query_cache()
        exchange = harness.post(force_refresh=True)
        assert exchange.status_code == 200, exchange.body
        body = exchange.body
        suffix = f"-{profile}" if profile else ""
        report = harness.report_text(body["analysis_id"], render_pdf=True)
        _dump("pdf", f"baseline{suffix}.txt", report)
        _dump("json", f"baseline{suffix}.json", json.dumps(body, ensure_ascii=False, indent=1))
        _BASELINES[profile] = {
            "body": body,
            "fingerprint": fm.fingerprint(body),
            "warnings": fm.warning_codes(body),
            "pdf": report,
        }
        _cleanup()
        harness.upstream.faults.update(saved)
        harness.upstream.calls.clear()
        harness.upstream.unrouted.clear()
    return _BASELINES[profile]


# --- zasiew lokalnych źródeł (PostGIS) ----------------------------------------------------------------------------

#: Środek działki kontrolnej (EPSG:2180): realny akt POG jest przesunięty tak, by jego strefa pokrywała działkę.
_PARCEL_CENTRE = (637050.0, 486050.0)


def _seed_pog(tmp_path: Path) -> None:
    """Aktywny krajowy stan POG z realnym aktem (zamrożone odpowiedzi RU Sopotu) przesuniętym na działkę kontrolną."""
    from dataclasses import replace

    from shapely import affinity, from_wkt

    from app.shared.geometry import GeometryPayload
    from tests.test_pog_multi_commune import _publish, _real_sopot_act

    act = _real_sopot_act()
    zone = next(f for f in act.features if f.feature_type == "planning_zone")
    point = from_wkt(zone.geometry.wkt).representative_point()
    dx, dy = _PARCEL_CENTRE[0] - point.x, _PARCEL_CENTRE[1] - point.y

    def move(geometry: GeometryPayload) -> GeometryPayload:
        return GeometryPayload(affinity.translate(from_wkt(geometry.wkt), dx, dy).wkt)

    moved = replace(
        act,
        boundary=move(act.boundary) if act.boundary is not None else None,
        features=tuple(replace(f, geometry=move(f.geometry)) for f in act.features),
    )
    with SessionLocal() as db:
        _publish(db, tmp_path, moved, label="failure-injection")


@contextmanager
def seeded_database(profile: str | None, tmp_path: Path) -> Iterator[None]:
    """Lokalne źródła w stanie „zdrowym” na czas komórki: ``bdot`` (wydanie powiatu 1465) albo ``pog`` (stan krajowy)."""
    from tests.bdot_support import import_package, purge_bdot

    if profile == "bdot":
        with SessionLocal() as db:
            purge_bdot(db)
            assert import_package(db, "1465", tmp_path).status == "succeeded"
    elif profile == "pog":
        _seed_pog(tmp_path)
    try:
        yield
    finally:
        if profile == "bdot":
            with SessionLocal() as db:
                purge_bdot(db)


def _fingerprint_diff(base: dict[str, Any], current: dict[str, Any], skip: frozenset[str] = frozenset()) -> list[str]:
    """Sekcje odcisku inne niż w odniesieniu, z obiema wartościami — bez tego błąd nie mówi, co się zmieniło."""
    return [f"{key}: {value!r} -> {current[key]!r}" for key, value in base.items() if key not in skip and current[key] != value]


# --- wykonanie komórki ------------------------------------------------------------------------------------------


def observe(source: str, scenario: str, make_env, tmp_path: Path) -> fm.CellResult:
    fault = fm.fault_for(source, scenario, tmp_path=tmp_path)
    if isinstance(fault, fm.NotApplicable):
        return fm.CellResult(source, scenario, applicable=False, na_reason=fault.reason)

    sd = fm.SOURCES[source]
    profile = None if scenario == "no_local_data" else sd.seed
    injector = fm.DbInjector(engine)
    try:
        with seeded_database(profile, tmp_path):
            return _observe(source, scenario, make_env, fault, profile, injector)
    finally:
        injector.remove()


def _observe(
    source: str, scenario: str, make_env, fault: Any, profile: str | None, injector: fm.DbInjector
) -> fm.CellResult:
    sd = fm.SOURCES[source]
    harness = make_env(scenario, source)
    base = baseline(harness, profile)
    if scenario == "empty_partition":
        with SessionLocal() as db:
            for statement in fm.EMPTY_PARTITION_SQL[source]:
                db.execute(sql_text(statement))
            db.commit()
    asyncio.run(clear_kiut_coverage_cache())
    clear_ru_pog_query_cache()
    result = fm.CellResult(source, scenario, applicable=True)

    stale_id: int | None = None
    if scenario == "stale_cache":
        first = harness.post(force_refresh=True)
        assert first.status_code == 200
        stale_id = first.body["analysis_id"]
        harness.age_analysis(stale_id, days=400)
        asyncio.run(clear_kiut_coverage_cache())
        clear_ru_pog_query_cache()
        harness.upstream.calls.clear()

    rows_before = harness.analysis_rows()
    if isinstance(fault, fm.DbFault):
        injector.install(fault)
    elif fault is not None:
        harness.upstream.faults[sd.route or ""] = fault
    exchange = harness.post(force_refresh=scenario == "stale_cache")
    result.http_status = exchange.status_code
    if exchange.status_code != 200:
        result.error_code = exchange.body.get("error")
        result.notes = str(exchange.body.get("detail", ""))[:200]
        result.expected = _expected_text(source, scenario)
        result.failures += _check_error_response(source, scenario, exchange, harness, rows_before)
        result.passed = not result.failures
        return result

    body = exchange.body
    analysis_id = body["analysis_id"]
    result.analysis_status = body["status"]
    view = fm.section_view(source, body)
    result.section_status = str(view.get("status"))
    result.reason_codes = list(view.get("reason_codes") or [])
    result.quality_status = view.get("quality_status")
    result.new_warning_codes = sorted(set(fm.warning_codes(body)) - set(base["warnings"]))
    result.unrouted_requests = len(harness.upstream.unrouted)
    result.foreign_host_requests = len(harness.upstream.foreign)
    current = fm.fingerprint(body)
    allowed = sd.affects
    changed = _fingerprint_diff({**base["fingerprint"], "quality": None}, {**current, "quality": None}, skip=allowed)
    result.other_sources_intact = not changed
    snapshot = harness.snapshot(analysis_id)
    result.snapshot_matches_response = fm.fingerprint(snapshot) == current
    calls_before = _sections_calls(harness)
    second = harness.post()
    same = second.status_code == 200 and second.body["analysis_id"] == analysis_id
    unchanged = second.status_code == 200 and fm.section_view(source, second.body) == view
    result.cache_second_request = (
        "hit:same_status" if same and unchanged and _sections_calls(harness) == calls_before
        else f"differs:{second.status_code}"
    )
    render_pdf = (source, scenario) in PDF_CELLS
    kind = "pdf" if render_pdf else "html"
    text = harness.report_text(analysis_id, render_pdf=render_pdf)
    result.report_checked = True
    _dump(kind, f"{source}-{scenario}.txt", text)
    result.notes = (result.notes + f" {kind}_len={len(text)}").strip()
    result.failures += _check_report(source, scenario, text, base["pdf"])
    harness.upstream.faults.clear()
    injector.remove()
    # Zapamiętana awaria (KIUT 5 min, POG — negative_ttl) NIE jest czyszczona: ``force_refresh`` ma ją ominąć (D-16, #383).
    if (source, scenario) == ("ru_pog", "wrong_crs"):
        # Wyjątek: odpowiedź w złym układzie jest dziś przyjmowana jako poprawna (wpis DODATNI w cache zapytań RU,
        # a ``force_refresh`` omija tylko wpisy ujemne). To osobna luka walidacji CRS (opisana w README wyników),
        # nie zapamiętana awaria, więc dla tej komórki czyścimy cache ręcznie.
        clear_ru_pog_query_cache()
    recovery_diff: list[str] = []
    recovered = harness.post(force_refresh=True)
    if recovered.status_code == 200:
        rec_view = fm.section_view(source, recovered.body)
        healed = (
            fm.fingerprint(recovered.body) == base["fingerprint"]
            and fm.warning_codes(recovered.body) == base["warnings"]
        )
        result.recovery_after_refresh = f"{rec_view.get('status')}:{'baseline' if healed else 'differs'}"
        recovery_diff = [] if healed else [
            *_fingerprint_diff(base["fingerprint"], fm.fingerprint(recovered.body)),
            f"ostrzeżenia: {sorted(set(base['warnings']) ^ set(fm.warning_codes(recovered.body)))}",
        ]
    else:
        result.recovery_after_refresh = f"http:{recovered.status_code}"
    result.failures += _evaluate(source, scenario, result, body, base, stale_id, text)
    if result.failures:
        # Tylko w komunikacie błędu: które sekcje różnią się od analizy zdrowej (odniesienie -> wynik).
        result.failures += [f"różnica: {item}" for item in [*changed, *recovery_diff]]
    result.passed = not result.failures
    return result


def _dump(kind: str, name: str, text: str) -> None:
    out = os.environ.get("FAILURE_INJECTION_DUMP")  # diagnostyka: teksty PDF/JSON komórek (duże, poza wynikami)
    if out:
        target = Path(out) / kind / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, "utf-8")


def _sections_calls(harness: Harness) -> int:
    """Liczba żądań do źródeł sekcji; ULDK jest pomijane (od #380 trafienie w cache po id nie pyta ULDK)."""
    return sum(count for route, count in harness.upstream.calls.items() if route != "uldk")


_ULDK_EXPECTED: dict[str, tuple[int, ...]] = {
    "timeout": (503,),
    "connection_reset": (503,),
    "http_5xx": (503,),
    "service_exception_200": (503, 502),
    "disallowed_source": (503, 502),
    "stale_cache": (503,),
    "empty_body": (502,),
    "html_instead_of_xml": (502,),
    "oversized_payload": (502, 503),
    "wrong_crs": (502, 422),
    "malformed": (502, 422),
}


def _check_error_response(
    source: str, scenario: str, exchange: Exchange, harness: Harness, rows_before: int
) -> list[str]:
    failures: list[str] = []
    if source != "uldk":
        return [f"HTTP {exchange.status_code} zamiast 200 dla awarii źródła pomocniczego"]
    if exchange.status_code >= 500 and exchange.status_code not in {502, 503, 504}:
        failures.append(f"surowy błąd serwera HTTP {exchange.status_code}")
    expected = _ULDK_EXPECTED.get(scenario)
    if expected and exchange.status_code not in expected:
        failures.append(f"ULDK {scenario}: HTTP {exchange.status_code}, oczekiwano {expected}")
    if exchange.body.get("request_id") is None or exchange.body.get("error") is None:
        failures.append("odpowiedź błędu bez kontraktu ErrorResponse (error/request_id)")
    if harness.analysis_rows() != rows_before:
        failures.append("zapisano analizę mimo nieudanej identyfikacji działki")
    if harness.upstream.unrouted or harness.upstream.foreign:
        failures.append("żądania poza zamrożoną macierzą")
    return failures


def _nospace(text: str) -> str:
    return re.sub(r"\s+", "", text)


# Sekcje, dla których awaria ma kończyć się dokładnie takim stanem (``unavailable``/``unknown`` itd.).
_FAILED_STATUSES: dict[str, set[str]] = {
    "kimpzp": {"unavailable", "unknown"},
    "ru_mpzp": {"unavailable", "unknown"},
    "ru_pog": {"unknown", "unavailable"},
    "isok": {"unavailable"},
    "gdos": {"unavailable"},
    "nmt_wcs": {"unavailable", "no_coverage"},
    "kiut_preview": {"unknown"},
    "kiut_vector": {"unavailable"},
    "pog_local": {"unknown", "unavailable", "no_coverage"},
    "bdot_road": {"no_coverage", "unavailable", "unknown"},
    "bdot_buildings": {"no_coverage", "unavailable", "unknown"},
    "land_cover": {"no_coverage", "unavailable", "unknown"},
    "egib": {"no_coverage", "unavailable", "unknown"},
    "bdot_release": {"no_coverage", "unavailable", "unknown"},
    "accessibility": {"no_coverage", "unavailable", "unknown"},
    "permits": {"no_coverage", "unavailable", "unknown"},
    "mpzp_vector": {"no_local_zones", "unknown"},
}
# Awaria bazy (źródło lokalne istnieje, ale zapytanie do niego zawodzi): wyłącznie jawny stan nieustalenia — nigdy
# ``no_match``, ``no_coverage`` (to „brak danych”, nie „błąd”) ani ``available``.
_DB_FAILED_STATUSES: set[str] = {"unavailable", "unknown"}

# Komórki, w których przyjęty kontrakt pozwala na inny stan niż „awaria” — każda jest jawnie opisana w README wyników.
_DESIGN_EXCEPTIONS: dict[tuple[str, str], tuple[set[str], str]] = {
    ("nmt_wcs", "service_exception_200"): (
        {"no_coverage"},
        "ExtentError WCS (żądane okno poza zasięgiem pokrycia) jest brakiem pokrycia, nie awarią; pochodne rastra "
        "pozostają nieustalone, a sekcja REST nadal dostarcza wysokości.",
    ),
}
# Kody ostrzeżeń/przyczyn akceptowane jako „właściwy kod” awarii źródła (dowolny z listy).
_EXPECTED_CODES: dict[str, tuple[str, ...]] = {
    "kimpzp": ("MPZP_DISCOVERY_UNAVAILABLE", "MPZP_DISCOVERY_UNKNOWN", "KIMPZP_"),
    "ru_mpzp": ("MPZP_RU_",),
    "ru_pog": ("POG_SOURCE_UNAVAILABLE", "POG_NO_CONFIRMED_SOURCE"),
    "isok": ("ISOK_WARNING", "SERVICE_", "INVALID_RESPONSE"),
    "gdos": ("GDOS_WARNING", "SERVICE_", "INVALID_RESPONSE"),
    "nmt_rest": ("NMT_WARNING",),
    "nmt_wcs": ("NMT_RELIEF_WARNING",),
    "mpzp_document": ("MPZP_DOCUMENT_UNAVAILABLE", "PARSER_", "MPZP_PARSER_EMPTY", "ZONE_NOT_IN_DOCUMENT"),
    "kiut_vector": ("KIUT_WARNING",),
    "pog_local": ("NO_LOCAL_RELEASE",),
    "bdot_road": ("ROAD_CONTEXT_NO_ACTIVE_RELEASE",),
    "bdot_buildings": ("NEIGHBOUR_BUILDINGS_NO_ACTIVE_RELEASE",),
    "land_cover": ("LAND_COVER_NO_ACTIVE_RELEASE",),
    "egib": ("EGIB_",),
    "bdot_release": ("ROAD_CONTEXT_NO_ACTIVE_RELEASE",),
}
_NEEDS_CODE_EXCEPT = {"kiut_preview", "mpzp_vector", "accessibility", "permits"}


def _risk_block(text: str, heading: str) -> str:
    index = _nospace(text).find(_nospace(heading))
    return _nospace(text)[index : index + 450] if index >= 0 else ""


def _check_report(source: str, scenario: str, text: str, base_text: str) -> list[str]:
    """Raport (PDF albo zasilający go HTML) z zapisanego snapshotu nie może twierdzić „brak ograniczeń/obiektów” dla niesprawdzonej sekcji."""
    failures: list[str] = []
    flat = _nospace(text)
    if source in {"isok", "gdos"}:
        heading = "Zagrożenie powodziowe (ISOK) Status sekcji" if source == "isok" else "(GDOŚ) Status sekcji"
        block = _risk_block(text, heading)
        if not block:
            failures.append(f"raport: brak bloku sekcji {source}")
        else:
            if "Brakobiektówwsprawdzonychpromieniach" in block or "sprawdzono" in block.replace("niesprawdzono", ""):
                failures.append(f"raport: blok {source} twierdzi, że sprawdzono i brak obiektów")
            if "niedostępne" not in block and "Nieudałosięsprawdzić" not in block:
                failures.append(f"raport: blok {source} nie mówi, że źródło było niedostępne")
    if source == "kimpzp" and "Nieznalezionomiejscowegoplanu" in flat:
        failures.append("raport: twierdzi, że nie znaleziono planu mimo awarii KIMPZP")
    if source == "kimpzp" and "błądźródła" not in flat and "Niesprawdzono" not in flat and "nieustalono,czyobowiązujeplan" not in flat:
        failures.append("raport: brak komunikatu o błędzie/nieustaleniu MPZP")
    if source == "ru_pog" and "niedostępne" not in flat:
        failures.append("raport: brak komunikatu o niedostępności POG")
    if source == "kiut_preview" and scenario == "empty_body":
        # D-15: pusta odpowiedź to „brak danych z usługi”; tabela KIUT w PDF nie może mówić o braku sieci/ograniczeń.
        block = flat.split("Tabela7.1.", 1)[-1].split("Tabela7.2.", 1)[0]
        if "brakdanychzusługi" not in block:
            failures.append("raport: pusta odpowiedź KIUT bez komunikatu „brak danych z usługi”")
        if re.search(r"brak(u)?(sieci|ogranicze)", block, re.IGNORECASE):
            failures.append("raport: tabela KIUT dla pustej odpowiedzi mówi o braku sieci/ograniczeń")
    elif source == "kiut_preview" and "Nieudałosięsprawdzićpokrycia" not in flat:
        failures.append("raport: brak komunikatu, że pokrycia KIUT nie sprawdzono")
    return failures


def _expected_text(source: str, scenario: str) -> str:
    if source == "uldk":
        return "kontrolowany błąd identyfikacji działki (ErrorResponse + request_id), brak zapisu analizy"
    exception = _DESIGN_EXCEPTIONS.get((source, scenario))
    if exception:
        return "/".join(sorted(exception[0])) + " (kontrakt źródła)"
    if source == "nmt_rest":
        return "available z zapasowych wysokości WCS + NMT_WARNING (bez zer)"
    if source == "mpzp_document":
        return "brak stref/parametrów z dokumentu + ostrzeżenie; sekcja MPZP nie jest ``available``"
    if scenario in fm.DB_SCENARIOS:
        return "/".join(sorted(_DB_FAILED_STATUSES)) + " + kod przyczyny (awaria bazy, nigdy no_match/no_coverage)"
    return "/".join(sorted(_FAILED_STATUSES[source]))


def _evaluate(
    source: str,
    scenario: str,
    result: fm.CellResult,
    body: dict[str, Any],
    base: dict[str, Any],
    stale_id: int | None,
    text: str,
) -> list[str]:
    failures: list[str] = []
    sd = fm.SOURCES[source]
    result.expected = _expected_text(source, scenario)
    if body["status"] == "complete":
        failures.append("analiza ``complete`` mimo awarii źródła")
    if result.unrouted_requests:
        failures.append(f"{result.unrouted_requests} żądań poza zamrożoną macierzą")
    if result.foreign_host_requests:
        failures.append("odpytano host spoza allowlisty")
    if not result.snapshot_matches_response:
        failures.append("zapisany snapshot różni się od odpowiedzi")
    if result.other_sources_intact is False:
        failures.append("awaria zmieniła niezależne sekcje")
    if result.cache_second_request != "hit:same_status":
        failures.append(f"cache: {result.cache_second_request}")
    if stale_id is not None and body["analysis_id"] == stale_id:
        failures.append("zwrócono przeterminowany wynik z cache zamiast nowej analizy")
    skip_recovery = (scenario == "disallowed_source" and source in fm.ALLOWLIST_BY_SETTING) or scenario in {
        "catalog_guard",
        "no_local_data",
        "empty_partition",
    }
    if not skip_recovery and not str(result.recovery_after_refresh).endswith(":baseline"):
        failures.append(f"po powrocie usługi analiza nie wraca do stanu zdrowego: {result.recovery_after_refresh}")
    view = fm.section_view(source, body)
    status = view.get("status")
    codes = result.reason_codes + result.new_warning_codes + fm.warning_codes(body)
    if scenario in fm.DB_SCENARIOS or scenario == "stale_cache" and fm.SOURCES[source].db_tables:
        return failures + _evaluate_db(source, scenario, result, view, body)
    if source == "nmt_rest":
        if view.get("min_height_m") in (None, 0, 0.0) or view.get("max_height_m") in (None, 0, 0.0):
            failures.append("NMT: zerowe/puste wysokości przy awarii REST")
        if status != "available" or "NMT_WARNING" not in result.new_warning_codes:
            failures.append("NMT REST: brak ostrzeżenia o awarii źródła")
        return failures
    if source == "mpzp_document":
        if view.get("status") == base["fingerprint"]["mpzp_document"]:
            failures.append("dokument: stan sekcji identyczny jak przy zdrowym dokumencie")
        if view.get("quality_status") == "available":
            failures.append("dokument: macierz jakości MPZP twierdzi ``available``")
        if not any(any(c.startswith(p) for p in _EXPECTED_CODES[source]) for c in result.new_warning_codes + result.reason_codes):
            failures.append("dokument: brak ostrzeżenia o niepobranym/nieczytelnym dokumencie")
        return failures
    allowed = _DESIGN_EXCEPTIONS.get((source, scenario), (_FAILED_STATUSES[source], ""))[0]
    if scenario == "catalog_guard" and source in {"ru_mpzp"}:
        if status is not None:
            failures.append("ru_mpzp: kanał zablokowany przez guard nie powinien raportować statusu")
        return failures
    if status not in allowed:
        failures.append(f"sekcja {source}: stan {status!r}, oczekiwano {sorted(allowed)}")
    if status in {"no_match", "available"} and source not in {"nmt_wcs"}:
        failures.append(f"sekcja {source}: awaria pokazana jako {status!r}")
    if source == "nmt_wcs":
        terrain = body["terrain"]
        if terrain.get("status") != "available" or not terrain.get("min_height_m"):
            failures.append("NMT WCS: awaria rastra zerwała wysokości z REST")
    if source not in _NEEDS_CODE_EXCEPT and _exception_key(source, scenario) not in _DESIGN_EXCEPTIONS and not any(
        any(c.startswith(prefix) for prefix in _EXPECTED_CODES[source]) for c in codes
    ):
        failures.append(f"sekcja {source}: brak oczekiwanego kodu przyczyny/ostrzeżenia ({_EXPECTED_CODES[source]})")
    if (source, scenario) == ("kiut_preview", "empty_body") and "KIUT_EMPTY_RESPONSE" not in result.reason_codes:
        failures.append("kiut_preview: pusta odpowiedź bez kodu przyczyny KIUT_EMPTY_RESPONSE")
    quality_section = sd.quality_section
    if quality_section in {"flood", "nature", "pog"} and view.get("quality_status") == "available":
        failures.append("macierz jakości sekcji twierdzi ``available``")
    return failures


def _evaluate_db(
    source: str, scenario: str, result: fm.CellResult, view: dict[str, Any], body: dict[str, Any]
) -> list[str]:
    """Awaria bazy: sekcja ``unavailable``/``unknown`` z kodem przyczyny, bez ``no_match``/``available`` i bez zer."""
    failures: list[str] = []
    if source == "mpzp_vector":
        if view.get("status") != "unknown":
            failures.append("mpzp_vector: brak ostrzeżenia MPZP_VECTOR_QUERY_FAILED przy awarii zapytania")
        return failures
    if source == "bdot_release":
        for key, value in view["siblings"].items():
            if value not in _DB_FAILED_STATUSES:
                failures.append(f"bdot_release: sekcja {key} ma stan {value!r} mimo awarii rejestru wydań")
    status = view.get("status")
    if status not in _DB_FAILED_STATUSES:
        failures.append(f"sekcja {source}: stan {status!r}, oczekiwano {sorted(_DB_FAILED_STATUSES)}")
    if not (result.reason_codes or result.new_warning_codes) and (source, scenario) != ("pog_local", "empty_partition"):
        failures.append(f"sekcja {source}: brak kodu przyczyny i ostrzeżenia")
    if view.get("quality_status") == "available":
        failures.append("macierz jakości sekcji twierdzi ``available``")
    return failures


def _exception_key(source: str, scenario: str) -> tuple[str, str]:
    return (source, scenario)


# --- testy ------------------------------------------------------------------------------------------------------


def _cells() -> list[tuple[str, str]]:
    return [(s, sc) for s in fm.SOURCES for sc in fm.SCENARIOS]


@pytest.mark.parametrize(("source", "scenario"), _cells())
def test_failure_matrix_cell(source: str, scenario: str, make_env, tmp_path: Path) -> None:
    result = observe(source, scenario, make_env, tmp_path)
    RESULTS.append(result)
    assert not result.failures, result.failures


def test_every_source_with_a_report_keeps_one_cell_rendered_to_pdf(tmp_path: Path) -> None:
    """``PDF_CELLS`` wskazuje istniejące, stosowalne komórki i pokrywa każde źródło poza ULDK (błąd zamiast raportu)."""
    assert {source for source, _ in PDF_CELLS} == set(fm.SOURCES) - {"uldk"}
    for source, scenario in sorted(PDF_CELLS):
        assert scenario in fm.SCENARIOS, (source, scenario)
        fault = fm.fault_for(source, scenario, tmp_path=tmp_path)
        assert not isinstance(fault, fm.NotApplicable), (source, scenario)


# --- kontrole: poprawna, pusta odpowiedź musi dać „brak wyniku”, nie „awarię” ------------------------------------



def _control_fault(source: str) -> fm.Fault | None:
    ct_html = "text/html; charset=utf-8"
    if source == "kimpzp":
        return fm.Fault(reply=fm.Reply(fm.contract_bytes("kimpzp/ruciane_nida_281604_5.0011.107.html"), content_type=ct_html))
    if source == "isok":
        return fm.Fault(
            reply=fm.Reply(
                b'<?xml version="1.0"?><wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
                b'numberMatched="0" numberReturned="0" timeStamp="2026-01-01T00:00:00Z"/>',
                content_type="text/xml; subtype=gml/3.2.1",
            )
        )
    if source == "nmt_rest":
        return fm.Fault(
            reply=fm.Reply(
                fm.contract_bytes("nmt_getminmaxbypolygon_brak_pokrycia.txt"), content_type="text/plain; charset=utf-8"
            )
        )
    if source == "kiut_preview":
        return fm.Fault(
            reply=fm.Reply(b"<html><body><p>brak wynik\xc3\xb3w</p></body></html>", content_type=ct_html)
        )
    return None


def _control_expectation(source: str, body: dict[str, Any]) -> list[str]:
    view = fm.section_view(source, body)
    status = view.get("status")
    ok = {
        "kimpzp": {"no_match", "not_found"},
        "ru_mpzp": {"no_match"},
        "isok": {"available"},
        "gdos": {"available"},
        "nmt_rest": {"no_coverage", "no_match", "unavailable_no_data", "available"},
        "kiut_preview": {"not_covered"},
        "ru_pog": {"no_match", "unknown", "not_found", "available"},
    }[source]
    failures = []
    if status not in ok:
        failures.append(f"kontrola {source}: stan {status!r}, oczekiwano {sorted(ok)}")
    if source in {"isok", "gdos"} and view.get("feature_count") not in (0,):
        failures.append(f"kontrola {source}: oczekiwano 0 obiektów, jest {view.get('feature_count')!r}")
    if source in {"kimpzp", "ru_mpzp", "isok", "gdos", "kiut_preview", "nmt_rest"} and (
        {"POG_SOURCE_UNAVAILABLE"} & set(fm.warning_codes(body))
    ):
        failures.append("kontrola: ostrzeżenie o niedostępności źródła przy poprawnej, pustej odpowiedzi")
    if source == "ru_pog" and "POG_SOURCE_UNAVAILABLE" in fm.warning_codes(body):
        failures.append("kontrola ru_pog: POG_SOURCE_UNAVAILABLE przy poprawnej odpowiedzi")
    return failures


CONTROL_SOURCES = ("kimpzp", "ru_mpzp", "ru_pog", "isok", "gdos", "nmt_rest", "kiut_preview", "uldk")


@pytest.mark.parametrize("source", CONTROL_SOURCES)
def test_control_valid_empty_response(source: str, make_env) -> None:
    harness = make_env("control_valid_empty", source)
    asyncio.run(clear_kiut_coverage_cache())
    clear_ru_pog_query_cache()
    result = fm.CellResult(source, "control_valid_empty", applicable=True)
    result.expected = "poprawna pusta odpowiedź => brak wyniku (nie awaria)"
    if source == "uldk":
        fixture = fm.contract_bytes("uldk/brak_wynikow_nieistniejaca_dzialka.txt")
        harness.upstream.faults["uldk"] = fm.Fault(reply=fm.Reply(fixture, content_type="text/plain; charset=utf-8"))
        exchange = harness.post(force_refresh=True)
        result.http_status = exchange.status_code
        result.error_code = exchange.body.get("error")
        if exchange.status_code != 404 or result.error_code != "PARCEL_NOT_FOUND":
            result.failures.append(f"ULDK brak wyników: {exchange.status_code} {result.error_code}")
    else:
        fault = _control_fault(source)
        if fault is not None:
            harness.upstream.faults[fm.SOURCES[source].route or ""] = fault
        exchange = harness.post(force_refresh=True)
        result.http_status = exchange.status_code
        if exchange.status_code != 200:
            result.failures.append(f"HTTP {exchange.status_code}")
        else:
            body = exchange.body
            view = fm.section_view(source, body)
            result.analysis_status = body["status"]
            result.section_status = str(view.get("status"))
            result.reason_codes = list(view.get("reason_codes") or [])
            result.new_warning_codes = fm.warning_codes(body)
            result.failures += _control_expectation(source, body)
    result.passed = not result.failures
    RESULTS.append(result)
    assert not result.failures, result.failures


def test_both_terrain_sources_failing_leaves_terrain_unavailable(make_env, tmp_path: Path) -> None:
    harness = make_env("both_nmt", "nmt_rest")
    harness.upstream.faults["nmt_rest"] = fm.timeout_fault()
    harness.upstream.faults["nmt_wcs"] = fm.timeout_fault()
    exchange = harness.post(force_refresh=True)
    assert exchange.status_code == 200
    terrain = exchange.body["terrain"]
    assert terrain["status"] in {"unavailable", "unknown"}
    assert terrain.get("min_height_m") in (None,)
    assert terrain.get("max_height_m") in (None,)
    assert exchange.body["status"] != "complete"


# --- zapis wyników (tylko pod ``FAILURE_INJECTION_OUT``; testy nigdy nie piszą poza ``tmp_path``) ---------------


@pytest.fixture(scope="module", autouse=True)
def write_results():
    out = os.environ.get("FAILURE_INJECTION_OUT")
    if out and os.environ.get("PYTEST_XDIST_WORKER"):
        # ``RESULTS`` żyje w jednym procesie; przy ``-n`` pliki wyników obejmowałyby tylko część komórek.
        pytest.fail("FAILURE_INJECTION_OUT wymaga przebiegu bez -n (pełna macierz w jednym procesie)", pytrace=False)
    yield
    if not out or not RESULTS:
        return
    fm.write_results(Path(out), RESULTS)


def test_failures_are_cached_only_with_short_negative_ttl() -> None:
    """Awaria źródła nie może siedzieć w cache dłużej niż kilka minut (nie jest „ważnym pustym wynikiem”)."""
    from app.services import kiut_coverage

    assert kiut_coverage.KIUT_COVERAGE_UNKNOWN_CACHE_TTL_S <= 15 * 60
    assert settings.ru_pog_cache_negative_ttl_seconds <= 15 * 60


# --- awaria całej bazy w trakcie żądania (bez źródła lokalnego do degradacji) ---------------------------------------


@pytest.mark.parametrize("kind", ["connection_lost", "table_missing", "timeout"])
def test_database_failure_of_the_analysis_store_is_a_controlled_503_not_a_raw_500(kind: str, make_env) -> None:
    """Identyfikacja działki działa, ale magazyn analiz (cache/zapis) jest niedostępny: kontrolowany 503 z ``request_id``."""
    harness = make_env("db_store", "uldk")
    injector = fm.DbInjector(engine)
    injector.install(fm.DbFault(kind, ("analyses",)))
    try:
        exchange = harness.post(force_refresh=True)
    finally:
        injector.remove()
    assert injector.hits >= 1
    assert exchange.status_code == 503, (exchange.status_code, exchange.body)
    assert exchange.body["error"] == "DATABASE_UNAVAILABLE"
    assert exchange.body["request_id"] and exchange.request_id == exchange.body["request_id"]
    assert harness.analysis_rows() == 0
    recovered = harness.post(force_refresh=True)
    assert recovered.status_code == 200
