"""Inspektor POG pokazuje te same pola co karta strefy z urzędowych odpowiedzi RU (issue 335).

Dane: zamrożone odpowiedzi WFS ``app-pog`` dla pięciu punktów w Bielsku-Białej (``fixtures/ru_inspector_parity``). Wartości
„urzędowe” czytamy bezpośrednio z XML, a odpowiedź inspektora budują produkcyjne ścieżki domenowe — test porównuje oba.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from app.core.labels import category, label
from app.modules.planning.domain.pog_inspector import INSPECTOR_SCHEMA_VERSION
from tests.ru_inspector_parity_support import FIXTURES, FRONTEND_FIXTURE, MANIFEST, POINT_FILES, build_payload

PARAMETERS = (
    "max_overground_floor_area_ratio",
    "max_building_height_m",
    "max_building_coverage_pct",
    "min_biologically_active_pct",
)
FIXTURE_ROOT = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def payload() -> dict:
    return build_payload()


def test_frozen_files_match_manifest_sha256_and_come_from_official_hosts() -> None:
    manifest = json.loads(MANIFEST.read_text("utf-8"))
    recorded = {item["file"]: item for item in manifest["files"] if item.get("sha256")}
    assert {f"zone_{point}.xml" for point in POINT_FILES} | {"act_246101.xml", "document_246101.xml"} <= set(recorded)
    for name, item in recorded.items():
        assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == item["sha256"], name
        assert item["url"].startswith("https://rejestr-urbanistyczny.gov.pl/"), "wyłącznie urzędowy host RU"
        assert item["status"] == 200 and item["fetched_at"]


def test_inspector_exposes_every_field_of_the_official_zone_card(payload: dict) -> None:
    assert len(payload["cases"]) == 5
    for case in payload["cases"]:
        official, details = case["official"], case["details"]
        act = official["act"]
        assert details["schema"] == INSPECTOR_SCHEMA_VERSION == "pog-inspector/3"
        assert details["designation"] == official["designation"] and details["symbol"] == official["symbol"]
        for name in PARAMETERS:
            assert details["parameters"][name] == official[name], (case["point"], name)
        for kind in ("primary_profiles", "additional_profiles"):
            assert [item["label"] for item in details[kind]] == official[kind], (case["point"], kind)
        resolved = details["act"]
        assert resolved["name"] == act["name"]
        assert resolved["resolution_number"] == act["resolution_number"] == "XXV/529/2026"
        assert resolved["resolution_date"] == act["resolution_date"]
        assert resolved["document_link"] == act["document_link"]
        assert resolved["official_journal"] == act["official_journal"]
        assert resolved["effective_date"] == act["effective_date"]
        assert resolved["legal_valid_from"] == act["valid_from"] == "2026-08-15"
        assert resolved["ru_publish_date"] == act["publish_date"] == "2026-09-01"
        assert resolved["ru_act_url"].endswith("/published/details/pog/1175")


def test_profile_dictionary_labels_equal_official_titles_for_the_five_points(payload: dict) -> None:
    for case in payload["cases"]:
        for kind in ("primary_profiles", "additional_profiles"):
            for item in case["details"][kind]:
                assert label("profile", item["code"]) == item["label"], item


def test_profile_dictionary_covers_every_code_in_frozen_ru_responses() -> None:
    """Każdy kod ``KPT-*`` z zamrożonych odpowiedzi RU ma w słowniku etykietę równą urzędowemu ``xlink:title``."""
    pattern = re.compile(r'<[^<>]*xlink:href="[^"]*#(KPT-[A-Za-z0-9-]+)"[^<>]*xlink:title="([^"]*)"')
    seen: dict[str, set[str]] = {}
    for path in [*FIXTURE_ROOT.rglob("*.xml"), *FIXTURE_ROOT.rglob("*.gml")]:
        for code, title in pattern.findall(path.read_text("utf-8", errors="ignore")):
            seen.setdefault(code, set()).add(title)
    assert len(seen) >= 42, "fixtury RU zawierają co najmniej 42 kody profili"
    dictionary = category("profile")
    assert set(seen) <= set(dictionary), sorted(set(seen) - set(dictionary))
    for code, titles in seen.items():
        assert titles == {dictionary[code]}, code


def test_frontend_fixture_is_in_sync_with_backend_payload(payload: dict) -> None:
    committed = json.loads(FRONTEND_FIXTURE.read_text("utf-8"))
    assert committed == json.loads(json.dumps(payload)), (
        "frontend/test/fixtures/ru-inspector-parity-bielsko.json jest nieaktualny; "
        "wygeneruj: python -m tests.ru_inspector_parity_support"
    )
