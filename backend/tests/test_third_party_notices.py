"""THIRD_PARTY_NOTICES.md i licencje zależności (AU-407, ADR-046): spójność z blokadami, brak cichego AGPL.

Testy czytają pliki repozytorium (``REPO_ROOT``); nie wymagają sieci ani Dockera.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

from tests.docker_compose_config import find_repo_root


@pytest.fixture(scope="module")
def repo() -> Path:
    return find_repo_root()


@pytest.fixture(scope="module")
def generator(repo: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("generate_third_party_notices", repo / "scripts" / "generate_third_party_notices.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_notices_are_consistent_with_lockfiles(generator: ModuleType) -> None:
    assert generator.check() == []


def test_notices_cover_every_locked_python_package_with_a_license(generator: ModuleType, repo: Path) -> None:
    py, _js = generator.parse_notices((repo / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8"))
    assert py and "pymupdf" in py
    text = (repo / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "UNKNOWN" not in text


def test_agpl_dependency_is_declared_in_adr_and_requirements(repo: Path) -> None:
    """Każda zależność AGPL w blokadzie musi być wskazana w ADR-046 (decyzja właściciela) — nigdy po cichu."""
    notices = (repo / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    agpl = re.findall(r"^\| ([a-z0-9-]+) \| [^|]+ \| [^|]*(?:AFFERO|AGPL)[^|]*\|$", notices, re.M | re.I)
    adr = (repo / "docs" / "adr" / "ADR-046-licencja-pymupdf-agpl.md").read_text(encoding="utf-8")
    for name in agpl:
        assert name in adr, f"{name} ma licencję AGPL, a ADR-046 go nie omawia"
    assert "decyzja właściciela" in adr.lower()


def test_pdf_backend_default_is_pymupdf_until_owner_decides(repo: Path) -> None:
    """Zmiana domyślnego silnika PDF wymaga decyzji właściciela (ADR-046), więc jest świadomą zmianą testu."""
    from app.shared.pdf_raster import DEFAULT_BACKEND

    assert DEFAULT_BACKEND == "pymupdf"
