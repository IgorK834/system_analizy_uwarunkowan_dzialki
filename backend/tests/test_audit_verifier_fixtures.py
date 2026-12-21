"""Paczki wzorcowe przeglądarkowego weryfikatora (#349): zapisane wyniki CLI muszą być zgodne z żywym skryptem.

``frontend/test/fixtures/audit-packages/`` powstaje w ``tests/generate_audit_verifier_fixtures.py``; test Vitest porównuje z
``expected.json`` logikę przeglądarkową, a ten test pilnuje, by ``expected.json`` nadal był prawdziwym wynikiem
``scripts/verify_audit_package.py`` (np. po zmianie komunikatów CLI).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.repo_structure import find_repo_root

FIXTURES = find_repo_root() / "frontend" / "test" / "fixtures" / "audit-packages"
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_audit_package.py"

pytestmark = pytest.mark.skipif(not (FIXTURES / "expected.json").exists(), reason="brak katalogu frontendu w obrazie")


def _cases() -> list[dict]:
    return json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))


def test_there_are_ten_packages_with_both_verdicts() -> None:
    cases = _cases()
    assert len(cases) == 10
    assert {case["cli"]["exit_code"] for case in cases} == {0, 1}


@pytest.mark.parametrize("case", _cases(), ids=lambda case: case["id"])
def test_recorded_cli_verdict_matches_the_live_script(case: dict) -> None:
    path = FIXTURES / case["file"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == case["archive_sha256"]
    command = [sys.executable, str(SCRIPT), str(path)]
    if case["package_sha256"]:
        command += ["--package-sha256", case["package_sha256"]]
    done = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    problems = [line[4:] for line in done.stdout.splitlines() if line.startswith("  - ")]
    assert done.returncode == case["cli"]["exit_code"]
    assert problems == case["cli"]["problems"]
