"""Konwertery arkuszy zbioru ślepego (MP-01), nowe profile walidatora i miara „poprawny powód braku”.

Zestaw kontrolny: ``tests/fixtures/mpzp_blind_control`` — dwa syntetyczne dokumenty (4 strefy), arkusze A i B,
dziennik rozstrzygnięć, arkusz rozstrzygającego, arkusze działek. Oczekiwany manifest (``expected_samples.json``),
prawda lejka (``expected_funnel_truth.json``) i liczby poniżej są policzone ręcznie, nie przez testowany kod:

* 36 par (4 strefy × 9 parametrów); „ma wartość”: oba 8, tylko B 1, żaden 27 => zgodność 35/36, kappa = 12/13;
* wartość dokładna 7/8 (3ZP: 8 m kontra 6 m); jednostek zakresu 8 (wszystkie zgodne); jednostek warunku 8, jedna
  niezgodna (część strefy kontra inne) => alfa = 1 - 0,125 / (154/240);
* ustalenia opisowe: 14/16 par rodzaj × strefa zgodnych;
* 5 rozbieżności, każda z innym rozstrzygnięciem (a, b, other, both_acceptable) albo innym typem.
"""

from __future__ import annotations

import csv
import io
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from scripts import evaluate_mpzp_parser as ev
from scripts import mpzp_blind_agreement as agr
from scripts import mpzp_blind_parcels_to_funnel_truth as parcels_tool
from scripts import mpzp_blind_sheets_to_manifest as sheets_tool
from scripts.mpzp_eval_engines import EngineResult
from tests.parcel_fixtures_config import find_repo_root

FIXTURES_ROOT = find_repo_root() / "backend/tests/fixtures"
CONTROL = FIXTURES_ROOT / "mpzp_blind_control"
CATALOG = list(ev.CATALOG)


def _read(name: str) -> str:
    return (CONTROL / name).read_text(encoding="utf-8")


def _json(name: str) -> Any:
    return json.loads(_read(name))


@pytest.fixture()
def work(tmp_path: Path) -> Path:
    """Kopia zestawu kontrolnego, którą test może zmieniać."""
    target = tmp_path / "corpus"
    shutil.copytree(CONTROL, target)
    return target


