"""Wyniki badania użyteczności (#355): walidacja anonimowych CSV i odtwarzalne agregaty.

Użycie: ``python3 backend/scripts/usability_results.py <katalog z participants.csv i tasks.csv>``. Zapisuje w tym katalogu
``summary.json`` i ``summary.md``. Pusty lub niekompletny arkusz kończy się kodem 1 i listą braków — skrypt niczego nie
uzupełnia. Definicje: ``docs/evaluation/usability/protocol.md`` i ``tasks.md``. Tylko biblioteka standardowa.
"""

from __future__ import annotations

import csv
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

APP_TASKS = tuple(f"T{n}" for n in range(1, 9))
COMPARISON_TASKS = ("K1", "K2", "K3")
MATERIALS = ("app", "ongeo")
OUTCOMES = ("success", "success_with_help", "fail", "abandoned", "not_run")
ERROR_CODES = ("NO_DATA_AS_NO_RISK", "PROJECT_AS_BINDING", "WRONG_ACT", "WRONG_VALUE", "NOT_FOUND", "OTHER")
EXPERIENCE = ("none", "private", "professional")
PREFERENCES = ("app", "ongeo", "none", "")
SUS_FIELDS = tuple(f"sus_{n}" for n in range(1, 11))
PARTICIPANT_FIELDS = (
    "participant_id", "session_date", "experience", "order", "app_commit", *SUS_FIELDS, "preferred_report", "note",
)
TASK_FIELDS = (
    "participant_id", "task_id", "material", "outcome", "time_s", "errors", "error_codes", "screen", "difficulty", "note",
)
MIN_PARTICIPANTS = 5
# Kryterium Task 24.1 (#327): T2 i T4 w <= 10 s bez pomocy u co najmniej 4 z 5 osób.
FAST_TASKS = ("T2", "T4")
FAST_SECONDS = 10.0
FAST_SHARE = 0.8

Row = dict[str, str]


