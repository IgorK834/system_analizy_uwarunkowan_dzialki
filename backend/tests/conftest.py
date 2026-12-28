"""Wspólne fixture'y testów backendu."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg2
import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Musi stać przed importami ``app``: w procesie roboczym xdist ustawia jego bazę i katalogi.
from tests import xdist_support

from app.core.rate_limit import reset_all_rate_limiters
from app.core.settings import settings
from app.modules.analysis.infrastructure.terrain_raster import clear_native_grid_cache
from app.modules.planning.composition import clear_ru_pog_query_cache

_ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


def pytest_configure(config: pytest.Config) -> None:
    """Przy ``-n``: baza na proces, podział pracy i kontrola liczby testów (``tests/xdist_support.py``)."""
    xdist_support.register_controller(config)


@pytest.fixture(autouse=True)
def terrain_relief_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Zwykłe CI nie odpytuje WCS NMT (BK-302).

    Pochodne rastra są domyślnie wyłączone, a testy BK-302 włączają je jawnie i
    wstrzykują zamrożone odpowiedzi z ``tests/fixtures/terrain``. Pamięć
    DescribeCoverage jest czyszczona, aby testy nie zależały od kolejności.
    """
    monkeypatch.setattr(settings, "terrain_relief_enabled", False)
    clear_native_grid_cache()


