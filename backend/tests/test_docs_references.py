"""Odniesienia w dokumentacji architektury wskazują istniejące ADR, dokumenty i pliki (Task 8.4, #250).

Test nie sprawdza treści dokumentów, tylko ich spójność z repozytorium:

* każdy numer ``ADR-NNN`` cytowany w kodzie, testach i dokumentacji ma plik w ``docs/adr/``;
* lokalne linki Markdown w ``docs/adr`` i ``docs/architecture`` prowadzą do istniejących plików;
* ścieżki w odwrotnych apostrofach w ``docs/architecture`` oraz w ADR-048…056 istnieją, a odwołanie
  ``plik.py::test_nazwa`` wskazuje funkcję, która faktycznie jest w pliku;
* każdy diagram Mermaid w ``docs/architecture`` jest zamknięty i ma znany typ.

Nie wymaga gita ani sieci: używa wyłącznie systemu plików (``REPO_ROOT`` albo szukanie katalogu nadrzędnego).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.docker_compose_config import find_repo_root

_ADR_FILE = re.compile(r"^ADR-(\d{3})-.+\.md$")
_ADR_REF = re.compile(r"\bADR-(\d{3})\b")
_LINK = re.compile(r"(?<!\!)\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", re.I)
_PATH_ROOTS = ("backend/", "docs/", "frontend/", "shared/", "scripts/", "deploy/", ".github/")
_FIRST_DOCUMENTED_ADR = 48
_LAST_DOCUMENTED_ADR = 56  # ADR-048…056 powstały w Task 8.4; kolejne numery mają własne zadania i układ
_MERMAID_TYPES = ("flowchart", "sequenceDiagram", "classDiagram", "stateDiagram", "erDiagram")
# Katalogi, których treść jest dziennikiem lub wynikiem przebiegu, a nie dokumentacją utrzymywaną.
_SKIP_ADR_SCAN_DIRS = ("docs/progress",)
_SCANNED_SUFFIXES = {".py", ".md", ".yml", ".yaml", ".ts", ".tsx"}
_SCANNED_ROOTS = ("backend/app", "backend/tests", "backend/scripts", "docs", "README.md", "frontend/lib", "frontend/components")


@pytest.fixture(scope="module")
def repo() -> Path:
    return find_repo_root()


@pytest.fixture(scope="module")
def adr_numbers(repo: Path) -> set[int]:
    numbers = {int(m.group(1)) for p in (repo / "docs" / "adr").iterdir() if (m := _ADR_FILE.match(p.name))}
    assert numbers, "docs/adr/ nie zawiera żadnego ADR"
    return numbers


def _architecture_docs(repo: Path) -> list[Path]:
    return sorted((repo / "docs" / "architecture").glob("*.md"))


def _documented_adrs(repo: Path) -> list[Path]:
    return sorted(
        p
        for p in (repo / "docs" / "adr").glob("ADR-*.md")
        if (m := _ADR_FILE.match(p.name)) and _FIRST_DOCUMENTED_ADR <= int(m.group(1)) <= _LAST_DOCUMENTED_ADR
    )


def _scanned_files(repo: Path) -> list[Path]:
    files: list[Path] = []
    for root in _SCANNED_ROOTS:
        base = repo / root
        if base.is_file():
            files.append(base)
        elif base.is_dir():
            files.extend(p for p in base.rglob("*") if p.is_file() and p.suffix in _SCANNED_SUFFIXES)
    skipped = tuple(repo / d for d in _SKIP_ADR_SCAN_DIRS)
    return sorted(p for p in files if not any(p.is_relative_to(s) for s in skipped) and "node_modules" not in p.parts and p != Path(__file__).resolve())


def test_adr_numbering_has_no_gaps_up_to_the_last_documented_adr(adr_numbers: set[int]) -> None:
    missing = sorted(set(range(1, _LAST_DOCUMENTED_ADR + 1)) - adr_numbers)
    assert missing == [], f"luki w numeracji ADR: {missing}"


def test_every_cited_adr_number_has_a_file(repo: Path, adr_numbers: set[int]) -> None:
    dead: list[str] = []
    for path in _scanned_files(repo):
        for number in {int(n) for n in _ADR_REF.findall(path.read_text("utf-8", errors="ignore"))}:
            if number not in adr_numbers:
                dead.append(f"{path.relative_to(repo)}: ADR-{number:03d}")
    assert dead == [], "\n".join(dead)


def test_local_markdown_links_in_adr_and_architecture_docs_resolve(repo: Path) -> None:
    dead: list[str] = []
    documents = sorted((repo / "docs" / "adr").glob("*.md")) + _architecture_docs(repo)
    for path in documents:
        for target in _LINK.findall(path.read_text("utf-8")):
            if _EXTERNAL.match(target):
                continue
            relative = target.split("#", 1)[0]
            if relative and not (path.parent / relative).resolve().exists():
                dead.append(f"{path.relative_to(repo)} -> {target}")
    assert dead == [], "\n".join(dead)


def _repo_paths(text: str) -> list[str]:
    paths: list[str] = []
    for span in _CODE_SPAN.findall(text):
        candidate = span.strip().rstrip(".,;:)")
        if not candidate.startswith(_PATH_ROOTS) or any(ch in candidate for ch in "*{}<> |=$"):
            continue
        paths.append(candidate)
    return paths


def test_code_paths_in_architecture_docs_and_new_adrs_exist(repo: Path) -> None:
    dead: list[str] = []
    for path in [*_architecture_docs(repo), *_documented_adrs(repo)]:
        for reference in _repo_paths(path.read_text("utf-8")):
            file_part, _, symbol = reference.partition("::")
            target = repo / file_part
            if not target.exists():
                dead.append(f"{path.relative_to(repo)}: {reference}")
            elif symbol and target.is_file() and f"def {symbol}" not in target.read_text("utf-8"):
                dead.append(f"{path.relative_to(repo)}: {reference} (brak funkcji)")
    assert dead == [], "\n".join(dead)


def test_architecture_docs_exist_and_diagrams_are_well_formed(repo: Path) -> None:
    documents = {p.name: p for p in _architecture_docs(repo)}
    assert {"README.md", "c4.md", "sequences.md"} <= set(documents)
    kinds: set[str] = set()
    for path in documents.values():
        text = path.read_text("utf-8")
        assert text.count("```") % 2 == 0, f"{path.name}: niezamknięty blok kodu"
        for block in re.findall(r"```mermaid\n(.*?)```", text, flags=re.S):
            first = block.strip().splitlines()[0].strip()
            assert first.startswith(_MERMAID_TYPES), f"{path.name}: nieznany typ diagramu {first!r}"
            kinds.add(first.split()[0])
    # C4 (kontekst, kontenery, komponenty) to diagramy przepływu, a sekwencje — osobny typ.
    assert {"flowchart", "sequenceDiagram"} <= kinds


def test_new_adrs_follow_the_decision_record_structure(repo: Path) -> None:
    required = ("## Kontekst", "## Decyzje", "## Alternatywy", "## Konsekwencje", "## Dowody")
    for path in _documented_adrs(repo):
        text = path.read_text("utf-8")
        for heading in required:
            assert heading in text, f"{path.name}: brak sekcji {heading!r}"
