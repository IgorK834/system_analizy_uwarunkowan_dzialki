"""#329 (AU-303): poziomy komunikatów, grupowanie ostrzeżeń o tej samej treści i deduplikacja źródeł.

Przypadki ``shared/warnings-parity.json`` są wspólne z frontendem (``frontend/lib/warnings.test.ts``): obie
implementacje muszą dać ten sam wynik. Przypadek ``23_8_audit`` odtwarza dziewięć ostrzeżeń z audytu działki
141801_4.0701.23/8 (oryginalna odpowiedź nie zachowała się w repozytorium); dla niego zamrożony jest też widok raportu PDF.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import pytest
from bs4 import BeautifulSoup

from app.core.report_config import describe_confidence
from app.schemas.analyze import AnalyzeResponse
from app.schemas.source import SourceMetadata, WarningMessage
from app.schemas.warning_consolidation import SEVERITY_CAPS, consolidate_warnings, unique_sources
from app.services.ouz import calculate_ouz_status
from app.services.pog_scenarios import _scenario_unknown_warning
from app.services.report import _build_report_context, _render_report_html
from app.services.report_summary import build_result_summary
from app.shared.labels import category, label
from tests.parcel_fixtures_config import find_repo_root
from tests.test_report_v3 import EXPORT_AT, RECORD, _case, _partial_23_8

_HERE = Path(__file__).resolve()
PARITY_FILE = find_repo_root() / "shared" / "warnings-parity.json"
CASES: list[dict[str, Any]] = json.loads(PARITY_FILE.read_text("utf-8"))["cases"]
SNAPSHOT = _HERE.parent / "fixtures" / "snapshots" / "warnings_23_8_report.txt"


def _warnings(case: dict[str, Any]) -> list[WarningMessage]:
    return [WarningMessage.model_validate(item) for item in case["warnings"]]


def _sources(case: dict[str, Any]) -> list[SourceMetadata]:
    return [SourceMetadata.model_validate(item) for item in case["sources"]]


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_shared_cases_for_grouping_and_source_deduplication(case: dict[str, Any]) -> None:
    result = consolidate_warnings(_warnings(case))
    assert len(result) == len(case["expected_warnings"])
    for actual, expected in zip(result, case["expected_warnings"], strict=True):
        assert actual.code == expected["code"]
        assert actual.codes == expected["codes"]
        assert actual.severity == expected["severity"]
        assert actual.sections == expected["sections"]
        if "message" in expected:
            assert actual.message == expected["message"]
    sources = unique_sources(_sources(case))
    assert [source.source_name for source in sources] == case["expected_source_names"]
    if "expected_source_confidence" in case:
        assert [source.confidence for source in sources] == case["expected_source_confidence"]


def _audit_response() -> AnalyzeResponse:
    case = next(item for item in CASES if item["name"] == "23_8_audit")
    partial, _ = _partial_23_8()
    payload = partial.model_dump(mode="json")
    payload["warnings"] = case["warnings"]
    payload["sources"] = case["sources"]
    return AnalyzeResponse.model_validate(payload)


def test_audit_case_23_8_has_at_most_four_warnings_and_no_duplicate_sources() -> None:
    response = _audit_response()
    assert len(response.warnings) <= 4  # z 9 (audyt 2026-10-05)
    assert len(response.sources) == 4
    keys = [(source.source_id or source.source_name, source.data_release_id) for source in response.sources]
    assert len(keys) == len(set(keys))
    levels = {warning.code: warning.severity for warning in response.warnings}
    assert levels["OUZ_DATA_UNAVAILABLE"] == "info" and levels["POG_SCENARIO_UNKNOWN"] == "warning"
    assert "error" not in levels.values()  # żaden z tych stanów nie jest awarią źródła


def test_summary_manual_items_agree_with_the_grouped_warnings() -> None:
    case = next(item for item in CASES if item["name"] == "23_8_audit")
    summary = build_result_summary(_audit_response())
    texts = sorted(item.text for item in summary.manual if item.id.startswith("warning:"))
    assert texts == sorted(case["expected_summary_warning_items"])


def test_grouping_is_idempotent_and_keeps_codes_for_logic() -> None:
    once = consolidate_warnings(_warnings(CASES[0]))
    assert consolidate_warnings(once) == once
    assert "GDOS_WARNING" in {code for warning in once for code in warning.codes}


# --- Poziomy komunikatów ----------------------------------------------------------------------------------------


def test_ouz_without_data_is_informational_and_invalid_input_stays_an_error() -> None:
    from shapely.geometry import box

    parcel = box(0, 0, 10, 10)
    no_data = calculate_ouz_status(parcel, [])
    assert [(w.code, w.severity) for w in no_data.warnings] == [("OUZ_DATA_UNAVAILABLE", "info")]
    assert no_data.status == "unknown" and no_data.manual_review_required is True  # brak danych ≠ brak OUZ
    bad = calculate_ouz_status(parcel, [parcel], intersection_area_epsilon_sqm=-1.0)
    assert [(w.code, w.severity) for w in bad.warnings] == [("OUZ_INVALID_THRESHOLD", "error")]


def test_pog_scenario_unknown_is_a_warning_not_an_error() -> None:
    assert _scenario_unknown_warning().severity == "warning"


def test_state_codes_are_capped_even_when_an_old_snapshot_says_error() -> None:
    old = [WarningMessage(code=code, message=f"stan {code}", severity="error", source_name="x") for code in SEVERITY_CAPS]
    assert {w.code: w.severity for w in consolidate_warnings(old)} == SEVERITY_CAPS


def test_severity_labels_come_from_the_shared_dictionary() -> None:
    assert set(category("warning_severity")) == {"info", "warning", "error"}
    assert label("warning_severity", "error") == "Błąd źródła lub systemu"


# --- Jedna metryka pewności ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("confidence", "review", "expected"),
    [(1.0, False, "wysoka"), (1.0, True, "wymaga weryfikacji"), (0.6, False, "średnia"), (0.2, False, "niska"), (None, False, "wymaga weryfikacji")],
)
def test_confidence_label_never_says_high_next_to_a_review_requirement(confidence, review, expected) -> None:
    assert describe_confidence(confidence, review) == expected


# --- Raport PDF: zamrożony widok ostrzeżeń i źródeł ---------------------------------------------------------------


def _report_text(response: AnalyzeResponse) -> str:
    _, maps = _case("partial_23_8", "none")
    html = _render_report_html(_build_report_context(response, maps, RECORD, export_at=EXPORT_AT))
    soup = BeautifulSoup(html, "html.parser")
    lines: list[str] = []
    heading = next(h for h in soup.select("h3") if h.get_text().startswith("Tabela 8.4"))
    table = heading.find_next("table")
    lines.append(heading.get_text(" ", strip=True))
    lines += [" | ".join(cell.get_text(" ", strip=True) for cell in row.select("th,td")) for row in table.select("tr")]
    lines.append(heading.find_next("p", class_="note").get_text(" ", strip=True))
    heading = next(h for h in soup.select("h3") if h.get_text().startswith("Tabela 9.1"))
    table = heading.find_next("table")
    lines.append(heading.get_text(" ", strip=True))
    lines += [" | ".join(cell.get_text(" ", strip=True) for cell in row.select("th,td")) for row in table.select("tr")]
    lines.append(table.find_next("p", class_="note").get_text(" ", strip=True))
    return re.sub(r"[ \t]+", " ", "\n".join(lines)) + "\n"


def test_report_warning_and_source_tables_match_the_frozen_snapshot() -> None:
    actual = _report_text(_audit_response())
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(actual, "utf-8")
    assert actual == SNAPSHOT.read_text("utf-8")
    assert "Wynik wymaga ręcznej weryfikacji." in actual
    assert actual.count("wymaga ręcznej weryfikacji") <= 3  # grupa + POG + opis metryki, nie 6 powtórzeń

