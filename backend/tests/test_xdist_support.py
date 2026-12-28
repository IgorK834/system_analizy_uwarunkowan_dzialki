"""Równoległy przebieg testów (``tests/xdist_support.py``): podział pracy, baza na proces i kontrola liczby testów."""

from __future__ import annotations

import os
import types
from pathlib import Path

import pytest
import yaml
from sqlalchemy import text

from tests import failure_matrix as fm
from tests import xdist_support as xs
from tests.docker_compose_config import find_repo_root

TESTS_DIR = Path(__file__).resolve().parent
MATRIX = "tests/test_failure_injection_analyze.py"


def test_modules_named_in_the_distribution_rules_exist() -> None:
    """Zmiana nazwy pliku nie może po cichu wyjąć go z grupy czasowej ani z listy długich plików."""
    for module in xs.TIMING_MODULES | set(xs.LONG_MODULES) | {xs.MATRIX_MODULE}:
        assert (TESTS_DIR / f"{module}.py").is_file(), module


def test_the_failure_matrix_is_split_by_source() -> None:
    for source in fm.SOURCES:
        for scenario in fm.SCENARIOS:
            assert xs.scope_of(f"{MATRIX}::test_failure_matrix_cell[{source}-{scenario}]") == f"matrix:{source}"
    assert xs.scope_of(f"{MATRIX}::test_control_valid_empty_response[isok]") == "matrix:isok"
    assert xs.scope_of(f"{MATRIX}::test_both_terrain_sources_failing_leaves_terrain_unavailable") == MATRIX


def test_timing_modules_share_one_group_and_other_files_stay_together() -> None:
    assert xs.scope_of("tests/test_singleflight.py::test_a[x::y]") == xs.TIMING_SCOPE
    assert xs.scope_of("tests/test_analysis_jobs_api.py::test_b") == xs.TIMING_SCOPE
    assert xs.scope_of("tests/test_cache.py::TestGroup::test_c") == "tests/test_cache.py"


def test_long_work_is_scheduled_first() -> None:
    scopes = ["tests/test_cache.py", "matrix:isok", "tests/test_report_pdf.py", xs.TIMING_SCOPE, "matrix:gdos"]
    assert xs.priority_order(scopes) == [xs.TIMING_SCOPE, "tests/test_report_pdf.py", "matrix:isok", "matrix:gdos"]


def test_a_collected_test_without_a_report_fails_the_run() -> None:
    controller = xs.XdistController()
    controller.pytest_xdist_node_collection_finished(None, ["a", "b"])
    controller.pytest_runtest_logreport(types.SimpleNamespace(nodeid="a"))
    session = types.SimpleNamespace(exitstatus=pytest.ExitCode.OK)
    controller.pytest_sessionfinish(session, pytest.ExitCode.OK)
    assert controller.missing() == ["b"] and session.exitstatus == pytest.ExitCode.TESTS_FAILED

    controller.pytest_runtest_logreport(types.SimpleNamespace(nodeid="b"))
    session.exitstatus = pytest.ExitCode.OK
    controller.pytest_sessionfinish(session, pytest.ExitCode.OK)
    assert controller.missing() == [] and session.exitstatus == pytest.ExitCode.OK


def test_a_worker_without_controller_data_never_falls_back_to_the_shared_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw9")
    monkeypatch.delenv(xs.ENV_RUN, raising=False)
    with pytest.raises(RuntimeError):
        xs.use_worker_environment()


def test_worker_database_url_keeps_the_server_and_credentials() -> None:
    url = xs.database_url("postgresql+psycopg2://u:p@db:5432/dzialki", xs.database_name("abc", "gw1"))
    assert url == "postgresql+psycopg2://u:p@db:5432/xdist_abc_gw1"
    assert xs.database_url(url, "postgres", driver=False) == "postgresql://u:p@db:5432/postgres"


@pytest.mark.integration
def test_the_application_uses_the_database_of_this_process() -> None:
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        current = db.execute(text("SELECT current_database()")).scalar_one()
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if worker:
        assert current == xs.database_name(os.environ[xs.ENV_RUN], worker)
    else:
        assert not current.startswith("xdist_")


def test_ci_runs_the_tests_in_parallel_with_an_explicit_worker_count() -> None:
    workflow = yaml.safe_load((find_repo_root() / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    steps = [step for step in workflow["jobs"]["backend"]["steps"] if "--cov=app" in step.get("run", "")]
    assert len(steps) == 1
    assert int(steps[0]["env"]["PYTEST_WORKERS"]) >= 2
    assert '-n "$PYTEST_WORKERS" --dist loadfile' in steps[0]["run"]
    assert "-m 'not docker_cli'" in steps[0]["run"] and "--cov-fail-under=80" in steps[0]["run"]