@pytest.fixture(autouse=True)
def report_basemap_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testy nie pobierają kafli ortofotomapy przy zapisie analizy (#334): podkład map raportu jest wyłączony, dopóki
    test nie włączy go jawnie i nie wstrzyknie zamrożonych kafli (``tests/fixtures/source_contracts/orto_wmts_*``)."""
    monkeypatch.setattr(settings, "report_map_basemap_enabled", False)


@pytest.fixture(autouse=True)
def heritage_context_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testy nie odpytują usług NID (#314): kontekst zabytków jest wyłączony, dopóki test nie włączy go jawnie i nie wstrzyknie
    zamrożonych odpowiedzi (``tests/fixtures/source_contracts/nid_heritage``). Pamięć warstw WFS jest czyszczona między testami."""
    from app.modules.analysis.infrastructure.heritage_nid import reset_layer_cache

    monkeypatch.setattr(settings, "heritage_enabled", False)
    reset_layer_cache()


@pytest.fixture(autouse=True)
def soils_context_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testy nie odpytują WMS Mapy glebowo-rolniczej GUGiK (#321): sekcja gleb jest wyłączona, dopóki test nie włączy jej jawnie i nie
    wstrzyknie zamrożonych odpowiedzi (``tests/fixtures/source_contracts/soil_agri_wms``)."""
    monkeypatch.setattr(settings, "soils_enabled", False)


@pytest.fixture(autouse=True)
def special_zones_context_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testy nie odpytują usługi Port Polska (CPK) (#322): strefy ochronne są wyłączone, dopóki test nie włączy ich jawnie i nie
    wstrzyknie zamrożonych odpowiedzi (``tests/fixtures/source_contracts/cpk_wfs``)."""
    monkeypatch.setattr(settings, "special_zones_enabled", False)


@pytest.fixture(autouse=True)
def nuisances_context_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testy nie odpytują Bazy Azbestowej (#319): zagrożenia i uciążliwości są wyłączone, dopóki test nie włączy ich jawnie i nie wstrzyknie
    zamrożonych odpowiedzi (``tests/fixtures/source_contracts/bazaazbestowa_wfs``)."""
    monkeypatch.setattr(settings, "nuisances_enabled", False)


@pytest.fixture(autouse=True)
def market_context_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testy nie odpytują usługi RCN (BK-802): kontekst rynku jest wyłączony, dopóki test nie włączy go jawnie i nie
    wstrzyknie zamrożonych odpowiedzi (``tests/fixtures/source_contracts/rcn``)."""
    monkeypatch.setattr(settings, "market_context_enabled", False)
    monkeypatch.setattr(settings, "additional_constraints_enabled", False)


@pytest.fixture(autouse=True)
def ru_mpzp_acts_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testy nie odpytują Rejestru Urbanistycznego (AU-101) — kanał ``mpzp_ru`` jest wyłączony, dopóki test
    nie wstrzyknie źródła (``fetch_ru_channel(source=...)``) albo nie włączy go jawnie."""
    monkeypatch.setattr(settings, "ru_mpzp_acts_enabled", False)
    monkeypatch.setattr(settings, "municipal_zone_symbols_enabled", False)


@pytest.fixture(autouse=True)
def ru_pog_discovery_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testy nie odpytują WFS ``app-pog`` Rejestru Urbanistycznego (AU-105) — discovery RU jest wyłączone, dopóki
    test nie włączy go jawnie i nie podstawi zamrożonych odpowiedzi (``tests/ru_pog_fixtures``). Cache zapytań
    procesu jest czyszczony, żeby wynik jednego testu nie był trafieniem w następnym."""
    monkeypatch.setattr(settings, "ru_pog_discovery_enabled", False)
    clear_ru_pog_query_cache()


@pytest.fixture(autouse=True)
def enable_app_loggers() -> None:
    """``alembic/env.py`` woła ``fileConfig``, które domyślnie wyłącza istniejące loggery.

    Testy migracji wykonują ``alembic upgrade`` w procesie pytest, więc bez tego loggery ``app.*``
    byłyby wyłączone dla testów uruchamianych po nich i ``caplog`` nie widziałby ich wpisów.
    """
    for name, logger in list(logging.root.manager.loggerDict.items()):
        if name.startswith("app.") and isinstance(logger, logging.Logger):
            logger.disabled = False


@pytest.fixture(autouse=True)
def reset_pog_state_caches() -> None:
    """Cache zbioru wersji aktów per numer stanu (ADR-026) jest globalny w procesie, a numery stanów w bazach testów
    (jednorazowe bazy testów migracji, baza aplikacji po ``down -v``) zaczynają się od 1 — bez resetu numer stanu z
    jednej bazy trafiałby w cache innej i zwracał cudzy zbiór wersji. W produkcji rejestr nie jest odtwarzany, więc
    numer stanu jednoznacznie wyznacza zbiór wersji."""
    from app.modules.planning.composition import pog_tile_cache
    from app.modules.planning.infrastructure.mvt import active_versions_cache, ready_map_versions, state_meta_cache

    active_versions_cache.clear()
    state_meta_cache.clear()
    ready_map_versions.clear()
    pog_tile_cache().clear()


@pytest.fixture(autouse=True)
def rate_limit_memory_backend(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Testy limitera zwykle używają licznika lokalnego procesu (bez bazy i bez współdzielenia stanu między testami);
    wspólny licznik PostgreSQL (#339) sprawdza ``test_rate_limit_shared`` — ustawia ``rate_limit_backend`` sam."""
    if request.module.__name__.rsplit(".", 1)[-1] != "test_rate_limit_shared":
        monkeypatch.setattr(settings, "rate_limit_backend", "memory")


@pytest.fixture(autouse=True)
def reset_rate_limiters() -> None:
    """Liczniki limitów są globalne w procesie — testy nie mogą się nimi dzielić."""
    reset_all_rate_limiters()


# BK-306: moduły testowe, które wykonują ``alembic upgrade``/``downgrade`` (a
# więc modyfikują strukturę tabel) na żywej bazie. Uruchamiane wielokrotnie na
# tej samej bazie co aplikacja, zostawiały ją w pośredniej rewizji i zjadały
# limit 1600 atrybutów PostgreSQL na tabelę (dropnięte kolumny nadal liczą się
# do attnum) — patrz sekcja "Reset bazy danych" w README. Te moduły dostają
# jednorazową bazę utworzoną z szablonu ``template_postgis`` zamiast bazy
# aplikacji; pozostałe testy integracyjne (współdzielące marker
# ``pytest.mark.integration``, ale nieużywające alembic downgrade) nadal
# korzystają z bazy wskazanej przez ``DATABASE_URL``.
_MIGRATION_TEST_MODULES = frozenset(
    {
        "test_alembic_integration",
        "test_migration_016_pog_status",
        "test_migration_017_pog_provenance",
        "test_migration_018_019_mpzp",
        "test_migration_020_021",
        "test_migration_022",
        "test_migration_023",
        "test_migration_026",
        "test_migration_029",
        "test_migration_030",
        "test_migration_031",
        "test_migration_036",
        "test_migration_037",
        "test_migration_037_data",
        "test_migration_038",
        "test_migration_040",
        "test_migration_039",
        "test_versioned_model",
        # Równoległe transakcje rejestrują KIMPZP od zera; zatwierdzonych danych nie wolno współdzielić z innymi testami.
        "test_document_concurrency",
    }
)


def _server_url(dbname: str, *, driver: bool) -> str:
    """URL do innej bazy na tym samym serwerze co ``settings.database_url``.

    Z ``driver=True`` zwraca URL SQLAlchemy (np. ``postgresql+psycopg2://``);
    z ``driver=False`` zwraca DSN akceptowany bezpośrednio przez ``psycopg2``
    (bez sufiksu sterownika), używany do operacji administracyjnych
    (CREATE/DROP DATABASE), których nie można wykonać w transakcji SQLAlchemy.
    """
    parts = urlsplit(settings.database_url)
    scheme = parts.scheme if driver else parts.scheme.split("+", 1)[0]
    return urlunsplit((scheme, parts.netloc, f"/{dbname}", "", ""))


@pytest.fixture(scope="module", autouse=True)
def _isolated_migration_database(request: pytest.FixtureRequest):
    """Izoluje testy alembic/wersjonowanego modelu w jednorazowej bazie.

    Tworzy bazę ``test_migrations_<losowy sufiks>`` z szablonu
    ``template_postgis`` (te same rozszerzenia PostGIS co baza aplikacji),
    przełącza na nią silnik zaimportowany przez testowany moduł
    (``from app.db.session import engine``/``SessionLocal``) oraz URL,
    którego ``alembic/env.py`` używa do migracji (zmienna
    ``ALEMBIC_DATABASE_URL_OVERRIDE``), a po zakończeniu modułu bazę usuwa —
    niezależnie od wyniku testów (upgrade do ``head`` na końcu jest
    obowiązkiem samych testów, patrz zadanie 2 w README).
    """
    module_name = request.module.__name__.rsplit(".", 1)[-1]
    if module_name not in _MIGRATION_TEST_MODULES:
        yield
        return

    db_name = f"test_migrations_{uuid.uuid4().hex[:16]}"
    admin_dsn = _server_url("postgres", driver=False)

    admin_conn = psycopg2.connect(admin_dsn)
    admin_conn.autocommit = True
    try:
        with admin_conn.cursor() as cur:
            cur.execute(f'CREATE DATABASE "{db_name}" TEMPLATE template_postgis')
    finally:
        admin_conn.close()

    fresh_url = _server_url(db_name, driver=True)
    new_engine = create_engine(fresh_url, pool_pre_ping=True)

    patcher = pytest.MonkeyPatch()
    patcher.setenv("ALEMBIC_DATABASE_URL_OVERRIDE", fresh_url)
    # Niektóre testy w tych modułach (np. przypadki bez własnego
    # ``command.upgrade``) zakładają bazę już zmigrowaną do head — tak jak
    # dotąd zakładały to, korzystając ze współdzielonej bazy aplikacji.
    # Testy, które same wykonują upgrade/downgrade, robią to niezależnie
    # (upgrade do head jest idempotentny).
    alembic_command.upgrade(AlembicConfig(str(_ALEMBIC_INI)), "head")
    if hasattr(request.module, "engine"):
        patcher.setattr(request.module, "engine", new_engine)
    if hasattr(request.module, "SessionLocal"):
        patcher.setattr(
            request.module,
            "SessionLocal",
            sessionmaker(autocommit=False, autoflush=False, bind=new_engine),
        )

    try:
        yield
    finally:
        patcher.undo()
        new_engine.dispose()
        admin_conn = psycopg2.connect(admin_dsn)
        admin_conn.autocommit = True
        try:
            with admin_conn.cursor() as cur:
                cur.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = %s AND pid <> pg_backend_pid()",
                    (db_name,),
                )
                cur.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
        finally:
            admin_conn.close()


# ADR-026: krajowy stan POG jest jeden na bazę, więc dane POG zatwierdzone (``commit``) przez jeden test byłyby
# widoczne dla kolejnych. Testy integracyjne zaczynają od pustego stanu POG; testy zapisujące w transakcji wycofywanej po
# teście nie zostawiają śladu i nie wymagają sprzątania.
_POG_CLEANUP_STATEMENTS = (
    "DELETE FROM import_jobs",
    "DELETE FROM pog_ru_catalog",
    "DELETE FROM import_runs WHERE importer_version = 'pog-national-v1'",
    "DELETE FROM pog_area_summary_zones",
    "DELETE FROM pog_area_summaries",
    "DELETE FROM pog_map_acts",
    "DELETE FROM pog_map_zones",
    "DELETE FROM pog_map_overlays",
    "DELETE FROM pog_registry_entries",
    "DELETE FROM pog_registry_states",
    "DELETE FROM pog_formal_documents WHERE planning_act_version_id IN "
    "(SELECT pav.id FROM planning_act_versions pav JOIN planning_acts pa ON pa.id = pav.planning_act_id WHERE pa.kind = 'pog')",
    "DELETE FROM pog_act_metadata_records WHERE planning_act_version_id IN "
    "(SELECT pav.id FROM planning_act_versions pav JOIN planning_acts pa ON pa.id = pav.planning_act_id WHERE pa.kind = 'pog')",
    "DELETE FROM planning_features WHERE planning_act_version_id IN "
    "(SELECT pav.id FROM planning_act_versions pav JOIN planning_acts pa ON pa.id = pav.planning_act_id WHERE pa.kind = 'pog')",
    "DELETE FROM plan_boundaries WHERE planning_act_version_id IN "
    "(SELECT pav.id FROM planning_act_versions pav JOIN planning_acts pa ON pa.id = pav.planning_act_id WHERE pa.kind = 'pog')",
    "DELETE FROM planning_act_versions WHERE planning_act_id IN (SELECT id FROM planning_acts WHERE kind = 'pog')",
    "DELETE FROM planning_acts WHERE kind = 'pog'",
)


@pytest.fixture(autouse=True)
def clean_pog_registry(request: pytest.FixtureRequest):
    if request.node.get_closest_marker("integration") is None:
        yield
        return
    from sqlalchemy import text

    from app.db.session import SessionLocal

    with SessionLocal() as db:
        dirty = db.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM planning_acts WHERE kind = 'pog') "
                "OR EXISTS (SELECT 1 FROM pog_registry_states) OR EXISTS (SELECT 1 FROM import_jobs) "
                "OR EXISTS (SELECT 1 FROM pog_ru_catalog) "
                "OR EXISTS (SELECT 1 FROM import_runs WHERE importer_version = 'pog-national-v1')"
            )
        ).scalar_one()
        if dirty:
            for statement in _POG_CLEANUP_STATEMENTS:
                db.execute(text(statement))
            db.commit()
    yield