def _csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _write_rows(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8")


def _edit(path: Path, change: Any) -> None:
    columns, rows = _csv_rows(path)
    _write_rows(path, columns, change(rows))


def _convert(work: Path, *, meta: bool = True, resolution: bool = True, output: Path | None = None) -> int:
    argv = ["--skeleton", str(work / "skeleton.json"), "--first", str(work / "sheet_a.csv"),
            "--second", str(work / "sheet_b.csv"), "--adjudication", str(work / "adjudication_log.csv"),
            "--output", str(output or work / "manifest.json")]
    if resolution:
        argv += ["--resolution-sheet", str(work / "resolution_sheet.csv")]
    if meta:
        argv += ["--meta", str(work / "meta.json")]
    return sheets_tool.main(argv)


def _manifest(work: Path) -> dict[str, Any]:
    return json.loads((work / "manifest.json").read_text(encoding="utf-8"))


# --- konwerter arkuszy -> manifest -------------------------------------------------------------------


def test_conversion_matches_hand_written_manifest(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _convert(work) == 0
    manifest = _manifest(work)
    assert manifest["samples"] == _json("expected_samples.json")
    assert manifest["schema_version"] == "1.2.0"
    assert "freeze" not in manifest
    out = capsys.readouterr().out
    assert "done 2, pending 0" in out
    block = manifest["second_annotation"]
    assert block["format"] == "blind_sheets/1"
    assert block["sample_ids"] == ["blind-ctl-01", "blind-ctl-02"]
    assert block["annotator"] == {"id": "ann-b", "kind": "human", "annotated_at": "2026-12-03"}
    for key in ("first_sheet", "second_sheet", "adjudication_log", "resolution_sheet", "agreement_report"):
        assert ev.sha256_bytes((work / block[key]).read_bytes()) == block[f"{key}_sha256"]


def test_statuses_conditions_and_descriptive_survive_conversion(work: Path) -> None:
    _convert(work)
    zones = {zone["symbol"]: zone for sample in _manifest(work)["samples"] for zone in sample["zones"]}
    absences = {(s, a["parameter"]): a["status"] for s, zone in zones.items() for a in zone["absences"]}
    assert absences[("1MN", "setback_m")] == "on_drawing"
    assert absences[("2U", "max_building_height_m")] == "unresolved"
    assert absences[("1MN", "min_intensity")] == "not_stated_in_text"  # rozstrzygnięcie a (A), nie on_drawing B
    assert absences[("2U", "roof_angle_min_deg")] == "not_stated_in_text"  # rozstrzygnięcie b (A miał not_checked)
    flat, steep = (
        [a for a in zones["1MN"]["annotations"] if a["parameter"] == "roof_angle_max_deg" and a["normalized_value"] == v][0]
        for v in (5.0, 45.0)
    )
    assert (flat["condition"]["type"], steep["condition"]["type"]) == ("roof_type", "roof_type")
    assert flat["condition"]["text"] == "dla dachu płaskiego" and steep["condition"]["text"] == "dla dachu stromego"
    kinds = {(s, d["kind"]): d["found_by"] for s, zone in zones.items() for d in zone["descriptive"]}
    assert kinds[("1MN", "prohibition")] == ["A"] and kinds[("1MN", "primary_use")] == ["A", "B"]
    both = [a for a in zones["3ZP"]["annotations"] if a["parameter"] == "max_building_height_m"]
    assert [(a["normalized_value"], a["status"]) for a in both] == [(6.0, "acceptable"), (8.0, "required")]
    assert zones["2U"]["annotations"][1]["condition"]["type"] == "part_of_zone"  # rozstrzygnięcie a


def test_agreement_report_matches_hand_computation(work: Path) -> None:
    _convert(work)
    report = json.loads((work / "agreement_report.json").read_text(encoding="utf-8"))
    assert report["pairs"] == 36 and report["pairs_not_checked_by_annotator"] == 1
    assert report["presence"]["agreement"]["numerator"] == 35
    assert report["presence"]["cohen_kappa"] == pytest.approx(12 / 13)
    assert (report["exact_value"]["numerator"], report["exact_value"]["denominator"]) == (7, 8)
    assert report["scope"]["units"] == 8 and report["scope"]["observed_agreement"]["numerator"] == 8
    assert report["condition"]["units"] == 8
    assert report["condition"]["krippendorff_alpha"] == pytest.approx(1 - 0.125 / (154 / 240))
    assert (report["descriptive_presence"]["agreement"]["numerator"], report["descriptive_presence"]["agreement"]["denominator"]) == (14, 16)
    assert [(d["zone_symbol"], d["parameter"], d["type"]) for d in report["disagreements"]] == [
        ("1MN", "min_intensity", "status"), ("2U", "max_building_height_m", "presence"), ("2U", "max_storeys", "condition"),
        ("2U", "roof_angle_min_deg", "status"), ("3ZP", "max_building_height_m", "value"),
    ]
    assert report["verdict"]["all_passed"] is False  # wartość dokładna 0,875 < 0,95


def test_documents_paths_are_rebased_to_the_output_directory(work: Path, tmp_path: Path) -> None:
    output = tmp_path / "elsewhere" / "deep" / "manifest.json"
    assert _convert(work, output=output) == 0
    manifest = json.loads(output.read_text(encoding="utf-8"))
    for document in manifest["documents"].values():
        assert (output.parent / document["path"] / "pages.json").is_file()
    assert (output.parent / "agreement_report.json").is_file()


def test_refuses_disagreement_without_resolution(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _edit(work / "adjudication_log.csv", lambda rows: [r for r in rows if r["parameter"] != "max_storeys"])
    assert _convert(work) == 1
    err = capsys.readouterr().err
    assert "rozbieżność bez rozstrzygnięcia" in err and "max_storeys" in err and "condition" in err
    assert not (work / "manifest.json").exists()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda rows: [{**r, "resolution": ""} if r["parameter"] == "min_intensity" else r for r in rows], "resolution"),
        (lambda rows: [{**r, "rationale": ""} if r["parameter"] == "min_intensity" else r for r in rows], "rationale"),
        (lambda rows: [*rows, {**rows[0], "parameter": "setback_m"}], "obcy wiersz"),
        (lambda rows: [*rows, {**rows[0], "resolution": "b"}], "powtórzone"),
    ],
)
def test_refuses_incomplete_or_foreign_log_rows(work: Path, capsys: pytest.CaptureFixture[str], change: Any, message: str) -> None:
    _edit(work / "adjudication_log.csv", change)
    assert _convert(work) == 1
    assert message in capsys.readouterr().err


