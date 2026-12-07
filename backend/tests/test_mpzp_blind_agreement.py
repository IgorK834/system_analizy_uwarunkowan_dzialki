"""Zgodność dwóch anotatorów zbioru ślepego v2 (MP-01) na danych syntetycznych.

Wartości kappa i alfa liczone są tu także ręcznie, żeby test nie powtarzał implementacji.
"""

from __future__ import annotations

import csv
import io
from typing import Any

import pytest

from scripts import mpzp_blind_agreement as agr

HEADER = list(agr.SHEET_COLUMNS)


def sheet(annotator: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    base = {c: "" for c in HEADER}
    out = [{**base, "annotator_id": annotator, **row} for row in rows]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=HEADER, lineterminator="\n")
    writer.writeheader()
    writer.writerows(out)
    return agr.read_sheet(buffer.getvalue(), annotator)


def stated(zone: str, parameter: str, value: str, **extra: str) -> dict[str, str]:
    return {"document_id": "d1", "zone_symbol": zone, "parameter": parameter, "value_status": "stated",
            "operator": "max", "normalized_value": value, "status": "required", "applicability": "zone_section", **extra}


def absent(zone: str, parameter: str, status: str, document: str = "d1") -> dict[str, str]:
    return {"document_id": document, "zone_symbol": zone, "parameter": parameter, "value_status": status}


def test_cohen_kappa_hand_computed() -> None:
    # tabela 2x2: oba tak 40, A tak/B nie 10, A nie/B tak 10, oba nie 40 -> p_o = 0,8, p_e = 0,5, kappa = 0,6
    pairs = [("y", "y")] * 40 + [("y", "n")] * 10 + [("n", "y")] * 10 + [("n", "n")] * 40
    assert agr.cohen_kappa(pairs) == pytest.approx(0.6)
    assert agr.cohen_kappa([("y", "y")] * 5) is None  # zgodność losowa pełna
    assert agr.cohen_kappa([]) is None


def test_krippendorff_alpha_nominal_hand_computed() -> None:
    # 10 jednostek, 2 niezgodne; marginesy: a=8+1... policzone ręcznie:
    pairs = [("a", "a")] * 6 + [("b", "b")] * 2 + [("a", "b"), ("b", "a")]
    # n = 20, n_a = 6*2 + 2 = 14, n_b = 6; D_o = 4/20 = 0,2; D_e = (20*20 - 14^2 - 6^2)/(20*19) = 168/380
    assert agr.krippendorff_alpha_nominal(pairs) == pytest.approx(1 - 0.2 / (168 / 380))
    assert agr.krippendorff_alpha_nominal([("a", "a"), ("a", "a")]) is None  # brak wariancji
    assert agr.krippendorff_alpha_nominal([("a", "a"), ("b", "b")]) == pytest.approx(1.0)


def test_identical_annotations_pass_all_thresholds() -> None:
    rows = [
        stated("MN.1", "max_building_height_m", "9"),
        stated("MN.1", "max_building_coverage_percent", "30"),
        absent("MN.1", "min_intensity", "not_stated_in_text"),
        absent("MN.1", "max_intensity", "on_drawing"),
        stated("U.2", "max_building_height_m", "12", condition_type="roof_type"),
        stated("U.2", "max_building_height_m", "10", condition_type="roof_type", operator="max"),
        absent("U.2", "setback_m", "unresolved"),
    ]
    first, second = sheet("A", rows), sheet("B", rows)
    report = agr.compute_agreement(first, second)
    assert report["disagreements"] == []
    assert report["pairs"] == 2 * 9
    assert report["exact_value"]["numerator"] == report["exact_value"]["denominator"] == 3
    assert report["presence"]["agreement"]["value"] == 1.0
    assert report["verdict"]["all_passed"] is True
    # każda para bez wiersza to not_checked u obu anotatorów
    assert report["pairs_not_checked_by_annotator"] == 2 * (18 - 6)  # 6 par ma wiersze (dwie wartości w jednej parze)


def test_presence_value_status_scope_and_condition_disagreements_are_typed() -> None:
    first = sheet("A", [
        stated("MN.1", "max_building_height_m", "9"),
        stated("MN.1", "max_building_coverage_percent", "30"),
        absent("MN.1", "min_intensity", "not_stated_in_text"),
        stated("MN.1", "setback_m", "4", operator="exact", condition_type="none"),
        stated("MN.1", "max_storeys", "2", condition_type="roof_type"),
    ])
    second = sheet("B", [
        stated("MN.1", "max_building_height_m", "9"),
        stated("MN.1", "max_building_coverage_percent", "35"),  # inna wartość
        absent("MN.1", "min_intensity", "on_drawing"),  # inny powód braku
        stated("MN.1", "setback_m", "4", operator="min"),  # inny operator (zakres)
        absent("MN.1", "max_storeys", "unresolved"),  # obecność
    ])
    report = agr.compute_agreement(first, second)
    kinds = {(d["parameter"], d["type"]) for d in report["disagreements"]}
    assert kinds == {
        ("max_building_coverage_percent", "value"),
        ("min_intensity", "status"),
        ("setback_m", "scope"),
        ("max_storeys", "presence"),
    }
    assert report["exact_value"]["numerator"] == 2 and report["exact_value"]["denominator"] == 3
    assert report["scope"]["units"] == 2  # wysokość i wskaźnik odstępu (wartość 4 zgodna); powierzchnia ma różne wartości
    assert report["verdict"]["all_passed"] is False


