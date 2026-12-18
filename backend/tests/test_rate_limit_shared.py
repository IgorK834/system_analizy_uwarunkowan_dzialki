"""Wspólny limiter, wielu workerów i migracje jako osobny krok (#339, ADR-041).

Testy z bazą używają prawdziwego PostgreSQL (tabela ``rate_limit_counters`` z migracji 050) i prawdziwych procesów
systemowych (``spawn``): dwa procesy aplikacji dzielą jeden limit, trzy równoległe migracje nie psują schematu.
"""

from __future__ import annotations

import multiprocessing
import os
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg2
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core import rate_limit as rate_limit_module
from app.core.rate_limit import rate_limit, reset_shared_rate_limit_counters
from app.core.rate_limit_store import SharedWindowStore, shared_store
from app.core.settings import Settings, settings
from app.core.startup_checks import (
    StartupConfigurationError,
    check_startup,
    connection_budget_used,
    detected_workers,
    pool_sizing,
)
from app.db import migrate as migrate_module

pytestmark = pytest.mark.integration

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _config(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


# --- Wspólne liczniki w PostgreSQL ---


def _app(policy: str, limit: int) -> TestClient:
    app = FastAPI()

    @app.get("/limited", dependencies=[Depends(rate_limit(limit, name=policy))])
    async def limited() -> dict[str, str]:
        return {"ok": "yes"}

    return TestClient(app)


def _child(policy: str, limit: int, requests: int, queue: multiprocessing.Queue) -> None:  # type: ignore[type-arg]
    """Jeden proces aplikacji (własna pamięć, własny limiter lokalny, wspólna baza)."""
    client = _app(policy, limit)
    statuses = [client.get("/limited").status_code for _ in range(requests)]
    queue.put(statuses)


@pytest.fixture
def policy() -> Iterator[str]:
    name = f"t339-{uuid.uuid4().hex[:12]}"
    yield name
    store = shared_store()
    assert store is not None
    with store._engine.connect() as connection:
        connection.execute(text("DELETE FROM rate_limit_counters WHERE policy = :p"), {"p": name})


def test_two_processes_share_one_limit_not_two(policy: str) -> None:
    """Dwa procesy po 8 żądań z limitem 10: łącznie dokładnie 10 odpowiedzi 200 (a nie 16 = 2 × 10 ograniczone żądaniami)."""
    limit, per_process = 10, 8
    context = multiprocessing.get_context("spawn")
    queue = context.Queue()
    processes = [context.Process(target=_child, args=(policy, limit, per_process, queue)) for _ in range(2)]
    for process in processes:
        process.start()
    results = [queue.get(timeout=120) for _ in processes]
    for process in processes:
        process.join(timeout=60)
        assert process.exitcode == 0

    statuses = [status for batch in results for status in batch]
    assert statuses.count(200) == limit
    assert statuses.count(429) == 2 * per_process - limit
    assert set(statuses) == {200, 429}


def test_without_the_shared_store_two_processes_would_double_the_limit(
    policy: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kontrola testu: z licznikiem lokalnym (``RATE_LIMIT_BACKEND=memory``) każdy proces ma własne 10 — razem 16 × 200."""
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "memory")
    context = multiprocessing.get_context("spawn")
    queue = context.Queue()
    processes = [context.Process(target=_child, args=(policy, 10, 8, queue)) for _ in range(2)]
    for process in processes:
        process.start()
    statuses = [status for _ in processes for status in queue.get(timeout=120)]
    for process in processes:
        process.join(timeout=60)

    assert statuses.count(200) == 16


def test_shared_counter_window_resets_and_reports_retry_after(policy: str) -> None:
    store = shared_store()
    assert store is not None

    first = store.hit(policy, "client", 1.0)
    second = store.hit(policy, "client", 1.0)
    assert first is not None and second is not None
    assert (first[0], second[0]) == (1, 2)
    assert 0 < second[1] <= 1.0
    time.sleep(1.1)
    after = store.hit(policy, "client", 1.0)
    assert after is not None and after[0] == 1


def test_policies_and_clients_have_independent_counters(policy: str) -> None:
    store = shared_store()
    assert store is not None

    first = store.hit(policy, "client-1", 60)
    other_client = store.hit(policy, "client-2", 60)
    other_policy = store.hit(f"{policy}-b", "client-1", 60)
    again = store.hit(policy, "client-1", 60)
    assert first is not None and other_client is not None and other_policy is not None and again is not None
    assert (first[0], other_client[0], other_policy[0], again[0]) == (1, 1, 1, 2)
    with store._engine.connect() as connection:
        connection.execute(text("DELETE FROM rate_limit_counters WHERE policy = :p"), {"p": f"{policy}-b"})


@pytest.fixture
def real_app_client(policy: str) -> Iterator[TestClient]:
    """Prawdziwa aplikacja (handlery błędów, CORS, ``request_id``) z dodatkową trasą z limitem 1/min."""
    from app.main import app as real_app

    path = f"/__t339/{policy}"
    real_app.add_api_route(path, _limited_endpoint, dependencies=[Depends(rate_limit(1, name=policy))])
    try:
        yield TestClient(real_app)
    finally:
        real_app.router.routes[:] = [r for r in real_app.router.routes if getattr(r, "path", None) != path]


async def _limited_endpoint() -> dict[str, str]:
    return {"ok": "yes"}


_ORIGIN = {"Origin": "http://localhost:3000"}


def test_exceeding_the_shared_limit_keeps_the_429_contract(policy: str, real_app_client: TestClient) -> None:
    url = f"/__t339/{policy}"

    first = real_app_client.get(url, headers=_ORIGIN)
    second = real_app_client.get(url, headers=_ORIGIN)

    assert first.status_code == 200
    assert second.status_code == 429
    body = second.json()
    assert body["error"] == "RATE_LIMITED"
    assert body["request_id"] == second.headers["X-Request-ID"]
    assert int(second.headers["Retry-After"]) >= 1
    assert second.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"


# --- Awaria bazy ---


class _ExplodingEngine:
    calls = 0

    def connect(self) -> object:
        _ExplodingEngine.calls += 1
        raise RuntimeError("baza niedostępna")


def test_database_outage_degrades_to_the_local_limit_without_500(
    policy: str, real_app_client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Fail-soft: baza nie działa → licznik lokalny procesu (limit nadal obowiązuje, 429 z kontraktem), nigdy 500."""
    _ExplodingEngine.calls = 0
    broken = SharedWindowStore(_ExplodingEngine(), cooldown_seconds=30)  # type: ignore[arg-type]
    monkeypatch.setattr(rate_limit_module, "shared_store", lambda: broken)
    url = f"/__t339/{policy}"

    responses = [real_app_client.get(url, headers=_ORIGIN) for _ in range(3)]

    assert [r.status_code for r in responses] == [200, 429, 429]
    assert _ExplodingEngine.calls == 1  # obwód otwarty: kolejne żądania nie czekają na bazę
    assert any("liczony lokalnie" in record.getMessage() for record in caplog.records)
    blocked = responses[1]
    assert blocked.json()["error"] == "RATE_LIMITED"
    assert blocked.json()["request_id"] == blocked.headers["X-Request-ID"]
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"


def test_circuit_closes_after_the_cooldown() -> None:
    _ExplodingEngine.calls = 0
    store = SharedWindowStore(_ExplodingEngine(), cooldown_seconds=0.2)  # type: ignore[arg-type]

    assert store.hit("p", "k", 60) is None
    assert store.hit("p", "k", 60) is None
    assert _ExplodingEngine.calls == 1
    time.sleep(0.3)
    assert store.hit("p", "k", 60) is None
    assert _ExplodingEngine.calls == 2


def test_reset_shared_counters_clears_the_table(policy: str) -> None:
    store = shared_store()
    assert store is not None
    store.hit(policy, "client", 60)

    reset_shared_rate_limit_counters()

    again = store.hit(policy, "client", 60)
    assert again is not None and again[0] == 1


# --- Start z wieloma workerami i pula połączeń ---


def test_startup_refuses_several_workers_without_a_secret() -> None:
    with pytest.raises(StartupConfigurationError, match="ACCESS_TOKEN_SECRET"):
        check_startup(_config(web_concurrency=4), argv=["uvicorn"])


def test_startup_refuses_workers_flag_without_a_secret() -> None:
    with pytest.raises(StartupConfigurationError, match="ACCESS_TOKEN_SECRET"):
        check_startup(_config(), argv=["uvicorn", "app.main:app", "--workers", "2"])
    with pytest.raises(StartupConfigurationError, match="ACCESS_TOKEN_SECRET"):
        check_startup(_config(), argv=["gunicorn", "-w", "3"])
    with pytest.raises(StartupConfigurationError, match="ACCESS_TOKEN_SECRET"):
        check_startup(_config(), argv=["uvicorn", "--workers=2"])


def test_startup_refuses_the_production_profile_without_a_secret() -> None:
    with pytest.raises(StartupConfigurationError, match="production"):
        check_startup(_config(app_env="production"), argv=["uvicorn"])


def test_startup_allows_workers_and_production_with_a_secret() -> None:
    check_startup(_config(web_concurrency=4, access_token_secret="x" * 32), argv=["uvicorn"])
    check_startup(_config(app_env="production", access_token_secrets="k1:" + "y" * 32), argv=["uvicorn"])


def test_startup_allows_a_single_dev_worker_without_a_secret() -> None:
    check_startup(_config(), argv=["uvicorn", "--workers", "1"])


def test_detected_workers_takes_the_larger_of_env_and_flag() -> None:
    assert detected_workers(_config(web_concurrency=3), argv=["uvicorn", "--workers", "2"]) == 3
    assert detected_workers(_config(web_concurrency=1), argv=["uvicorn", "--workers", "5"]) == 5
    assert detected_workers(_config(), argv=["uvicorn", "--workers", "abc"]) == 1


@pytest.mark.parametrize("workers", [1, 2, 4, 8, 16])
def test_derived_pool_fits_the_connection_budget(workers: int) -> None:
    config = _config()
    pool, overflow = pool_sizing(config, workers)

    assert pool >= 1
    assert connection_budget_used(config, workers) <= config.db_connection_budget


def test_single_worker_keeps_the_sqlalchemy_defaults() -> None:
    assert pool_sizing(_config(), 1) == (5, 10)


def test_explicit_pool_over_the_budget_is_refused() -> None:
    config = _config(web_concurrency=4, access_token_secret="s" * 32, db_pool_size=20, db_max_overflow=20)

    with pytest.raises(StartupConfigurationError, match="DB_CONNECTION_BUDGET"):
        check_startup(config, argv=["uvicorn"])


def test_blank_pool_variables_mean_derived(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_POOL_SIZE", "")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "")

    config = Settings(_env_file=None)

    assert config.db_pool_size is None and config.db_max_overflow is None


def _import_main(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    merged = {**os.environ, "ACCESS_TOKEN_SECRET": "", "ACCESS_TOKEN_SECRETS": "", **env}
    return subprocess.run(
        [sys.executable, *args, "-c", "import sys; sys.argv = ['uvicorn'] + sys.argv[1:]; import app.main"],
        cwd=BACKEND_DIR,
        env=merged,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_importing_the_app_in_a_real_process_refuses_two_workers_without_a_secret() -> None:
    refused = _import_main({"WEB_CONCURRENCY": "2"})
    allowed = _import_main({"WEB_CONCURRENCY": "2", "ACCESS_TOKEN_SECRET": "s" * 32})

    assert refused.returncode != 0
    assert "StartupConfigurationError" in refused.stderr and "ACCESS_TOKEN_SECRET" in refused.stderr
    assert allowed.returncode == 0, allowed.stderr


# --- Migracje: blokada doradcza i równoległy start ---


def _server_dsn(dbname: str) -> str:
    parts = urlsplit(settings.database_url)
    return urlunsplit((parts.scheme.split("+", 1)[0], parts.netloc, f"/{dbname}", "", ""))


def _server_url(dbname: str) -> str:
    parts = urlsplit(settings.database_url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{dbname}", "", ""))


@pytest.fixture
def fresh_database() -> Iterator[str]:
    """Pusta baza z szablonu PostGIS (bez schematu aplikacji); zwraca URL SQLAlchemy."""
    name = f"test_migrate_{uuid.uuid4().hex[:12]}"
    admin = psycopg2.connect(_server_dsn("postgres"))
    admin.autocommit = True
    with admin.cursor() as cursor:
        cursor.execute(f'CREATE DATABASE "{name}" TEMPLATE template_postgis')
    try:
        yield _server_url(name)
    finally:
        with admin.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()


def _run_migrate(url: str, **extra_env: str) -> subprocess.Popen[str]:
    env = {**os.environ, "DATABASE_URL": url, "ALEMBIC_DATABASE_URL_OVERRIDE": url, **extra_env}
    return subprocess.Popen(
        [sys.executable, "-m", "app.db.migrate"],
        cwd=BACKEND_DIR,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _head_revision() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    head = ScriptDirectory.from_config(config).get_current_head()
    assert head is not None
    return head


def test_three_containers_starting_in_parallel_migrate_once_without_errors(fresh_database: str) -> None:
    """3 równoległe ``python -m app.db.migrate`` na pustej bazie: wszystkie kończą się kodem 0, schemat jest na head."""
    processes = [_run_migrate(fresh_database) for _ in range(3)]
    outputs = [(process.communicate(timeout=300), process.returncode) for process in processes]

    for (_, stderr), code in outputs:
        assert code == 0, stderr

    engine = create_engine(fresh_database)
    with engine.connect() as connection:
        versions = connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        table = connection.execute(text("SELECT to_regclass('public.rate_limit_counters')")).scalar()
    engine.dispose()
    assert versions == [_head_revision()]
    assert table is not None


def test_migration_waits_for_the_lock_and_times_out_with_exit_code_2(fresh_database: str) -> None:
    holder = migrate_module.acquire_migration_lock(fresh_database, timeout_seconds=5)
    try:
        started = time.monotonic()
        process = _run_migrate(fresh_database, MIGRATE_LOCK_TIMEOUT_SECONDS="1")
        _, stderr = process.communicate(timeout=60)
        elapsed = time.monotonic() - started
    finally:
        holder.close()

    assert process.returncode == 2, stderr
    assert "Blokada migracji" in stderr
    assert elapsed >= 1.0
    engine = create_engine(fresh_database)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT to_regclass('public.alembic_version')")).scalar() is None
    engine.dispose()


def test_lock_is_released_after_a_failed_migration_process(fresh_database: str) -> None:
    holder = migrate_module.acquire_migration_lock(fresh_database, timeout_seconds=5)
    process = _run_migrate(fresh_database, MIGRATE_LOCK_TIMEOUT_SECONDS="120")
    time.sleep(1.5)
    assert process.poll() is None  # czeka na blokadę
    holder.close()  # zwolnienie (jak po śmierci procesu): czekający przejmuje blokadę i migruje

    _, stderr = process.communicate(timeout=300)

    assert process.returncode == 0, stderr
    engine = create_engine(fresh_database)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == _head_revision()
    engine.dispose()
