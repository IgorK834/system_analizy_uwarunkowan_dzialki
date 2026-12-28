"""Równoległy przebieg testów (``pytest-xdist``): baza i katalogi na proces roboczy, podział pracy, kontrola liczby testów.

Bez ``-n`` moduł niczego nie zmienia: testy korzystają z bazy z ``DATABASE_URL`` jak dotąd.

Z ``-n``:

* proces sterujący tworzy bazę-szablon ``xdist_<przebieg>_tpl`` (klon ``template_postgis`` + migracje do ``head``),
  a dla każdego procesu roboczego jej klon ``xdist_<przebieg>_<proces>``. Po przebiegu usuwa WYŁĄCZNIE bazy, które
  sam utworzył. Bazy z ``DATABASE_URL`` nie klonuje ani nie modyfikuje;
* proces roboczy przed importem ``app.core.settings`` ustawia ``DATABASE_URL`` na swoją bazę i własne katalogi na
  pliki (kafle, artefakty importu, stan LLM);
* jednostką podziału jest plik; macierz awarii dzieli się po źródle, a testy czasowe (limity czasu, p95, blokady)
  trafiają do jednej grupy, więc nie konkurują między sobą;
* przebieg zawodzi, gdy choć jeden zebrany test nie dostał raportu.

Wywołanie na końcu modułu musi nastąpić przed importem ``app`` — ``tests/conftest.py`` importuje ten moduł pierwszy.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import psycopg2
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent

ENV_RUN = "DZIALKI_XDIST_RUN"
ENV_BASE_URL = "DZIALKI_XDIST_BASE_URL"
ENV_SCRATCH = "DZIALKI_XDIST_SCRATCH"

#: Moduły zależne od czasu (limity, p95, dzierżawy, blokady, pętla zdarzeń): jedna grupa na jednym procesie.
TIMING_MODULES: frozenset[str] = frozenset(
    {
        "test_additional_environment",
        "test_analysis_jobs_api",
        "test_analysis_jobs_worker",
        "test_analysis_singleflight",
        "test_benchmark_analyze",
        "test_context",
        "test_document_concurrency",
        "test_failure_injection_mpzp_llm",
        "test_map_tiles",
        "test_mpzp_index",
        "test_ocr_global_slots",
        "test_ocr_limits",
        "test_pog_import_resume",
        "test_rate_limit_shared",
        "test_singleflight",
        "test_terrain_relief_usecase",
        "test_tile_disconnect_race",
    }
)
TIMING_SCOPE = "timing"
MATRIX_MODULE = "test_failure_injection_analyze"
MATRIX_PREFIX = "matrix:"

#: Długie pliki o małej liczbie testów: scheduler układa resztę według liczby testów, więc bez tego ruszałyby ostatnie.
LONG_MODULES: tuple[str, ...] = (
    "test_reproducibility_experiment",
    "test_report_pdf",
    "test_evaluate_mpzp_parser",
    "test_import_scheduler",
    "test_quality_e2e",
    "test_mpzp_confidence_calibration",
    "test_long_geometry_analysis",
)

_MATRIX_SOURCE = re.compile(r"::test_(?:failure_matrix_cell|control_valid_empty_response)\[([a-z0-9_]+)[-\]]")


def scope_of(nodeid: str) -> str:
    """Jednostka podziału testu: plik, źródło macierzy awarii albo wspólna grupa czasowa."""
    path = nodeid.split("::", 1)[0]
    module = path.rsplit("/", 1)[-1].removesuffix(".py")
    if module in TIMING_MODULES:
        return TIMING_SCOPE
    if module == MATRIX_MODULE:
        source = _MATRIX_SOURCE.search(nodeid)
        if source:
            return MATRIX_PREFIX + source.group(1)
    return path


def priority_order(scopes: Iterable[str]) -> list[str]:
    """Jednostki zlecane w pierwszej kolejności: grupa czasowa, długie pliki, macierz; reszta bez zmian."""

    def rank(scope: str) -> int | None:
        if scope == TIMING_SCOPE:
            return 0
        module = scope.rsplit("/", 1)[-1].removesuffix(".py")
        if module in LONG_MODULES:
            return 1
        return 2 if scope.startswith(MATRIX_PREFIX) else None

    return sorted((scope for scope in scopes if rank(scope) is not None), key=lambda scope: rank(scope) or 0)


def database_name(run: str, worker: str) -> str:
    return f"xdist_{run}_{worker}"


def database_url(base_url: str, name: str, *, driver: bool = True) -> str:
    """URL innej bazy na tym samym serwerze; ``driver=False`` daje DSN dla ``psycopg2``."""
    parts = urlsplit(base_url)
    scheme = parts.scheme if driver else parts.scheme.split("+", 1)[0]
    return urlunsplit((scheme, parts.netloc, f"/{name}", parts.query, ""))


def use_worker_environment() -> None:
    """W procesie roboczym xdist kieruje aplikację na jego bazę i katalogi (przed importem ``app``)."""
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if not worker:
        return
    run = os.environ.get(ENV_RUN)
    base_url = os.environ.get(ENV_BASE_URL)
    scratch = os.environ.get(ENV_SCRATCH)
    if not (run and base_url and scratch):
        # Nigdy nie przechodzimy po cichu na wspólną bazę.
        raise RuntimeError("proces roboczy xdist bez danych procesu sterującego (obsługiwane są tylko lokalne -n)")
    url = database_url(base_url, database_name(run, worker))
    if os.environ.get("DATABASE_URL") == url:
        return
    if "app.core.settings" in sys.modules:
        raise RuntimeError("app.core.settings zaimportowano przed wyborem bazy procesu roboczego xdist")
    os.environ["DATABASE_URL"] = url
    os.environ.pop("ALEMBIC_DATABASE_URL_OVERRIDE", None)
    directory = Path(scratch) / worker
    directory.mkdir(parents=True, exist_ok=True)
    os.environ["MAP_TILE_CACHE_DIR"] = str(directory / "map-tiles")
    os.environ["TERRAIN_TILES_CACHE_DIR"] = str(directory / "map-tiles" / "terrain")
    os.environ["IMPORT_ARTIFACT_STORAGE_DIR"] = str(directory / "import-artifacts")
    os.environ["MPZP_LLM_KILL_SWITCH_FILE"] = str(directory / "llm-disabled")
    os.environ["MPZP_LLM_DRIFT_STATE_FILE"] = str(directory / "llm-drift.json")


class XdistController:
    """Hooki procesu sterującego; rejestrowane w ``conftest.py`` tylko przy ``-n``."""

    def __init__(self) -> None:
        self.run = uuid.uuid4().hex[:12]
        self.base_url = ""
        self.scratch = ""
        self.created: list[str] = []
        self.collected: set[str] = set()
        self.reported: set[str] = set()

    # --- bazy -------------------------------------------------------------------------------------------------

    def _admin(self, statements: Iterable[str]) -> None:
        connection = psycopg2.connect(database_url(self.base_url, "postgres", driver=False))
        connection.autocommit = True
        try:
            with connection.cursor() as cursor:
                for statement in statements:
                    cursor.execute(statement)
        finally:
            connection.close()

    def _search_path(self) -> str | None:
        """``ALTER DATABASE ... SET search_path`` nie przechodzi przez ``CREATE DATABASE ... TEMPLATE``."""
        connection = psycopg2.connect(self.base_url_dsn)
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT unnest(s.setconfig) FROM pg_db_role_setting s JOIN pg_database d ON d.oid = s.setdatabase "
                    "WHERE d.datname = current_database() AND s.setrole = 0"
                )
                for (setting,) in cursor.fetchall():
                    name, _, value = setting.partition("=")
                    if name == "search_path":
                        return value
            return None
        finally:
            connection.close()

    @property
    def base_url_dsn(self) -> str:
        parts = urlsplit(self.base_url)
        return database_url(self.base_url, parts.path.lstrip("/"), driver=False)

    def _create(self, name: str, template: str) -> None:
        self._admin([f'CREATE DATABASE "{name}" TEMPLATE "{template}"'])
        self.created.append(name)
        search_path = self._search_path()
        if search_path:
            self._admin([f'ALTER DATABASE "{name}" SET search_path = {search_path}'])

    @pytest.hookimpl(optionalhook=True)
    def pytest_xdist_setupnodes(self, config: pytest.Config, specs: list[Any]) -> None:
        if self.base_url:
            return
        from app.core.settings import settings

        self.base_url = settings.database_url
        template = database_name(self.run, "tpl")
        self._create(template, "template_postgis")
        url = database_url(self.base_url, template)
        migrated = subprocess.run(
            [sys.executable, "-m", "app.db.migrate"],
            cwd=BACKEND_DIR,
            env={**os.environ, "DATABASE_URL": url, "ALEMBIC_DATABASE_URL_OVERRIDE": url},
            capture_output=True,
            text=True,
        )
        if migrated.returncode != 0:
            raise pytest.UsageError(f"migracja bazy-szablonu xdist nieudana:\n{migrated.stderr[-4000:]}")
        self.scratch = tempfile.mkdtemp(prefix="dzialki-xdist-")
        os.environ[ENV_RUN] = self.run
        os.environ[ENV_BASE_URL] = self.base_url
        os.environ[ENV_SCRATCH] = self.scratch

    @pytest.hookimpl(optionalhook=True)
    def pytest_configure_node(self, node: Any) -> None:
        self._create(database_name(self.run, node.gateway.id), database_name(self.run, "tpl"))

    @pytest.hookimpl(trylast=True)
    def pytest_unconfigure(self, config: pytest.Config) -> None:
        if self.created:
            self._admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)' for name in reversed(self.created))
            self.created.clear()
        if self.scratch:
            shutil.rmtree(self.scratch, ignore_errors=True)
        for name in (ENV_RUN, ENV_BASE_URL, ENV_SCRATCH):
            os.environ.pop(name, None)

    # --- podział pracy ----------------------------------------------------------------------------------------

    @pytest.hookimpl(tryfirst=True, optionalhook=True)
    def pytest_xdist_make_scheduler(self, config: pytest.Config, log: Any) -> Any:
        if config.getoption("dist") not in {"load", "loadfile"}:
            return None
        from xdist.scheduler import LoadScopeScheduling

        class GroupedScheduling(LoadScopeScheduling):
            prioritised = False

            def _split_scope(self, nodeid: str) -> str:
                return scope_of(nodeid)

            def _assign_work_unit(self, node: Any) -> None:
                if not self.prioritised:
                    self.prioritised = True
                    for scope in reversed(priority_order(self.workqueue)):
                        self.workqueue.move_to_end(scope, last=False)
                super()._assign_work_unit(node)

        return GroupedScheduling(config, log)

    # --- każdy zebrany test ma raport -------------------------------------------------------------------------

    @pytest.hookimpl(optionalhook=True)
    def pytest_xdist_node_collection_finished(self, node: Any, ids: list[str]) -> None:
        self.collected.update(ids)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self.reported.add(report.nodeid)

    def missing(self) -> list[str]:
        return sorted(self.collected - self.reported)

    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        if exitstatus == pytest.ExitCode.OK and self.missing():
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter: Any) -> None:
        missing = self.missing()
        terminalreporter.write_line(
            f"xdist: zebrane testy {len(self.collected)}, z raportem {len(self.collected) - len(missing)}"
        )
        for nodeid in missing[:20]:
            terminalreporter.write_line(f"xdist: BRAK RAPORTU {nodeid}", red=True)


def register_controller(config: pytest.Config) -> None:
    """Rejestruje hooki tylko w procesie sterującym przebiegiem rozproszonym."""
    if hasattr(config, "workerinput") or not config.pluginmanager.hasplugin("xdist"):
        return
    if config.getoption("dist", "no") == "no" or config.getoption("collectonly"):
        return
    config.pluginmanager.register(XdistController(), "dzialki-xdist")


use_worker_environment()