def test_refuses_quote_missing_from_source_text(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def tamper(rows: list[dict[str, str]]) -> list[dict[str, str]]:
        for row in rows:
            if row["zone_symbol"] == "1MN" and row["parameter"] == "max_building_coverage_percent":
                row["evidence"] = "Maksymalna powierzchnia zabudowy - 35% powierzchni działki"
                row["raw_value"] = "35%"
                row["normalized_value"] = "35"
        return rows

    _edit(work / "sheet_a.csv", tamper)
    assert _convert(work) == 1
    err = capsys.readouterr().err
    assert "arkusz A" in err and "Evidence not found" in err and not (work / "manifest.json").exists()


def test_refuses_wrong_page_unknown_ambiguity_and_missing_anchor(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def tamper(rows: list[dict[str, str]]) -> list[dict[str, str]]:
        for row in rows:
            if row["zone_symbol"] == "1MN" and row["parameter"] == "max_building_height_m":
                row["page"] = "2"
                row["ambiguity_kind"] = "wymyslony_rodzaj"
            if row["zone_symbol"] == "3ZP" and row["parameter"] == "descriptive:primary_use":
                row["anchor"] = ""
        return rows

    _edit(work / "sheet_a.csv", tamper)
    assert _convert(work) == 1
    err = capsys.readouterr().err
    assert "ambiguity_kind 'wymyslony_rodzaj'" in err and "wymaga pola anchor" in err


def test_refuses_other_resolution_without_resolver_rows(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _convert(work, resolution=False) == 1
    assert "rozstrzygnięcie other" in capsys.readouterr().err


def test_refuses_value_and_absence_in_one_pair(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    columns, rows = _csv_rows(work / "sheet_a.csv")
    clash = next(r for r in rows if r["zone_symbol"] == "1MN" and r["parameter"] == "max_building_height_m")
    rows.append({**clash, "value_status": "not_stated_in_text", "normalized_value": "", "operator": ""})
    _write_rows(work / "sheet_a.csv", columns, rows)
    assert _convert(work) == 1
    assert "wartość i brak wartości w tej samej parze" in capsys.readouterr().err


def test_refuses_sample_missing_in_one_sheet(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _edit(work / "sheet_b.csv", lambda rows: [r for r in rows if r["sample_id"] != "blind-ctl-02"])
    assert _convert(work) == 1
    assert "próbka blind-ctl-02: brak anotacji w arkusz B" in capsys.readouterr().err


def test_incomplete_annotation_is_pending_not_refused(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("sheet_a.csv", "sheet_b.csv"):
        _edit(work / name, lambda rows: [r for r in rows if not (r["zone_symbol"] == "4ZP" and r["parameter"] == "setback_m")])
    assert _convert(work) == 0
    manifest = _manifest(work)
    done, pending = manifest["samples"]
    assert done["annotator"]["independent_human_review"] == "done"
    assert pending["annotator"]["independent_human_review"] == "pending"
    assert any("setback_m" in reason for reason in pending["annotation_meta"]["pending_reasons"])
    absence = next(a for a in pending["zones"][1]["absences"] if a["parameter"] == "setback_m")
    assert absence["status"] == "not_checked" and "brak wiersza" in absence["note"]
    assert "pending blind-ctl-02" in capsys.readouterr().out


def test_review_is_pending_without_annotator_metadata_or_with_same_person(work: Path) -> None:
    assert _convert(work, meta=False) == 0
    for sample in _manifest(work)["samples"]:
        assert sample["annotator"]["independent_human_review"] == "pending"
        assert any("brak metadanych anotatora" in r for r in sample["annotation_meta"]["pending_reasons"])
    meta = json.loads((work / "meta.json").read_text(encoding="utf-8"))
    meta["annotators"]["B"]["id"] = "ann-a"
    (work / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    assert _convert(work) == 0
    assert any("różnymi osobami" in r for r in _manifest(work)["samples"][0]["annotation_meta"]["pending_reasons"])


def _drop_zone_from_b(work: Path) -> None:
    _edit(work / "sheet_b.csv", lambda rows: [r for r in rows if r["zone_symbol"] != "4ZP"])


def _log_row(work: Path, **row: str) -> None:
    columns, rows = _csv_rows(work / "adjudication_log.csv")
    base = {c: "" for c in columns}
    rows.append({**base, "document_id": "blind-ctl-b", "zone_symbol": "4ZP", "resolved_by": "ann-c",
                 "rationale": "uzasadnienie", "resolved_at": "2026-12-12", **row})
    _write_rows(work / "adjudication_log.csv", columns, rows)


def test_zone_annotated_by_one_person_needs_a_zone_resolution(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _drop_zone_from_b(work)
    assert _convert(work) == 1
    err = capsys.readouterr().err
    assert "4ZP / *" in err and "zone_only_one" in err
    _log_row(work, parameter="*", resolution="a")
    assert _convert(work) == 0
    sample = _manifest(work)["samples"][1]
    assert [z["symbol"] for z in sample["zones"]] == ["3ZP", "4ZP"]
    assert sample["annotator"]["independent_human_review"] == "pending"
    assert any("4ZP nie jest anotowana w drugim arkuszu" in r for r in sample["annotation_meta"]["pending_reasons"])


def test_zone_resolution_b_drops_the_zone_and_conflicts_are_refused(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _drop_zone_from_b(work)
    _log_row(work, parameter="*", resolution="b")
    _log_row(work, parameter="setback_m", resolution="a", type="status")
    assert _convert(work) == 1
    assert "sprzeczne z rozstrzygnięciem strefy" in capsys.readouterr().err
    _edit(work / "adjudication_log.csv", lambda rows: [r for r in rows if r["parameter"] != "setback_m"])
    assert _convert(work) == 0
    assert [z["symbol"] for z in _manifest(work)["samples"][1]["zones"]] == ["3ZP"]


def test_both_acceptable_on_absences_keeps_the_alternative_status(work: Path) -> None:
    _edit(work / "adjudication_log.csv",
          lambda rows: [{**r, "resolution": "both_acceptable"} if r["parameter"] == "min_intensity" else r for r in rows])
    assert _convert(work) == 0
    absence = next(a for a in _manifest(work)["samples"][0]["zones"][0]["absences"] if a["parameter"] == "min_intensity")
    assert absence["status"] == "not_stated_in_text" and absence["acceptable_statuses"] == ["on_drawing"]


def test_scope_strategy_disagreement_needs_its_own_log_row(work: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _edit(work / "sheet_b.csv", lambda rows: [{**r, "scope_strategy": "5"} if r["zone_symbol"] == "4ZP" else r for r in rows])
    assert _convert(work) == 1
    assert "scope_strategy strefy 4ZP" in capsys.readouterr().err
    _log_row(work, parameter="scope_strategy", resolution="b")
    assert _convert(work) == 0
    assert _manifest(work)["samples"][1]["zones"][1]["scope_strategy"] == 5


# --- walidator: pola opcjonalne i profile -------------------------------------------------------------


def _frozen(work: Path) -> dict[str, Any]:
    _convert(work)
    manifest = _manifest(work)
    manifest["freeze"] = {"annotations_sha256": ev.annotations_sha256(manifest), "frozen_at": "2026-12-20",
                          "engines_run_before_freeze": []}
    return manifest


@pytest.fixture()
def small_profile(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setitem(ev.PROFILES, "blind-control", {**ev.PROFILES["blind-stage1"], "min_samples": 2, "min_new_gminas": 2})
    return "blind-control"


def test_blind_profile_accepts_the_converted_corpus(work: Path, small_profile: str) -> None:
    manifest = _frozen(work)
    assert ev.validate_corpus(manifest, work, small_profile) == []
    assert ev.validate_corpus_profile(manifest, work, small_profile) == []
    (work / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert ev.validate_only(work / "manifest.json", small_profile) == 0


def test_blind_profiles_have_the_minima_from_the_protocol() -> None:
    stage1, stage2 = ev.PROFILES["blind-stage1"], ev.PROFILES["blind-stage2"]
    assert (stage1["min_samples"], stage1["min_new_gminas"], stage1["second_annotator_share"]) == (20, 10, 1.0)
    assert (stage2["min_samples"], stage2["min_new_gminas"], stage2["min_voivodeships"]) == (60, 40, 10)
    assert (stage2["min_ocr_real"], stage2["min_pdf_table"], stage2["second_annotator_share"]) == (10, 5, 1.0)
    assert "min_samples" in ev.PROFILES["final-v2"] and not ev.PROFILES["final-v2"].get("blind")


def test_real_blind_profiles_report_missing_minima(work: Path) -> None:
    manifest = _frozen(work)
    stage1 = ev.validate_corpus_profile(manifest, work, "blind-stage1")
    assert "2 final samples < 20" in stage1 and "2 final documents < 20" in stage1 and "2 new gminas < 10" in stage1
    stage2 = ev.validate_corpus_profile(manifest, work, "blind-stage2")
    for expected in ("2 final samples < 60", "2 new gminas < 40", "2 voivodeships < 10",
                     "0 final samples of format ocr_real < 10", "0 final samples of format pdf_table < 5"):
        assert expected in stage2


def test_blind_profile_requires_double_annotation_of_every_sample(work: Path, small_profile: str) -> None:
    manifest = _frozen(work)
    manifest["second_annotation"]["sample_ids"] = ["blind-ctl-01"]
    errors = ev.validate_corpus_profile(manifest, work, small_profile)
    assert any("100% of samples" in e and "1 of 2" in e for e in errors)


def test_blind_profile_rejects_a_manifest_that_is_not_the_sheets(work: Path, small_profile: str) -> None:
    manifest = _frozen(work)
    manifest["samples"][0]["zones"][0]["annotations"][0]["normalized_value"] = 11.0
    manifest["samples"][0]["zones"][0]["annotations"][0]["raw_value"] = "11,0 m"
    errors = ev.validate_corpus_profile(manifest, work, small_profile)
    assert any("blind-ctl-01: zones differ from the sheets" in e for e in errors)
    assert any("annotations changed after freeze" in e for e in ev.validate_corpus(manifest, work, small_profile))


def test_blind_profile_rejects_changed_sheet_log_and_report(work: Path, small_profile: str) -> None:
    manifest = _frozen(work)
    _edit(work / "adjudication_log.csv", lambda rows: [{**r, "rationale": r["rationale"] + " (zmiana)"} for r in rows])
    errors = ev.validate_corpus_profile(manifest, work, small_profile)
    assert any("adjudication_log differs from its recorded SHA-256" in e for e in errors)
    (work / "agreement_report.json").write_text("{}", encoding="utf-8")
    assert any("agreement_report differs from its recorded SHA-256" in e for e in ev.validate_corpus_profile(manifest, work, small_profile))


def test_blind_profile_flags_unapplied_resolution_and_pending_review(work: Path, small_profile: str) -> None:
    manifest = _frozen(work)
    # rozstrzygnięcie a (A) zastąpione wartością B: manifest nie odzwierciedla dziennika
    zone = manifest["samples"][0]["zones"][0]
    zone["absences"] = [a for a in zone["absences"] if a["parameter"] != "min_intensity"]
    zone["absences"].append({"parameter": "min_intensity", "status": "on_drawing", "scope_kind": "zone_section",
                             "anchor": "Ustalenia dla terenu 1MN:", "evidence": "Linię zabudowy ustala się zgodnie z rysunkiem planu",
                             "page": 1})
    manifest["samples"][1]["annotator"]["independent_human_review"] = "pending"
    errors = ev.validate_corpus_profile(manifest, work, small_profile)
    assert any("blind-ctl-01: zones differ" in e for e in errors)
    assert any("blind-ctl-02: independent_human_review is not done" in e for e in errors)


def test_blind_profile_requires_a_different_second_human(work: Path, small_profile: str) -> None:
    manifest = _frozen(work)
    manifest["second_annotation"]["annotator"] = {"id": "ann-a", "kind": "ai"}
    errors = ev.validate_corpus_profile(manifest, work, small_profile)
    assert any("second_annotation.annotator must be a human" in e for e in errors)
    assert any("different person" in e for e in errors)


def test_extended_fields_are_validated_in_the_text(work: Path) -> None:
    manifest = _frozen(work)
    zone = manifest["samples"][0]["zones"][0]
    zone["absences"][0]["page"] = 2  # kotwica 1MN jest na stronie 1
    zone["absences"].append({"parameter": "max_building_height_m", "status": "not_checked", "note": "x"})  # wartość i brak
    zone["absences"].append({"parameter": "setback_m", "status": "wymyslony"})
    zone["annotations"][0]["condition"] = {"type": "nieznany", "text": "x"}
    zone["descriptive"][0]["evidence"] = "zdanie, którego nie ma w uchwale"
    errors = ev.validate_corpus(manifest, work, "blind-stage1")
    joined = "\n".join(errors)
    assert "anchor is not on page 2" in joined
    assert "a value and an absence in the same pair" in joined
    assert "absence status must be one of" in joined
    assert "condition.type must be one of" in joined
    assert "Evidence not found" in joined


def test_corpus_without_extended_fields_validates_exactly_as_before() -> None:
    manifest = json.loads((FIXTURES_ROOT / "mpzp_evaluation/manifest.json").read_text(encoding="utf-8"))
    base = FIXTURES_ROOT / "mpzp_evaluation"
    assert ev.validate_corpus(manifest, base) == []
    assert ev.annotations_sha256(manifest) == manifest["freeze"]["annotations_sha256"]
    assert not any("absences" in z or "descriptive" in z for s in manifest["samples"] for z in s["zones"])


# --- poprawny powód braku -------------------------------------------------------------------------------

_NS, _ST = "not_stated_in_text", "stated"
# Stany „silnika” z zestawu kontrolnego (policzone ręcznie, patrz docstring testu poniżej).
STATES: dict[str, dict[str, str]] = {
    "1MN": {"max_building_height_m": _ST, "min_intensity": _NS, "max_intensity": _NS, "max_building_coverage_percent": _ST,
            "min_biologically_active_percent": _ST, "roof_angle_min_deg": _ST, "roof_angle_max_deg": _ST,
            "max_storeys": _NS, "setback_m": _NS},
    "2U": {"max_building_height_m": "unresolved", "min_intensity": _NS, "max_intensity": _ST,
           "max_building_coverage_percent": "unresolved", "min_biologically_active_percent": _NS,
           "roof_angle_min_deg": _NS, "roof_angle_max_deg": _NS, "max_storeys": _ST, "setback_m": _NS},
    "3ZP": {**dict.fromkeys(CATALOG, _NS), "max_building_height_m": _NS},
    "4ZP": {**dict.fromkeys(CATALOG, _NS), "min_intensity": "not_checked", "max_intensity": "not_checked",
            "max_storeys": "not_checked"},
}


class _StubEngine:
    name = "stub"
    version = "test"
    supports_discovery = False

    def __init__(self, states: dict[str, dict[str, str]] | None) -> None:
        self.states = states

    def run(self, loaded: Any, symbols: Any) -> EngineResult:
        return EngineResult(zones={}, parameter_states=self.states)


def test_correct_absence_reason_matches_hand_count(work: Path) -> None:
    """Prawda: 26 × not_stated_in_text, 1 × on_drawing (1MN setback), 1 × unresolved (2U wysokość), 8 × stated.

    Silnik: 22 z 26 `not_stated_in_text` poprawnych (2U pokrycie -> unresolved, 3 w 4ZP -> not_checked), on_drawing
    pomylone z not_stated_in_text, unresolved poprawne => 23/28. Błędne `not_stated_in_text`: setback 1MN (anotacja:
    on_drawing) i wysokość 3ZP (anotacja ma wartość 8 m) => 2.
    """
    manifest = _frozen(work)
    result = ev.evaluate(manifest, work, engine=_StubEngine(STATES))
    absence = result["metrics"]["absence_reason"]
    assert absence["status"] == "evaluated"
    reason = absence["correct_reason"]
    assert (reason["numerator"], reason["denominator"]) == (23, 28)
    assert reason["value"] == pytest.approx(23 / 28)
    assert reason["ci95"] == ev.wilson(23, 28)
    assert absence["wrong_not_stated_in_text"] == {"count": 2, "where_annotation_has_value": 1, "where_other_reason": 1}
    assert absence["by_truth_status"] == {
        "not_stated_in_text": {"total": 26, "correct": 22, "predicted": {"not_checked": 3, "not_stated_in_text": 22, "unresolved": 1}},
        "on_drawing": {"total": 1, "correct": 0, "predicted": {"not_stated_in_text": 1}},
        "unresolved": {"total": 1, "correct": 1, "predicted": {"unresolved": 1}},
    }
    assert absence["excluded"] == {"annotator_not_checked": 0, "engine_without_state": 0}
    assert absence["criterion"] == {"min_correct_reason": 0.9, "max_wrong_not_stated_in_text": 0}
    assert absence["passed"] is False
    assert len(result["absence_rows"]) == 36


def test_perfect_engine_passes_the_mp03_criterion(work: Path) -> None:
    manifest = _frozen(work)
    perfect: dict[str, dict[str, str]] = {}
    for sample in manifest["samples"]:
        for zone in sample["zones"]:
            perfect[zone["symbol"]] = {p: ev.truth_status(zone, p)[0] or "not_checked" for p in CATALOG}
    absence = ev.evaluate(manifest, work, engine=_StubEngine(perfect))["metrics"]["absence_reason"]
    assert (absence["correct_reason"]["numerator"], absence["correct_reason"]["denominator"]) == (28, 28)
    assert absence["wrong_not_stated_in_text"]["count"] == 0 and absence["passed"] is True


def test_engine_without_states_scores_zero_and_is_reported(work: Path) -> None:
    manifest = _frozen(work)
    absence = ev.evaluate(manifest, work, engine=_StubEngine(None))["metrics"]["absence_reason"]
    assert absence["correct_reason"]["numerator"] == 0 and absence["excluded"]["engine_without_state"] == 28
    assert absence["passed"] is False


def test_acceptable_status_and_annotator_not_checked() -> None:
    zone = {"symbol": "Z", "annotations": [], "absences": [
        {"parameter": "setback_m", "status": "not_stated_in_text", "acceptable_statuses": ["on_drawing"]},
        {"parameter": "max_storeys", "status": "not_checked", "note": "x"},
    ]}
    sample = {"sample_id": "s", "document_id": "d", "split": "final", "format": "html", "zones": [zone]}
    rows = ev.score_absence_sample(sample, {"gmina": "G"}, {"Z": {"setback_m": "on_drawing", "max_storeys": "not_stated_in_text"}}, "e")
    metrics = ev.absence_metrics(rows)
    assert metrics["correct_reason"]["numerator"] == 1 and metrics["correct_reason"]["denominator"] == 1
    assert metrics["excluded"]["annotator_not_checked"] == 1
    assert metrics["wrong_not_stated_in_text"]["count"] == 0  # not_checked anotatora nie jest błędem silnika
    assert metrics["passed"] is True


def test_old_corpus_reports_no_eligible_cases() -> None:
    assert ev.absence_metrics([])["status"] == "no_eligible_cases"
    assert ev.absence_metrics([])["correct_reason"]["reason"] == "no_eligible_cases"
    base = FIXTURES_ROOT / "mpzp_evaluation"
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    result = ev.evaluate(manifest, base, engine=_StubEngine(None))
    absence = result["metrics"]["absence_reason"]
    assert absence["status"] == "no_eligible_cases" and absence["passed"] is None
    assert result["absence_rows"] == []


def test_derived_states_use_the_production_contract() -> None:
    from app.schemas.mpzp import MpzpParameter, MpzpParseResult, MpzpZoneResult

    parsed = MpzpParseResult(status="complete", zones=[MpzpZoneResult(zone_symbol="1MN", parameters=[
        MpzpParameter(name="max_building_height_m", normalized_value=10.0, confidence=0.9, manual_review_required=False,
                      page_number=1, source_text="Maksymalna wysokość zabudowy - 10,0 m"),
    ])])
    states = ev.derive_parameter_states(parsed, ["1MN", "2U"])
    assert states["1MN"]["max_building_height_m"] == "stated"
    assert {s for p, s in states["1MN"].items() if p != "max_building_height_m"} == {"not_stated_in_text"}
    assert set(states["2U"].values()) == {"not_checked"}
    assert set(states["1MN"]) == set(CATALOG)


# --- konwerter arkusza działek -> prawda lejka ----------------------------------------------------------


def _truth_inputs(work: Path | None = None) -> tuple[list[str], dict[str, Any]]:
    skeleton = _json("skeleton.json")
    derived = sheets_tool.derive(_read("sheet_a.csv"), _read("sheet_b.csv"), _read("adjudication_log.csv"),
                                 _read("resolution_sheet.csv"), skeleton, CONTROL, _json("meta.json"))
    manifest = {**skeleton, "samples": list(derived.samples.values())}
    return [_read("parcels_a.csv"), _read("parcels_b.csv")], manifest


def _build(texts: list[str], manifest: dict[str, Any], **kwargs: Any) -> parcels_tool.Conversion:
    options: dict[str, Any] = {"as_of": "2026-11-25", "act_numbers": _json("act_numbers.json")}
    options.update(kwargs)
    return parcels_tool.build_truth(texts, manifest, CONTROL, FIXTURES_ROOT, **options)


def test_funnel_truth_matches_hand_written_truth_and_funnel_validator() -> None:
    texts, manifest = _truth_inputs()
    result = _build(texts, manifest)
    assert result.truth == _json("expected_funnel_truth.json")
    assert parcels_tool.validate_with_funnel(result.truth, FIXTURES_ROOT) == []
    assert result.skipped == {"absence_status": 28, "acceptable": 1}
    assert result.warnings == []


def test_funnel_truth_cli_writes_a_file_the_funnel_accepts(tmp_path: Path) -> None:
    from scripts import mpzp_parcel_funnel as funnel

    texts, manifest = _truth_inputs()
    # ścieżki dokumentów bezwzględne: manifest leży poza zestawem, prawda poza repozytorium
    manifest["documents"] = {k: {**v, "path": str(CONTROL / v["path"])} for k, v in manifest["documents"].items()}
    manifest_copy = tmp_path / "manifest.json"
    manifest_copy.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "truth.json"
    sheet_a, sheet_b = tmp_path / "pa.csv", tmp_path / "pb.csv"
    sheet_a.write_text(texts[0], encoding="utf-8")
    sheet_b.write_text(texts[1], encoding="utf-8")
    acts = tmp_path / "acts.json"
    acts.write_text(_read("act_numbers.json"), encoding="utf-8")
    code = parcels_tool.main(["--parcels", str(sheet_a), str(sheet_b), "--manifest", str(manifest_copy), "--output", str(output),
                              "--fixtures-root", str(FIXTURES_ROOT), "--as-of", "2026-11-25", "--act-numbers", str(acts)])
    assert code == 0
    assert json.loads(output.read_text(encoding="utf-8")) == _json("expected_funnel_truth.json")
    report = funnel.run_corpus(output, ["legacy"], fixtures_root=FIXTURES_ROOT)
    funnel_result = report["results"]["legacy"]["funnel"]
    # bez zamrożonych odpowiedzi usług przypadki z planem są poza mianownikiem: nic nie jest oceniane ani liczone jako sukces
    assert funnel_result["cases"] == 3
    assert funnel_result["stages"]["act"]["n"] == 0 and funnel_result["stages"]["act"]["not_evaluable"] == 3
    assert funnel_result["stages"]["act"]["not_evaluable_reasons"] == {"FROZEN_RESPONSE_MISSING": 3}


def test_funnel_truth_is_pending_with_one_sheet_or_unfinished_review() -> None:
    texts, manifest = _truth_inputs()
    single = _build(texts[:1], manifest).truth
    assert {c["annotation"]["independent_human_review"] for c in single["cases"]} == {"pending"}
    assert "drugiego arkusza działek" in single["cases"][0]["annotation"]["basis"]
    manifest["samples"][0]["annotator"]["independent_human_review"] = "pending"
    reviews = [c["annotation"]["independent_human_review"] for c in _build(texts, manifest).truth["cases"]]
    assert reviews == ["pending", "completed", "completed", "completed"]


def test_funnel_truth_refuses_inconsistent_inputs() -> None:
    texts, manifest = _truth_inputs()
    with pytest.raises(parcels_tool.TruthRefused) as differing:
        _build([texts[0], texts[1].replace("RU-BETA-1", "RU-BETA-2", 1)], manifest)
    assert any("tylko w arkuszu" in p for p in differing.value.problems)
    with pytest.raises(parcels_tool.TruthRefused) as unknown_zone:
        _build([t.replace("3ZP", "9ZP") for t in texts], manifest)
    assert any("9ZP" in p and "nie występuje w manifeście" in p for p in unknown_zone.value.problems)
    with pytest.raises(parcels_tool.TruthRefused) as no_date:
        _build(texts, manifest, as_of=None)
    assert any("brak daty oceny" in p for p in no_date.value.problems)
    with pytest.raises(parcels_tool.TruthRefused) as bad_source:
        _build([t.replace("kimpzp_map", "gdzies", 1) for t in texts], manifest)
    assert any("symbol_source 'gdzies'" in p for p in bad_source.value.problems)
    other_parcel = [t.replace("141801_4.0001.10/1,blind-ctl-a,RU-ALFA-1,2U", "141801_4.0001.99,blind-ctl-a,RU-ALFA-1,2U") for t in texts]
    with pytest.raises(parcels_tool.TruthRefused) as foreign:
        _build(other_parcel, manifest)
    assert any("parcel_ids" in p for p in foreign.value.problems)


def test_funnel_truth_refuses_documents_outside_the_funnel_fixtures(tmp_path: Path) -> None:
    texts, manifest = _truth_inputs()
    with pytest.raises(parcels_tool.TruthRefused) as outside:
        parcels_tool.build_truth(texts, manifest, CONTROL, tmp_path, as_of="2026-11-25", act_numbers=_json("act_numbers.json"))
    assert any("poza katalogiem fixtures" in p for p in outside.value.problems)


def test_funnel_truth_warns_when_the_resolution_number_is_unknown() -> None:
    texts, manifest = _truth_inputs()
    for document in manifest["documents"].values():
        document.pop("resolution_number", None)
    result = _build(texts, manifest, act_numbers={})
    assert any("brak numeru uchwały" in w for w in result.warnings)
    assert result.truth["cases"][0]["truth"]["resolution_number"] == "RU-ALFA-1"


def test_agreement_script_and_converter_share_the_sheet_layout() -> None:
    columns = _csv_rows(CONTROL / "sheet_a.csv")[0]
    template = (find_repo_root() / "docs/evaluation/templates/mpzp_blind_annotation_sheet.csv").read_text(encoding="utf-8").strip()
    assert columns == template.split(",") == list(agr.SHEET_COLUMNS)
    parcel_columns = _csv_rows(CONTROL / "parcels_a.csv")[0]
    parcel_template = (find_repo_root() / "docs/evaluation/templates/mpzp_blind_parcels_sheet.csv").read_text(encoding="utf-8").strip()
    assert parcel_columns == parcel_template.split(",") == list(parcels_tool.PARCEL_COLUMNS)
