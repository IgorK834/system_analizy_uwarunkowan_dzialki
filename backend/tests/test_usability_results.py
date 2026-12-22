"""Agregaty badania użyteczności (#355). Dane są sztuczne, tylko w ``tmp_path`` — nie są wynikami badania."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from scripts import usability_results as ur
from tests.docker_compose_config import find_repo_root


def participant(number: int, **changes: str) -> ur.Row:
    row = {
        "participant_id": f"P{number:02d}", "session_date": "2027-01-10", "experience": "none", "order": "AB",
        "app_commit": "abc1234", **{field: "3" for field in ur.SUS_FIELDS}, "preferred_report": "app", "note": "",
    }
    return {**row, **changes}


def task(number: int, task_id: str, material: str = "app", **changes: str) -> ur.Row:
    row = {
        "participant_id": f"P{number:02d}", "task_id": task_id, "material": material, "outcome": "success",
        "time_s": "8", "errors": "0", "error_codes": "", "screen": "", "difficulty": "2", "note": "",
    }
    return {**row, **changes}


def study(size: int = 5) -> tuple[list[ur.Row], list[ur.Row]]:
    people = range(1, size + 1)
    return [participant(n) for n in people], [task(n, t) for n in people for t in ur.APP_TASKS]


def write(folder: Path, people: list[ur.Row], tasks: list[ur.Row]) -> None:
    for name, fields, rows in (("participants", ur.PARTICIPANT_FIELDS, people), ("tasks", ur.TASK_FIELDS, tasks)):
        with (folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)


@pytest.mark.parametrize(
    ("answers", "score"),
    [([5, 1] * 5, 100.0), ([1, 5] * 5, 0.0), ([3] * 10, 50.0), ([4, 2, 5, 1, 4, 2, 4, 1, 4, 3], 80.0)],
)
def test_sus_score(answers: list[int], score: float) -> None:
    assert ur.sus_score(answers) == score


@pytest.mark.parametrize("answers", [[3] * 9, [3] * 9 + [6], [0] + [3] * 9])
def test_sus_rejects_incomplete_or_out_of_range_answers(answers: list[int]) -> None:
    with pytest.raises(ValueError):
        ur.sus_score(answers)


def test_criterion_counts_only_unaided_answers_within_ten_seconds() -> None:
    people, tasks = study(5)
    by_key = {(r["participant_id"], r["task_id"]): r for r in tasks}
    by_key["P01", "T2"]["time_s"] = "10.0"
    by_key["P02", "T2"]["time_s"] = "10.1"
    by_key["P01", "T4"]["outcome"] = "success_with_help"
    by_key["P02", "T4"]["time_s"] = "30"

    result = ur.summarize(people, tasks)["criterion_24_1"]["tasks"]  # type: ignore[index]

    assert result["T2"] == {"within_limit": 4, "run": 5, "met": True}
    assert result["T4"] == {"within_limit": 3, "run": 5, "met": False}


def test_not_run_is_excluded_and_small_sample_is_never_a_verdict() -> None:
    people, tasks = study(5)
    broken = next(r for r in tasks if (r["participant_id"], r["task_id"]) == ("P01", "T4"))
    broken.update(outcome="not_run", time_s="", errors="", difficulty="", note="ISOK nie odpowiada")

    summary = ur.summarize(people, tasks)

    assert summary["tasks"]["T4/app"]["run"] == 4  # type: ignore[index]
    assert summary["criterion_24_1"]["tasks"]["T4"]["met"] is None  # type: ignore[index]
    small = ur.summarize(*study(3))
    assert small["sample_sufficient"] is False
    assert "niezrealizowane w zakładanej próbie" in ur.render_markdown(small)


def test_misreadings_are_grouped_by_code_and_screen() -> None:
    people, tasks = study(5)
    for row in tasks:
        if row["task_id"] == "T7" and row["participant_id"] in ("P01", "P02"):
            row.update(outcome="fail", errors="1", error_codes="NO_DATA_AS_NO_RISK", screen="POG")

    summary = ur.summarize(people, tasks)

    assert summary["misreadings"] == [
        {"code": "NO_DATA_AS_NO_RISK", "task": "T7", "material": "app", "screen": "POG", "participants": 2}
    ]
    assert "| `NO_DATA_AS_NO_RISK` | T7 | app | POG | 2 |" in ur.render_markdown(summary)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"outcome": "ok"}, "outcome"), ({"time_s": "8,5"}, "time_s"), ({"errors": "1"}, "muszą występować razem"),
        ({"errors": "1", "error_codes": "OTHER"}, "wskazania ekranu"), ({"error_codes": "X", "errors": "1"}, "nieznany kod"),
        ({"difficulty": "6"}, "difficulty"), ({"outcome": "not_run"}, "wymaga powodu"), ({"task_id": "T9"}, "nieznane zadanie"),
        ({"participant_id": "P77"}, "nie ma w participants.csv"),
    ],
)
def test_invalid_task_rows_are_reported(changes: dict[str, str], message: str) -> None:
    people, tasks = study()
    tasks[0].update(changes)

    assert any(message in problem for problem in ur.validate(people, tasks))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"participant_id": "Jan Kowalski"}, "bez danych osobowych"), ({"sus_4": ""}, "SUS"), ({"order": "A"}, "order"),
        ({"experience": "x"}, "experience"), ({"session_date": "dziś"}, "data"), ({"app_commit": "inny"}, "różnych wersjach"),
        ({"app_commit": ""}, "app_commit"), ({"preferred_report": "x"}, "preferred_report"), ({"participant_id": "P02"}, "powtórzony"),
    ],
)
def test_invalid_participants_are_reported(changes: dict[str, str], message: str) -> None:
    people, tasks = study()
    people[0].update(changes)

    assert any(message in problem for problem in ur.validate(people, tasks))


def test_missing_and_duplicate_rows_and_partial_comparison_are_reported() -> None:
    people, tasks = study()
    problems = ur.validate(people, [*tasks[1:], tasks[1], task(1, "K1")])

    assert "P01: brak wpisu T1/app" in problems
    assert "powtórzony wpis P01/T2/app" in problems
    assert "P01: brak wpisu K1/ongeo" in problems


def test_command_writes_reproducible_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    people, tasks = study()
    tasks += [task(n, k, m) for n in range(1, 6) for k in ur.COMPARISON_TASKS for m in ur.MATERIALS]
    write(tmp_path, people, tasks)

    assert ur.main([str(tmp_path)]) == 0
    first = (tmp_path / "summary.md").read_bytes()
    assert ur.main([str(tmp_path)]) == 0
    assert (tmp_path / "summary.md").read_bytes() == first
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["sus"]["mean"] == 50.0 and "K1/ongeo" in summary["tasks"]
    assert "5 uczestników" in capsys.readouterr().out


def test_command_rejects_blank_templates_and_bad_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    templates = find_repo_root() / "docs/evaluation/usability/templates"
    assert ur.main([str(templates)]) == 1  # puste szablony mają właściwe nagłówki, ale żadnych danych
    assert "arkusz jest pusty" in capsys.readouterr().err
    with pytest.raises(ur.InvalidData, match="tasks.csv: arkusz jest pusty"):
        ur.read_sheet(templates / "tasks.csv", ur.TASK_FIELDS)
    assert ur.main([str(tmp_path)]) == 1 and ur.main([]) == 2
    (tmp_path / "participants.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    assert ur.main([str(tmp_path)]) == 1
    (tmp_path / "participants.csv").write_text(",".join(ur.PARTICIPANT_FIELDS) + "\nP01,x\n", encoding="utf-8")
    assert ur.main([str(tmp_path)]) == 1
    assert "zła liczba kolumn" in capsys.readouterr().err
    assert not (tmp_path / "summary.json").exists()
