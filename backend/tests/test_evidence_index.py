"""Indeks dowodów wydania jest spójny z repozytorium (Task 27.6, #357, BK-705/706).

Test sprawdza strukturę i weryfikowalne skróty plików istniejących w repozytorium; nie zawiera wartości zależnych od commita
(SHA, skróty lockfile'i, ID obrazów) — te trafiają do raportu wydania generowanego poza gitem (ADR-061).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from scripts import evidence_pack as ep
from tests.docker_compose_config import find_repo_root


@pytest.fixture(scope="module")
def repo() -> Path:
    return find_repo_root()


def test_repository_evidence_is_consistent(repo: Path) -> None:
    """Skróty manifestu zgodne z plikami, każdy plik wyników objęty wierszem indeksu."""
    assert ep.verify(repo) == []


def test_every_result_file_is_covered_by_index_row(repo: Path) -> None:
    files = ep.result_files(repo)
    assert len(files) > 100
    rows = ep.parse_index_rows((repo / ep.INDEX_REL).read_text(encoding="utf-8"))
    prefixes = [p for r in rows if (p := ep.index_row_prefix(r))]
    uncovered = [f for f in files if not ep._covered(f, prefixes)]
    assert uncovered == []


def test_index_rows_reference_existing_scripts(repo: Path) -> None:
    rows = ep.parse_index_rows((repo / ep.INDEX_REL).read_text(encoding="utf-8"))
    scripts = {s for r in rows for s in ep.referenced_scripts(r)}
    assert "backend/scripts/evaluate_reference_corpus.py" in scripts
    for script in scripts:
        assert (repo / script).is_file() or (repo / "backend" / script).is_file(), script


def test_external_images_are_pinned_by_digest(repo: Path) -> None:
    assert ep.unpinned_external_images(repo) == []


def test_lockfiles_are_summarised(repo: Path) -> None:
    summary = ep.lockfile_summary(repo)
    assert summary["backend_requirements_lock"]["hashed"] is True  # type: ignore[index]
    assert summary["frontend_package_lock"]["packages"] > 0  # type: ignore[index]


def test_release_inputs_resolve_to_files(repo: Path) -> None:
    inputs = ep.expand_release_inputs(repo)
    for required in ("backend/requirements.lock", "frontend/package-lock.json", "backend/Dockerfile", ".github/workflows/ci.yml"):
        assert required in inputs


def test_release_procedure_documents_exist(repo: Path) -> None:
    for name in ("RELEASE_PROCEDURE.md", "RELEASE_NOTES_DRAFT.md"):
        assert (repo / "docs" / "evidence" / name).is_file()
    assert (repo / "scripts" / "release_candidate.sh").is_file()


def test_manifest_has_no_gitignored_logs(repo: Path) -> None:
    """`*.log` nie trafia do gita, więc wpis w manifeście wywracałby weryfikację w czystym checkoucie (CI)."""
    entries, _ = ep.parse_manifest((repo / ep.MANIFEST_REL).read_text(encoding="utf-8"))

    assert "*.log" in (repo / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert [rel for rel in entries if rel.endswith(".log")] == []
    assert [rel for rel in ep.result_files(repo) if rel.endswith(".log")] == []


# --- zachowanie narzędzia na syntetycznym drzewie --------------------------------------------------------------------
@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    (tmp_path / "README.md").write_text("x", encoding="utf-8")
    (tmp_path / "backend/scripts").mkdir(parents=True)
    (tmp_path / "backend/scripts/run.py").write_text("print(1)", encoding="utf-8")
    results = tmp_path / ep.RESULTS_REL
    (results / "grp").mkdir(parents=True)
    (results / "grp/a.json").write_text("{}", encoding="utf-8")
    (results / "b.txt").write_text("b", encoding="utf-8")
    (results / "grp/.DS_Store").write_text("junk", encoding="utf-8")
    (tmp_path / "docs/evidence").mkdir(parents=True)
    index = (
        "## Wykaz wyników\n\n| Grupa | Ścieżka | Co dowodzi | Polecenie | Tryb |\n|---|---|---|---|---|\n"
        f"| g | `{ep.RESULTS_REL}/grp` | x | `python3 backend/scripts/run.py` | offline |\n"
        f"| b | `{ep.RESULTS_REL}/b.txt` | x | opis | ręczny |\n"
    )
    (tmp_path / ep.INDEX_REL).write_text(index, encoding="utf-8")
    (tmp_path / ep.MANIFEST_REL).write_text(ep.render_manifest(ep.compute_manifest(tmp_path)), encoding="utf-8")
    return tmp_path


def test_clean_tree_verifies_and_ignores_junk(tree: Path) -> None:
    assert ep.verify(tree, strict=True) == []
    assert len(ep.result_files(tree)) == 2


def test_modified_file_is_detected(tree: Path) -> None:
    (tree / ep.RESULTS_REL / "b.txt").write_text("changed", encoding="utf-8")
    assert any("zły skrót" in p for p in ep.verify(tree))


def test_missing_file_is_detected(tree: Path) -> None:
    (tree / ep.RESULTS_REL / "grp/a.json").unlink()
    assert any("brak pliku z manifestu" in p for p in ep.verify(tree))


def test_new_file_needs_manifest_only_in_strict_mode(tree: Path) -> None:
    (tree / ep.RESULTS_REL / "grp/new.json").write_text("{}", encoding="utf-8")
    assert ep.verify(tree) == []
    assert any("bez wpisu w manifeście" in p for p in ep.verify(tree, strict=True))


def test_new_group_without_index_row_is_detected(tree: Path) -> None:
    (tree / ep.RESULTS_REL / "other").mkdir()
    (tree / ep.RESULTS_REL / "other/x.csv").write_text("a", encoding="utf-8")
    assert any("bez wiersza w indeksie" in p for p in ep.verify(tree))


def test_index_problems_are_reported(tree: Path) -> None:
    bad = (
        "## Wykaz wyników\n\n| Grupa | Ścieżka | Co dowodzi | Polecenie | Tryb |\n|---|---|---|---|---|\n"
        f"| g | `{ep.RESULTS_REL}/missing` | x | `python3 backend/scripts/nope.py` | zgaduję |\n"
        "| h | brak | x | y | offline |\n"
        "| i | `docs/other` | x | y | offline |\n"
    )
    problems = ep.check_index(tree, bad)
    text = "\n".join(problems)
    assert "nie istnieje" in text and "nope.py" in text and "tryb" in text
    assert "brak ścieżki" in text and "spoza" in text


def test_missing_manifest_and_empty_index(tree: Path) -> None:
    (tree / ep.MANIFEST_REL).unlink()
    assert "brak pliku" in ep.verify(tree)[0]
    assert ep.check_index(tree, "nic") == [f"{ep.INDEX_REL}: brak tabeli „Wykaz wyników”"]


def test_manifest_syntax_and_duplicates() -> None:
    sha = "a" * 64
    entries, problems = ep.parse_manifest(f"{sha}  x\n\nzly wiersz\n{sha}  x\n")
    assert entries == {"x": sha} and len(problems) == 2


def test_manifest_entry_outside_results_is_rejected(tree: Path) -> None:
    (tree / ep.MANIFEST_REL).write_text(f"{'a' * 64}  README.md\n", encoding="utf-8")
    assert any("poza docs/evaluation/results" in p for p in ep.verify(tree))


def test_dockerfile_images_ignore_stage_references() -> None:
    text = "FROM python:3.13@sha256:" + "a" * 64 + " AS deps\nFROM deps AS app\nFROM --platform=linux/amd64 node:22 AS web\n"
    assert ep.dockerfile_base_images(text) == ["python:3.13@sha256:" + "a" * 64, "node:22"]


def test_unpinned_image_is_reported(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend/Dockerfile").write_text("FROM python:3.13 AS deps\n", encoding="utf-8")
    (tmp_path / "docker-compose.yml").write_text(
        "services:\n  a:\n    image: redis:7\n  b:\n    image: dzialki-backend\n  c:\n    image: x@sha256:" + "b" * 64 + "\n",
        encoding="utf-8",
    )
    problems = ep.unpinned_external_images(tmp_path)
    assert problems == ["backend/Dockerfile: python:3.13", "docker-compose.yml: redis:7"]


def test_bundle_report_is_generated_and_serialisable(tree: Path, tmp_path: Path) -> None:
    log = tmp_path / "ci.txt"
    log.write_text("ok", encoding="utf-8")
    report = ep.build_release_report(tree, logs=[log, tmp_path / "missing.txt"], with_images=False)
    json.dumps(report)
    assert report["attached_logs"] == {"ci.txt": ep.sha256_file(log)}
    assert report["missing_logs"]
    assert report["git"] == {"available": False}
    assert report["evidence"]["verify_problems"] == []  # type: ignore[index]
    markdown = ep.render_release_markdown(report)
    assert "Raport wydania" in markdown and "ci.txt" in markdown


def test_cli_generate_verify_bundle(tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("REPO_ROOT", str(tree))
    (tree / "backend").mkdir(exist_ok=True)
    (tree / ep.RESULTS_REL / "b.txt").write_text("v2", encoding="utf-8")
    assert ep.main(["verify"]) == 1
    assert ep.main(["generate"]) == 0
    assert ep.main(["verify", "--strict"]) == 0
    out = tmp_path / "out"
    assert ep.main(["bundle", "--out", str(out)]) == 0
    assert (out / "release-evidence.json").is_file() and (out / "release-evidence.md").is_file()
    assert "OK" in capsys.readouterr().out


def test_csv_metric_comparison_ignores_volatile(tmp_path: Path) -> None:
    head = "commit_sha,metric,value\n"
    old = tmp_path / "old.csv"
    new = tmp_path / "new.csv"
    old.write_text(head + "a,acc,1.0\na,duration_p50,3\n", encoding="utf-8")
    new.write_text(head + "b,acc,1.0\nb,duration_p50,9\nb,extra,5\n", encoding="utf-8")
    same, detail = ep.compare_metrics(old, new)
    assert same and "dodanych później 1" in detail
    new.write_text(head + "b,acc,0.9\n", encoding="utf-8")
    assert not ep.compare_metrics(old, new)[0]
    new.write_text(head + "b,other,1\n", encoding="utf-8")
    assert "brakujących 1" in ep.compare_metrics(old, new)[1]


def test_reproduce_reports_missing_outputs_and_comparisons(tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = {
        "name": "fake",
        "title": "t",
        "committed": f"{ep.RESULTS_REL}/grp",
        "argv": ["backend/scripts/run.py"],
        "compare": ("json", "determinism.json", "result_sha256.0"),
    }
    (tree / ep.RESULTS_REL / "grp/determinism.json").write_text(json.dumps({"result_sha256": ["h1"]}), encoding="utf-8")
    script = tree / "backend/scripts/run.py"
    monkeypatch.setattr(ep, "REPRODUCTIONS", (spec,))
    script.write_text("print('no output')", encoding="utf-8")
    assert ep.reproduce(tree, only=set(), keep=tmp_path / "k1")[0]["outcome"].startswith("BRAK")
    script.write_text(
        "import json,sys\nopen(sys.argv[1], 'w')\n" if False else
        "import json,sys,pathlib\nsys.exit(0)\n",
        encoding="utf-8",
    )
    writer = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)\n"
        "(out / 'determinism.json').write_text(json.dumps({'result_sha256': ['%s']}))\n"
    )
    spec["argv"] = ["backend/scripts/run.py", "{out}"]
    script.write_text(writer % "h1", encoding="utf-8")
    assert ep.reproduce(tree, only=set(), keep=tmp_path / "k2")[0]["outcome"] == "ZGODNE"
    script.write_text(writer % "h2", encoding="utf-8")
    assert ep.reproduce(tree, only={"fake"}, keep=tmp_path / "k3")[0]["outcome"] == "RÓŻNICA"
    assert ep.reproduce(tree, only={"other"}, keep=tmp_path / "k4") == []
    shutil.rmtree(tmp_path / "k3")
