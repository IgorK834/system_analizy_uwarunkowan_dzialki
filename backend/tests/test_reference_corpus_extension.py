"""Korpus referencyjny 2.0 (AU-608): rozszerzenie, odtwarzalność, pokrycie i materiały drugiej sesji."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import socket
import sys
from pathlib import Path

import pytest
from shapely.geometry import box, mapping, shape

from tests.parcel_fixtures_config import (
    ReferenceCorpusError,
    _validate_reference_artifacts,
    find_repo_root,
    load_extended_reference_corpus,
    load_reference_corpus,
    read_corpus_manifest,
)

REPO_ROOT = find_repo_root()
SCRIPTS_DIR = REPO_ROOT / "backend/scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import build_reference_corpus_extension as build  # noqa: E402
import evaluate_reference_corpus as evaluation  # noqa: E402
import live_smoke_corpus as smoke  # noqa: E402
import reference_corpus_derive as derive  # noqa: E402
import reference_corpus_matrix as matrix  # noqa: E402
import reference_corpus_second_session as second  # noqa: E402

CORPUS_DIR = REPO_ROOT / "backend/tests/fixtures/reference_corpus"
BASE_SHA256 = "65f16dc25c4fcde8ba6ee9051b3604f909477be7eebdb205fe8dcb8a1786d106"
AUDIT_PARCELS = {"141801_4.0701.23/7", "141801_4.0701.23/8", "126105_9.0001.580/4", "026201_1.0009.1319/4"}


@pytest.fixture(scope="module")
def corpus() -> dict:
    return load_extended_reference_corpus(REPO_ROOT)


@pytest.fixture(scope="module")
def extension(corpus: dict) -> list[dict]:
    return [case for case in corpus["cases"] if "annotation" in case]


def _excerpt(corpus: dict, case: dict) -> dict:
    path = CORPUS_DIR / corpus["artifacts"][f"excerpt:{case['case_id']}"]["path"]
    return json.loads(gzip.decompress(path.read_bytes()))


@pytest.fixture
def raw_excerpts(corpus: dict, extension: list[dict]) -> dict[str, dict]:
    """Surowe wycinki istnieją tylko lokalnie; częściowy komplet jest błędem, a nie powodem pominięcia."""
    present = [(CORPUS_DIR / corpus["artifacts"][f"excerpt:{case['case_id']}"]["path"]).is_file() for case in extension]
    if not any(present):
        pytest.skip("surowe odpowiedzi źródeł nie są publikowane (redistribution: derived_only)")
    assert all(present), "niekompletny katalog artifacts/excerpts"
    return {case["case_id"]: _excerpt(corpus, case) for case in extension}


def _parcel(corpus: dict, case: dict):  # noqa: ANN202 - geometria Shapely
    path = CORPUS_DIR / corpus["artifacts"][f"geometry:{case['case_id']}"]["path"]
    return shape(json.loads(path.read_text("utf-8"))["geometry"])


# --- korpus ----------------------------------------------------------------------------------------------------


def test_base_corpus_is_unchanged_and_included_verbatim(corpus: dict) -> None:
    assert hashlib.sha256((CORPUS_DIR / "manifest.json").read_bytes()).hexdigest() == BASE_SHA256
    base = load_reference_corpus(REPO_ROOT)
    assert len(base["cases"]) == 30
    assert corpus["cases"][:30] == base["cases"]


def test_extended_corpus_meets_size_and_geography(corpus: dict, extension: list[dict]) -> None:
    cases = corpus["cases"]
    assert len({case["parcel_identifier"] for case in cases}) == len(cases) >= 60
    assert len({case["teryt"][:6] for case in cases}) >= 12
    assert len({case["voivodeship"] for case in cases}) >= 6
    assert AUDIT_PARCELS <= {case["parcel_identifier"] for case in cases}
    assert len(extension) == len(cases) - 30


def test_every_extension_case_is_marked_as_unreviewed_model_annotation(extension: list[dict]) -> None:
    for case in extension:
        assert case["annotation"]["annotator"] == "model"
        assert case["annotation"]["blind"] is False
        assert case["annotation"]["human_review"] == "pending"


def test_expected_values_are_reproducible_from_frozen_excerpts_offline(
    corpus: dict, extension: list[dict], raw_excerpts: dict[str, dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    def blocked(*args: object, **kwargs: object) -> None:
        raise AssertionError("korpus nie może używać sieci")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    for case in extension:
        excerpt = raw_excerpts[case["case_id"]]
        derived = derive.derive_case(excerpt, _parcel(corpus, case))
        assert derived["expected"] == case["expected"], case["case_id"]
        evidence = json.loads(
            (CORPUS_DIR / corpus["artifacts"][f"evidence:{case['case_id']}"]["path"]).read_text("utf-8"))
        assert derived["observations"] == evidence["observations"], case["case_id"]


def test_raw_index_records_source_url_time_and_digest(extension: list[dict]) -> None:
    index = json.loads((CORPUS_DIR / "raw_excerpts_index.json").read_text("utf-8"))["cases"]
    assert set(index) == {case["case_id"] for case in extension}
    for case_id, requests in index.items():
        assert {request["source"] for request in requests} == {"uldk", "ru_pog", "isok", "gdos", "nmt", "kimpzp"}, case_id
        for request in requests:
            assert set(request) == {"source", "url", "captured_at", "status", "sha256"}, case_id
            assert request["url"].startswith("https://"), case_id
            assert request["captured_at"].startswith("2026-"), case_id
            if request["status"] == 200:
                assert len(request["sha256"]) == 64, case_id


def test_raw_index_matches_local_excerpts(raw_excerpts: dict[str, dict], tmp_path: Path) -> None:
    build.write_raw_index(tmp_path, raw_excerpts)
    assert (tmp_path / "raw_excerpts_index.json").read_bytes() == (CORPUS_DIR / "raw_excerpts_index.json").read_bytes()


def test_raw_responses_of_derived_only_sources_are_not_published() -> None:
    ignored = (REPO_ROOT / ".gitignore").read_text("utf-8").splitlines()
    assert "backend/tests/fixtures/reference_corpus/artifacts/excerpts/" in ignored


def test_only_raw_excerpts_may_be_missing_and_present_ones_are_verified(tmp_path: Path) -> None:
    artifact = {"path": "a.bin", "media_type": "application/gzip", "source_id": "s", "crs": "EPSG:2180",
                "sha256": "0" * 64, "redistribution_basis": "test"}

    def errors(artifact_id: str) -> list[str]:
        found: list[str] = []
        _validate_reference_artifacts({artifact_id: artifact}, {"s": {}}, tmp_path, found)
        return found

    assert errors("excerpt:x") == []
    assert any("brak pliku" in error for error in errors("evidence:x"))
    (tmp_path / "a.bin").write_bytes(b"inna")
    assert any("SHA-256 nie zgadza" in error for error in errors("excerpt:x"))


def test_unknown_sections_never_carry_zero_values(extension: list[dict]) -> None:
    for case in extension:
        for name, section in case["expected"].items():
            if section["status"] != "unknown":
                continue
            values = section["values"]
            for key, value in values.items():
                if isinstance(value, dict):
                    assert value["value"] in (None, "unknown"), (case["case_id"], name, key)


def test_extension_covers_required_difficult_cases(corpus: dict) -> None:
    facts = matrix.case_facts(corpus)
    extension = [item["tags"] for item in facts if item["extension"]]
    everything = [item["tags"] for item in facts]
    required = (
        "municipality_pog_binding", "municipality_pog_project", "municipality_pog_not_listed", "pog_legal_force",
        "pog_in_progress", "pog_zones_multiple", "flood_intersection", "flood_none", "nature_intersection",
        "nature_none", "vertices_100plus", "parcel_over_20ha", "kimpzp_format_tabela_obowiazujace_mpzp",
        "kimpzp_format_tabela_app_featureinfo", "kimpzp_format_karta_vmpzp", "kimpzp_format_komunikat_brak_wyniku",
    )
    for tag in required:
        assert any(tag in tags for tags in extension), tag
    assert any("mpzp_vector" in tags for tags in everything)


def test_coverage_matrix_file_is_up_to_date(capsys: pytest.CaptureFixture[str]) -> None:
    assert matrix.main(["--check"]) == 0, capsys.readouterr().err


def test_matrix_check_reports_a_stale_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(matrix, "OUTPUT", tmp_path / "matrix.md")
    assert matrix.main(["--check"]) == 1
    assert matrix.main([]) == 0
    assert matrix.main(["--check"]) == 0


# --- scalanie manifestów ---------------------------------------------------------------------------------------


def _write_pair(tmp_path: Path, **overrides: object) -> Path:
    base = {"sources": {"a": {}}, "artifacts": {"x": {}}, "cases": [{"case_id": "one"}]}
    payload = json.dumps(base).encode()
    (tmp_path / "base.json").write_bytes(payload)
    annotation = {"annotator": "model", "blind": False, "human_review": "pending"}
    child = {"extends": {"manifest": "base.json", "sha256": hashlib.sha256(payload).hexdigest()},
             "sources": {"b": {}}, "artifacts": {"y": {}}, "cases": [{"case_id": "two", "annotation": annotation}]}
    child.update(overrides)
    path = tmp_path / "child.json"
    path.write_text(json.dumps(child), "utf-8")
    return path


def test_read_corpus_manifest_merges_extension(tmp_path: Path) -> None:
    merged = read_corpus_manifest(_write_pair(tmp_path))
    assert [case["case_id"] for case in merged["cases"]] == ["one", "two"]
    assert set(merged["sources"]) == {"a", "b"}
    assert set(merged["artifacts"]) == {"x", "y"}


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"extends": {"manifest": "base.json", "sha256": "0" * 64}}, "SHA-256"),
        ({"extends": {"manifest": "../base.json", "sha256": "0" * 64}}, "nazwą pliku"),
        ({"extends": {"manifest": "missing.json", "sha256": "0" * 64}}, "bazowego"),
        ({"cases": [{"case_id": "two"}]}, "annotation"),
        ({"cases": [{"case_id": "two", "annotation": {"annotator": "model", "blind": True,
                                                        "human_review": "done"}}]}, "ślepa"),
        ({"artifacts": {"x": {}}}, "nadpisuje"),
    ],
)
def test_read_corpus_manifest_rejects_invalid_extension(tmp_path: Path, overrides: dict, message: str) -> None:
    with pytest.raises(ReferenceCorpusError, match=message):
        read_corpus_manifest(_write_pair(tmp_path, **overrides))


def test_live_smoke_loads_extended_manifest(tmp_path: Path) -> None:
    manifest, _ = smoke.load_manifest(CORPUS_DIR / "manifest_v2.json")
    assert len(smoke.manifest_cases(manifest)) == 64
    broken = _write_pair(tmp_path, extends={"manifest": "base.json", "sha256": "0" * 64})
    with pytest.raises(smoke.SmokeError, match="SHA-256"):
        smoke.load_manifest(broken)
    with pytest.raises(smoke.SmokeError, match="bazowego"):
        smoke.load_manifest(_write_pair(tmp_path, extends={"manifest": "missing.json", "sha256": "0"}))


# --- ewaluacja -------------------------------------------------------------------------------------------------


def test_offline_evaluation_reports_extension_separately(tmp_path: Path) -> None:
    assert evaluation.main(["--corpus", str(CORPUS_DIR / "manifest_v2.json"), "--output-dir", str(tmp_path)]) == 0
    report = json.loads((tmp_path / "evaluation.json").read_text("utf-8"))
    assert report["metrics"]["failed_cases"]["value"] == 0
    assert set(report["subsets"]) == {"base_1.0", "extension_model_annotated_pending_review"}
    assert report["subsets"]["base_1.0"]["case_count"]["value"] == 30
    assert "Osobno: korpus 1.0 i rozszerzenie" in (tmp_path / "report.md").read_text("utf-8")


def test_base_evaluation_has_no_subsets() -> None:
    manifest, _ = evaluation.load_corpus(CORPUS_DIR / "manifest.json")
    assert evaluation.subset_metrics(manifest, []) == {}


def test_share_errors_compare_totals_per_symbol() -> None:
    expected = {"values": {"zones": [{"symbol": "SW", "share": 40.0}, {"symbol": "SW", "share": 20.0},
                                      {"symbol": "SN", "share": 40.0}]}}
    actual = {"values": {"zones": [{"symbol": "SW", "share": 60.0}, {"symbol": "SN", "share": 39.0}]}}
    assert evaluation._share_errors(expected, actual) == pytest.approx([0.0, 1.0])


def test_nearby_risk_objects_are_not_counted_as_intersections() -> None:
    near = {"section": "flood", "proximity_status": "near", "distance_m": 501.0, "intersection_area_sqm": None}
    crossing = {"section": "flood", "proximity_status": "intersection", "intersection_area_sqm": 12.0}
    section = {"status": "available"}
    assert evaluation.risk_section_from_structured(section, [near])["values"]["relation"] == "none"
    both = evaluation.risk_section_from_structured(section, [near, crossing])["values"]
    assert (both["relation"], both["feature_count"]) == ("intersection", 1)


# --- reguły wyznaczania wartości -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "kind", "outcome"),
    [
        ("<b>Obowązujące MPZP</b><td><b>Nr uchwały: </b></td><td>XI/1/11</td>"
         "<a href='https://bip.example/u.pdf'>Tekst uchwały</a>", "tabela_obowiazujace_mpzp", "acts"),
        ("<table><tr><th>tytul</th><th>status_href</th></tr><tr><td>app.AktPlanowaniaPrzestrzennego.MPZP Uchwała nr "
         "V/2/19</td><td>x/legalForce</td></tr></table>", "tabela_app_featureinfo", "acts"),
        ("<table><tr><th>Poziom informatyzacji</th><td>wektorowy</td></tr><tr><th>Uchwała</th><td>7/2020</td></tr>"
         "</table>", "karta_vmpzp", "acts"),
        ("<style>a{}</style>  ", "pusta_odpowiedz", "empty"),
        ("<p>Gmina: brak wyniku dla wskazanego obszaru</p>", "komunikat_brak_wyniku", "none"),
        ("brak serwisu dla wskazanego obszaru", "komunikat_brak_serwisu", "not_served"),
        ("msWMSLoadGetMapParams(): WMS server error.", "blad_serwera_gminy", "source_error"),
        ("<p>coś innego</p>", "nierozpoznany", "unrecognised"),
    ],
)
def test_kimpzp_response_formats(body: str, kind: str, outcome: str) -> None:
    got_kind, got_outcome, acts = derive.kimpzp_response(body)
    assert (got_kind, got_outcome) == (kind, outcome)
    assert bool(acts) is (outcome == "acts")


def test_mpzp_section_without_acts_is_unknown_and_multiple_acts_are_not_chosen() -> None:
    failed = derive.mpzp_section({"points": [{"body": None}, {"body": "brak serwisu dla wskazanego obszaru"}]})
    assert failed[0]["status"] == "unknown"
    assert failed[0]["values"]["zone_count"]["value"] is None
    assert failed[3] == ["not_served", "request_failed"]
    card = ("<table><tr><th>Poziom informatyzacji</th></tr><tr><th>Uchwała</th><td>{}</td></tr></table>")
    section, observation, _, _ = derive.mpzp_section(
        {"points": [{"body": card.format("A/1")}, {"body": card.format("B/2")}]})
    assert section["values"]["plan_id"]["value"] is None
    assert len(section["values"]["acts"]) == 2
    assert observation is not None and observation["plan_id"] is None


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Hmin:\t10.0\nHmax:\t12.5\n", (10.0, 12.5)),
        ("Hmin:\t2500\nHmax:\t0\n", (None, None)),
        ("error:\tpolygon too big\n", (None, None)),
        ("Polygon:\tx\n", (None, None)),
        (None, (None, None)),
    ],
)
def test_parse_nmt_treats_sentinels_and_errors_as_unknown(body: str | None, expected: tuple) -> None:
    assert derive.parse_nmt(body)[:2] == expected


def test_terrain_is_unknown_above_area_limit_and_on_http_error() -> None:
    excerpt = {"body": "Hmin:\t1\nHmax:\t2\n", "requests": [{"status": 200}]}
    assert derive.terrain_section(box(0, 0, 400, 400), excerpt)[0]["status"] == "unknown"
    assert derive.terrain_section(box(0, 0, 10, 10), excerpt)[0]["values"]["class"]["value"] == "flat"
    failed = derive.terrain_section(box(0, 0, 10, 10), {"body": None, "requests": [{"status": 414}]})
    assert "414" in failed[1]["error"]


def _pog_excerpt(zone, ouz=None, status: str = "x/legalForce") -> dict:  # noqa: ANN001
    feature = {"geometry": mapping(zone), "symbol": "SW", "lokalnyId": "1", "przestrzenNazw": "p",
               "wersjaId": "1", "status": status}
    return {"status": "ok", "features": {
        "StrefaPlanistyczna": [feature],
        "ObszarUzupelnieniaZabudowy": [{**feature, "geometry": mapping(ouz)}] if ouz is not None else []}}


@pytest.mark.parametrize(
    ("ouz", "relation"),
    [(None, "outside"), (box(0, 0, 10, 10), "inside"), (box(0, 0, 5, 10), "partial"),
     (box(9.95, 0, 12, 10), "boundary")],
)
def test_ouz_relation_thresholds(ouz, relation: str) -> None:  # noqa: ANN001
    pog, section, _ = derive.pog_and_ouz(box(0, 0, 10, 10), _pog_excerpt(box(0, 0, 10, 10), ouz), None)
    assert pog["values"]["legal_status"]["value"] == "legal_force"
    assert section["values"]["relation"]["value"] == relation


def test_pog_without_zone_or_response_is_unknown_not_absent() -> None:
    parcel = box(0, 0, 10, 10)
    for excerpt in ({"status": "failed"}, _pog_excerpt(box(100, 100, 110, 110))):
        pog, ouz, observation = derive.pog_and_ouz(parcel, excerpt, "w opracowaniu")
        assert pog["status"] == ouz["status"] == "unknown"
        assert pog["values"]["zone_count"]["value"] is None and observation is None


def test_failed_risk_source_is_unknown_and_touch_is_manual_review() -> None:
    parcel = box(0, 0, 10, 10)
    assert derive.flood_section(parcel, {"status": "failed"})[0]["status"] == "unknown"
    touch = {"status": "ok", "features": [{"geometry": mapping(box(10, 0, 20, 10)), "class": "1%", "gml_id": "a"}]}
    section = derive.flood_section(parcel, touch)[0]
    assert section["values"]["relation"]["value"] in {"boundary", "none"}


# --- druga sesja -----------------------------------------------------------------------------------------------


def test_second_session_sample_is_deterministic_stratified_and_blank(corpus: dict) -> None:
    case_ids = second.select(corpus)
    assert case_ids == second.select(corpus)
    assert len(case_ids) == 13 >= 0.2 * len(corpus["cases"])
    with second.SHEET.open(encoding="utf-8", newline="") as handle:
        committed = list(csv.DictReader(handle))
    # Zatwierdzony arkusz jest pusty: nie zawiera wartości oczekiwanych ani odpowiedzi.
    assert committed == second.sheet_rows(corpus, case_ids)
    assert not any(row["value"] or row["notes"] for row in committed)
    ids = {case["case_id"]: case for case in corpus["cases"]}
    assert {"annotation" in ids[case_id] for case_id in case_ids} == {True, False}


def _filled(corpus: dict, case_ids: list[str]) -> list[dict[str, str]]:
    """Arkusz wypełniony mechanicznie — wyłącznie do testu kalkulatora, nie jest drugą sesją."""
    rows = second.sheet_rows(corpus, case_ids)
    cases = {case["case_id"]: case for case in corpus["cases"]}
    session = {"session.observer": "test", "session.observed_on": "2027-01-01", "session.tool": "test",
               "session.has_not_seen_expected": "tak"}
    for row in rows:
        if not row["case_id"]:
            row["value"] = session[row["metric"]]
            continue
        value = second.expected_value(cases[row["case_id"]], row["metric"])
        row["value"] = ("unknown" if value is None
                        else ";".join(sorted(value)) if isinstance(value, frozenset) else str(value))
    return rows


def test_agreement_refuses_blank_incomplete_and_contaminated_sheets(corpus: dict) -> None:
    case_ids = second.select(corpus)
    with pytest.raises(second.SheetError, match="niewypełniony"):
        second.agreement(corpus, second.sheet_rows(corpus, case_ids), case_ids)
    rows = _filled(corpus, case_ids)
    rows[-1]["value"] = ""
    with pytest.raises(second.SheetError, match="Puste"):
        second.agreement(corpus, rows, case_ids)
    with pytest.raises(second.SheetError, match="nie odpowiadają"):
        second.agreement(corpus, _filled(corpus, case_ids)[:-1], case_ids)
    rows = _filled(corpus, case_ids)
    rows[3]["value"] = "nie"
    with pytest.raises(second.SheetError, match="niezależna"):
        second.agreement(corpus, rows, case_ids)


@pytest.mark.parametrize(
    ("metric", "value"),
    [("geometry.area", "abc"), ("geometry.area", "inf"), ("flood.relation", "maybe"), ("pog.zone_symbols", ";")],
)
def test_agreement_rejects_unreadable_values(corpus: dict, metric: str, value: str) -> None:
    case_ids = second.select(corpus)
    rows = _filled(corpus, case_ids)
    next(row for row in rows if row["metric"] == metric)["value"] = value
    with pytest.raises(second.SheetError):
        second.agreement(corpus, rows, case_ids)


def test_agreement_cli(tmp_path: Path, corpus: dict, capsys: pytest.CaptureFixture[str]) -> None:
    sheet = tmp_path / "sheet.csv"
    assert second.main(["sample", "--sheet", str(sheet)]) == 0
    assert second.main(["sample", "--sheet", str(sheet)]) == 2
    assert second.main(["agreement", "--sheet", str(sheet)]) == 2
    rows = _filled(corpus, second.select(corpus))
    area = next(row for row in rows if row["metric"] == "geometry.area")
    area["value"] = str(float(area["value"]) + 100).replace(".", ",")
    second.write_sheet(sheet, rows)
    assert second.main(["agreement", "--sheet", str(sheet)]) == 0
    output = capsys.readouterr().out
    assert "NIEUSTALONY" in output and "ROZBIEŻNOŚĆ" in output
    assert second.main(["agreement", "--sheet", str(sheet), "--threshold", "0.5"]) == 0
    assert second.main(["agreement", "--sheet", str(sheet), "--threshold", "1.0"]) == 1