def test_condition_type_difference_lowers_condition_alpha() -> None:
    rows_a, rows_b = [], []
    for index in range(10):
        parameter = agr.CATALOG[index % 9]
        zone = f"Z{index}"
        rows_a.append(stated(zone, parameter, "10"))
        rows_b.append(stated(zone, parameter, "10", condition_type="roof_type" if index < 2 else ""))
    report = agr.compute_agreement(sheet("A", rows_a), sheet("B", rows_b))
    assert report["condition"]["units"] == 10
    assert report["condition"]["observed_agreement"]["numerator"] == 8
    # 2 niezgodne z 10: n = 20, n_none = 18 + ... = 10 + 8 = 18, n_roof = 2 -> D_o = 0,2; D_e = (400 - 324 - 4)/380
    assert report["condition"]["krippendorff_alpha"] == pytest.approx(1 - 0.2 / (72 / 380))
    assert report["verdict"]["passed"]["condition_alpha"] is False
    assert {d["type"] for d in report["disagreements"]} == {"condition"}


def test_zone_only_one_and_documents_not_shared() -> None:
    first = sheet("A", [stated("MN.1", "max_building_height_m", "9"), stated("U.1", "max_building_height_m", "12"),
                        stated("MN.1", "max_building_height_m", "9", document_id="d9")])
    second = sheet("B", [stated("MN.1", "max_building_height_m", "9")])
    report = agr.compute_agreement(first, second)
    assert report["documents_compared"] == ["d1"]
    assert report["documents_only_first"] == ["d9"]
    zone_only = [d for d in report["disagreements"] if d["type"] == "zone_only_one"]
    assert [d["zone_symbol"] for d in zone_only] == ["U.1"]
    # strefa U.1 wchodzi do par jako not_checked u drugiego: obecność jest rozbieżna
    assert any(d["type"] == "presence" and d["zone_symbol"] == "U.1" for d in report["disagreements"])


def test_descriptive_presence_has_no_threshold_and_is_reported() -> None:
    descriptive = {"document_id": "d1", "zone_symbol": "MN.1", "value_status": "stated"}
    first = sheet("A", [stated("MN.1", "max_building_height_m", "9"),
                        {**descriptive, "parameter": "descriptive:primary_use"},
                        {**descriptive, "parameter": "descriptive:prohibition"}])
    second = sheet("B", [stated("MN.1", "max_building_height_m", "9"),
                         {**descriptive, "parameter": "descriptive:primary_use"}])
    report = agr.compute_agreement(first, second)
    assert report["descriptive_presence"]["agreement"]["numerator"] == 3
    assert report["descriptive_presence"]["agreement"]["denominator"] == 4
    assert report["descriptive_presence"]["threshold"] is None


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([absent("MN.1", "max_storeys", "nieznany")], "value_status"),
        ([{**absent("MN.1", "max_storeys", "stated"), "operator": "max"}], "normalized_value"),
        ([absent("MN.1", "bogus", "stated")], "nieznany parametr"),
        ([{**absent("MN.1", "max_storeys", "on_drawing"), "normalized_value": "3"}], "wartość przy statusie"),
        ([stated("MN.1", "max_storeys", "3", condition_type="kosmos")], "condition_type"),
        ([stated("MN.1", "max_storeys", "3", operator="")], "operator"),
    ],
)
def test_sheet_validation_rejects_bad_rows(rows: list[dict[str, str]], message: str) -> None:
    with pytest.raises(agr.SheetError, match=message):
        sheet("A", rows)


def test_contradictory_pair_and_duplicate_value_are_errors() -> None:
    mixed = sheet("A", [stated("MN.1", "max_storeys", "3"), absent("MN.1", "max_storeys", "on_drawing")])
    other = sheet("B", [stated("MN.1", "max_storeys", "3")])
    with pytest.raises(agr.SheetError, match="tej samej parze"):
        agr.compute_agreement(mixed, other)
    duplicate = sheet("A", [stated("MN.1", "max_storeys", "3"), stated("MN.1", "max_storeys", "3.0")])
    with pytest.raises(agr.SheetError, match="powtórzona wartość"):
        agr.compute_agreement(duplicate, other)


def test_sheet_with_two_annotators_is_rejected() -> None:
    base = {c: "" for c in HEADER}
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=HEADER, lineterminator="\n")
    writer.writeheader()
    writer.writerow({**base, "annotator_id": "A", **absent("Z", "max_storeys", "unresolved")})
    writer.writerow({**base, "annotator_id": "B", **absent("Z", "setback_m", "unresolved")})
    with pytest.raises(agr.SheetError, match="jednego anotatora"):
        agr.read_sheet(text.getvalue(), "x")


def test_adjudication_skeleton_and_cli_exit_codes(tmp_path: Any) -> None:
    first = [stated("MN.1", "max_building_height_m", "9")]
    second = [stated("MN.1", "max_building_height_m", "10")]
    for name, rows, who in (("a.csv", first, "A"), ("b.csv", second, "B")):
        sheet_rows = [{**{c: "" for c in HEADER}, "annotator_id": who, **row} for row in rows]
        with (tmp_path / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=HEADER, lineterminator="\n")
            writer.writeheader()
            writer.writerows(sheet_rows)
    report_path, log_path = tmp_path / "r.json", tmp_path / "log.csv"
    args = ["--first", str(tmp_path / "a.csv"), "--second", str(tmp_path / "b.csv"),
            "--report", str(report_path), "--adjudication", str(log_path)]
    assert agr.main(args) == 0
    assert agr.main([*args, "--check"]) == 1
    rows = list(csv.DictReader(log_path.open(encoding="utf-8")))
    assert any(row["type"] == "value" and row["parameter"] == "max_building_height_m" and row["resolution"] == "" for row in rows)
    assert report_path.read_text(encoding="utf-8").count('"all_passed": false') == 1
    assert agr.main(["--first", str(tmp_path / "missing.csv"), "--second", str(tmp_path / "b.csv")]) == 2