class InvalidData(ValueError):
    """Arkusze są puste, niekompletne albo niezgodne z protokołem."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def read_sheet(path: Path, fields: tuple[str, ...]) -> list[Row]:
    if not path.is_file():
        raise InvalidData([f"brak pliku {path.name}"])
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != fields:
            raise InvalidData([f"{path.name}: nagłówek musi mieć kolumny {','.join(fields)}"])
        rows = []
        for number, raw in enumerate(reader, start=2):
            if None in raw or None in raw.values():
                raise InvalidData([f"{path.name}, wiersz {number}: zła liczba kolumn (przecinek w notatce wymaga cudzysłowu)"])
            rows.append({key: value.strip() for key, value in raw.items()})
    if not rows:
        raise InvalidData([f"{path.name}: arkusz jest pusty — nie ma czego liczyć"])
    return rows


def sus_score(answers: list[int]) -> float:
    """SUS (Brooke 1996): nieparzyste ``x - 1``, parzyste ``5 - x``, suma razy 2,5."""
    if len(answers) != 10 or any(not 1 <= value <= 5 for value in answers):
        raise ValueError("SUS wymaga dziesięciu odpowiedzi 1–5")
    return 2.5 * sum(value - 1 if index % 2 == 0 else 5 - value for index, value in enumerate(answers))


def _number(text: str) -> float | None:
    return float(text) if re.fullmatch(r"\d+(\.\d+)?", text) else None


def _codes(row: Row) -> list[str]:
    return [code for code in (part.strip() for part in row["error_codes"].split(";")) if code]


def validate(participants: list[Row], tasks: list[Row]) -> list[str]:
    problems: list[str] = []
    ids = [row["participant_id"] for row in participants]
    problems += [f"powtórzony uczestnik {pid}" for pid, count in Counter(ids).items() if count > 1]
    for row in participants:
        pid = row["participant_id"]
        if not re.fullmatch(r"P\d{2}", pid):
            problems.append(f"identyfikator {pid!r} musi mieć postać P01 (bez danych osobowych)")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["session_date"]):
            problems.append(f"{pid}: data sesji musi mieć postać RRRR-MM-DD")
        if row["experience"] not in EXPERIENCE:
            problems.append(f"{pid}: experience musi być jednym z {', '.join(EXPERIENCE)}")
        if row["order"] not in ("AB", "BA"):
            problems.append(f"{pid}: order musi być AB albo BA")
        if not row["app_commit"]:
            problems.append(f"{pid}: brak wersji aplikacji (app_commit)")
        if row["preferred_report"] not in PREFERENCES:
            problems.append(f"{pid}: preferred_report musi być app, ongeo, none albo puste")
        if any(row[field] not in ("1", "2", "3", "4", "5") for field in SUS_FIELDS):
            problems.append(f"{pid}: SUS wymaga dziesięciu odpowiedzi 1–5")
    if len({row["app_commit"] for row in participants}) > 1:
        problems.append("sesje przeprowadzono na różnych wersjach aplikacji (app_commit)")

    keys = Counter((row["participant_id"], row["task_id"], row["material"]) for row in tasks)
    problems += [f"powtórzony wpis {'/'.join(key)}" for key, count in keys.items() if count > 1]
    for row in tasks:
        name = f"{row['participant_id']}/{row['task_id']}/{row['material']}"
        known = (row["task_id"] in APP_TASKS and row["material"] == "app") or (
            row["task_id"] in COMPARISON_TASKS and row["material"] in MATERIALS
        )
        if not known:
            problems.append(f"{name}: nieznane zadanie lub materiał")
        if row["participant_id"] not in ids:
            problems.append(f"{name}: uczestnika nie ma w participants.csv")
        if row["outcome"] not in OUTCOMES:
            problems.append(f"{name}: outcome musi być jednym z {', '.join(OUTCOMES)}")
        problems += [f"{name}: nieznany kod błędu {code}" for code in _codes(row) if code not in ERROR_CODES]
        if row["outcome"] == "not_run":
            if not row["note"]:
                problems.append(f"{name}: not_run wymaga powodu w note")
            continue
        if _number(row["time_s"]) is None:
            problems.append(f"{name}: time_s musi być liczbą sekund (kropka dziesiętna)")
        if not row["errors"].isdigit():
            problems.append(f"{name}: errors musi być liczbą całkowitą (0, gdy bez błędów)")
        elif (int(row["errors"]) > 0) != bool(_codes(row)):
            problems.append(f"{name}: liczba błędów i kody błędów muszą występować razem")
        if _codes(row) and not row["screen"]:
            problems.append(f"{name}: błąd wymaga wskazania ekranu (screen)")
        if row["difficulty"] not in ("1", "2", "3", "4", "5"):
            problems.append(f"{name}: difficulty musi być 1–5")

    compared = any(row["task_id"] in COMPARISON_TASKS for row in tasks)
    expected = [(task, "app") for task in APP_TASKS]
    if compared:
        expected += [(task, material) for task in COMPARISON_TASKS for material in MATERIALS]
    for pid in ids:
        problems += [f"{pid}: brak wpisu {task}/{material}" for task, material in expected if (pid, task, material) not in keys]
    return problems


def _task_summary(rows: list[Row]) -> dict[str, object]:
    run = [row for row in rows if row["outcome"] != "not_run"]
    times = [float(row["time_s"]) for row in run if row["outcome"] == "success"]
    return {
        "run": len(run),
        "outcomes": {outcome: sum(row["outcome"] == outcome for row in rows) for outcome in OUTCOMES},
        "success_time_s": (
            {"median": statistics.median(times), "min": min(times), "max": max(times)} if times else None
        ),
        "errors": sum(int(row["errors"]) for row in run),
        "difficulty_median": statistics.median(int(row["difficulty"]) for row in run) if run else None,
    }


def summarize(participants: list[Row], tasks: list[Row]) -> dict[str, object]:
    problems = validate(participants, tasks)
    if problems:
        raise InvalidData(problems)
    scores = {row["participant_id"]: sus_score([int(row[field]) for field in SUS_FIELDS]) for row in participants}
    groups = sorted({(row["task_id"], row["material"]) for row in tasks}, key=lambda key: (key[0][0] != "T", key))
    fast: dict[str, object] = {}
    for task in FAST_TASKS:
        run = [row for row in tasks if row["task_id"] == task and row["outcome"] != "not_run"]
        hits = sum(row["outcome"] == "success" and float(row["time_s"]) <= FAST_SECONDS for row in run)
        enough = len(run) >= MIN_PARTICIPANTS
        fast[task] = {"within_limit": hits, "run": len(run), "met": hits / len(run) >= FAST_SHARE if enough else None}
    misreadings = Counter(
        (code, row["task_id"], row["material"], row["screen"])
        for row in tasks if row["outcome"] != "not_run" for code in set(_codes(row))
    )
    return {
        "participants": len(participants),
        "sample_sufficient": len(participants) >= MIN_PARTICIPANTS,
        "app_commit": participants[0]["app_commit"],
        "experience": {key: sum(row["experience"] == key for row in participants) for key in EXPERIENCE},
        "sus": {
            "scores": scores, "mean": round(statistics.mean(scores.values()), 1),
            "median": statistics.median(scores.values()), "min": min(scores.values()), "max": max(scores.values()),
        },
        "tasks": {
            f"{task}/{material}": _task_summary([r for r in tasks if (r["task_id"], r["material"]) == (task, material)])
            for task, material in groups
        },
        "criterion_24_1": {"limit_s": FAST_SECONDS, "share": FAST_SHARE, "tasks": fast},
        "misreadings": [
            {"code": code, "task": task, "material": material, "screen": screen, "participants": count}
            for (code, task, material, screen), count in sorted(misreadings.items(), key=lambda item: (-item[1], item[0]))
        ],
        "preferred_report": {
            key or "no_answer": sum(row["preferred_report"] == key for row in participants) for key in PREFERENCES
        },
    }


def render_markdown(summary: dict[str, object]) -> str:
    data: dict = summary
    lines = ["# Badanie użyteczności — wyniki", "", "Plik generowany: `python3 backend/scripts/usability_results.py`.", ""]
    lines.append(f"Uczestnicy: **{data['participants']}**, wersja aplikacji `{data['app_commit']}`.")
    if not data["sample_sufficient"]:
        lines.append(f"\n**Badanie niezrealizowane w zakładanej próbie** (minimum {MIN_PARTICIPANTS} osób).")
    sus = data["sus"]
    lines += [
        "", f"SUS: średnia **{sus['mean']}**, mediana {sus['median']}, zakres {sus['min']}–{sus['max']} (skala 0–100, to nie procent).",
        "", "| Zadanie | Materiał | Bez pomocy | Z pomocą | Nieudane / rezygnacja | Nie wykonano | Mediana czasu udanych [s] | Błędy | Trudność (mediana) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, item in data["tasks"].items():
        task, material = key.split("/")
        out, time = item["outcomes"], item["success_time_s"]
        spread = f"{time['median']:g} ({time['min']:g}–{time['max']:g})" if time else "—"
        difficulty = "—" if item["difficulty_median"] is None else f"{item['difficulty_median']:g}"
        lines.append(
            f"| {task} | {material} | {out['success']} z {item['run']} | {out['success_with_help']} | "
            f"{out['fail'] + out['abandoned']} | {out['not_run']} | {spread} | {item['errors']} | {difficulty} |"
        )
    lines += ["", "## Kryterium Task 24.1 (≤ 10 s bez pomocy u ≥ 4 z 5 osób)", ""]
    verdict = {True: "spełnione", False: "niespełnione", None: "nierozstrzygnięte (za mało prób)"}
    for task, item in data["criterion_24_1"]["tasks"].items():
        lines.append(f"- {task}: {item['within_limit']} z {item['run']} — {verdict[item['met']]}")
    lines += ["", "## Błędy interpretacji", ""]
    if data["misreadings"]:
        lines += ["| Kod | Zadanie | Materiał | Ekran | Osoby |", "|---|---|---|---|---:|"]
        lines += [
            f"| `{m['code']}` | {m['task']} | {m['material']} | {m['screen'].replace('|', '/')} | {m['participants']} |"
            for m in data["misreadings"]
        ]
    else:
        lines.append("Nie zapisano błędów.")
    lines += ["", "Mała próba dobrana celowo: wyniki wskazują problemy interfejsu, nie opisują populacji użytkowników.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        sys.stderr.write("Użycie: usability_results.py <katalog z participants.csv i tasks.csv>\n")
        return 2
    folder = Path(args[0])
    try:
        summary = summarize(
            read_sheet(folder / "participants.csv", PARTICIPANT_FIELDS), read_sheet(folder / "tasks.csv", TASK_FIELDS)
        )
    except InvalidData as error:
        for problem in error.problems:
            sys.stderr.write(f"BŁĄD: {problem}\n")
        return 1
    (folder / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (folder / "summary.md").write_text(render_markdown(summary), encoding="utf-8")
    print(f"Zapisano summary.json i summary.md ({summary['participants']} uczestników)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
