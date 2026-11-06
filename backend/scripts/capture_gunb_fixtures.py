"""Zamraża małe próbki plików GUNB RWDZ (BK-804) do ``tests/fixtures/source_contracts/gunb`` — BEZ danych osobowych.

Uruchomienie (po ręcznym pobraniu i rozpakowaniu plików zbiorczych, za zgodą właściciela produktu)::

    python backend/scripts/capture_gunb_fixtures.py --decisions wynik_malopolskie.csv --notifications wynik_zgloszenia_2022_up.csv

Zachowuje nagłówek i kolejność kolumn (w tym powtórzoną kolumnę ``cecha``), a **opróżnia każdą kolumnę spoza listy dozwolonej
parsera** (inwestor, projektant, tekst wolny, adresy) — fixture nie niesie ani jednej wartości osobowej. Wybór wierszy jest
deterministyczny: pierwsze ``--sample`` wierszy oraz wszystkie wiersze wskazanej jednostki ewidencyjnej (domyślnie Kraków).
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.modules.imports.domain.gunb_permits import (  # noqa: E402
    CSV_DELIMITER,
    DECISION_OPTIONAL,
    DECISION_REQUIRED,
    NOTIFICATION_OPTIONAL,
    NOTIFICATION_REQUIRED,
)

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "source_contracts" / "gunb"


def sample(source: Path, target: Path, keep: set[str], unit_column: str, unit: str, head: int, per_unit: int) -> int:
    csv.field_size_limit(10**9)
    written = unit_rows = 0
    with open(source, encoding="utf-8-sig", newline="") as src, open(target, "w", encoding="utf-8-sig", newline="") as dst:
        reader = csv.reader(src, delimiter=CSV_DELIMITER)
        writer = csv.writer(dst, delimiter=CSV_DELIMITER, lineterminator="\n", quoting=csv.QUOTE_ALL)
        header = next(reader)
        writer.writerow(header)
        position = header.index(unit_column)
        seen_first: set[str] = set()
        for row_number, row in enumerate(reader):
            matches_unit = row[position] == unit and unit_rows < per_unit
            if row_number >= head and not matches_unit:
                if unit_rows >= per_unit:
                    break
                continue
            unit_rows += 1 if matches_unit else 0
            cleaned = []
            seen_first.clear()
            for name, value in zip(header, row):
                cleaned.append(value if name in keep and name not in seen_first else "")
                seen_first.add(name)
            writer.writerow(cleaned)
            written += 1
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--notifications", type=Path, required=True)
    parser.add_argument("--unit", default="126101_1", help="jednostka ewidencyjna, której wiersze mają trafić do próbki")
    parser.add_argument("--sample", type=int, default=150)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    decisions = sample(args.decisions, OUT / "decisions_sample.csv", {*DECISION_REQUIRED, *DECISION_OPTIONAL}, "jednosta_numer_ew", args.unit, args.sample, 40)
    notifications = sample(args.notifications, OUT / "notifications_sample.csv", {*NOTIFICATION_REQUIRED, *NOTIFICATION_OPTIONAL}, "jednostki_numer", args.unit, args.sample, 40)
    print(f"decisions_sample.csv: {decisions} wierszy; notifications_sample.csv: {notifications} wierszy")


if __name__ == "__main__":
    main()
