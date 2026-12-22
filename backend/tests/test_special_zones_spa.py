"""#322: rejestr uzdrowisk — migawka jest odtwarzalna z plików Ministerstwa, a wyszukiwanie dotyczy wyłącznie gminy."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

from app.modules.analysis.application.special_zones import analyze_spa
from app.modules.analysis.composition import analyze_special_zones_spa_section
from app.modules.analysis.infrastructure.spa_register import DEFAULT_PATH, JsonSpaRegister

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures/source_contracts/mz_spa_register"
SNAPSHOT = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))


def _builder():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("build_spa_register", ROOT / "scripts/build_spa_register.py")
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_snapshot_is_reproducible_from_the_official_files(tmp_path: Path) -> None:
    out = tmp_path / "spa.json"
    _builder().build(FIXTURES / "rejestr_uzdrowisk_v17.xlsx", FIXTURES / "rejestr_obszarow_ochrony_v17.xlsx", out, date(2026, 12, 17))
    rebuilt = json.loads(out.read_text(encoding="utf-8"))
    assert rebuilt == SNAPSHOT  # migawka w repozytorium jest dokładnie wynikiem skryptu z plików Ministerstwa
    for name, digest in rebuilt["files"].items():
        assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == digest
    assert SNAPSHOT["register_version"] == "17.0" and SNAPSHOT["zones_located"] is False


def test_every_register_row_resolves_to_existing_communes_and_looks_up_back() -> None:
    register = JsonSpaRegister()
    geo = json.loads((ROOT / "app/data/commune_boundaries.geojson").read_text(encoding="utf-8"))
    teryt6 = {f["properties"]["teryt"][:6] for f in geo["features"]}
    spa = [e for e in SNAPSHOT["entries"] if e["kind"] == "spa"]
    protection = [e for e in SNAPSHOT["entries"] if e["kind"] == "spa_protection_area"]
    assert len(spa) == 48 and len(protection) == 7  # liczby pozycji w plikach Ministerstwa
    for entry in SNAPSHOT["entries"]:
        assert entry["commune_teryt6"] and set(entry["commune_teryt6"]) <= teryt6
        for code in entry["commune_teryt6"]:
            found = register.lookup(code)
            assert any(item.name == entry["name"] and item.kind == entry["kind"] for item in found.entries)
    assert register.entries_count == 55


def test_communes_with_several_register_rows_and_two_communes_of_one_name() -> None:
    register = JsonSpaRegister()
    muszyna = register.lookup("121011")
    assert {item.name for item in muszyna.entries} == {"Muszyna", "Złockie", "Żegiestów-Zdrój"}  # trzy uzdrowiska w jednej gminie
    ustka = [c for e in SNAPSHOT["entries"] if e["name"] == "Ustka" for c in e["commune_teryt6"]]
    assert len(ustka) == 2 and all(register.lookup(code).entries for code in ustka)
    krynica = register.lookup("121007")
    assert len([item for item in krynica.entries if item.name == "Krynica-Zdrój"]) == 1  # powtórzony wiersz pliku nie dubluje wpisu


def test_zone_areas_come_from_the_register_and_missing_zones_stay_null() -> None:
    register = JsonSpaRegister()
    augustow = register.lookup("200101").entries[0]
    assert (augustow.zone_a_ha, augustow.zone_b_ha, augustow.zone_c_ha) == (88.87, 305.09, 2909.86)
    horyniec = register.lookup("180903").entries[0]
    assert horyniec.zone_a_ha == 142.0 and horyniec.zone_b_ha == 2474.0  # A1 + A2 sumowane


def test_use_case_statuses_are_disjoint_and_never_claim_the_parcel_is_in_a_zone() -> None:
    register = JsonSpaRegister()
    found = analyze_spa(register, "121011")
    assert found.status == "available" and found.reason_code == "SPECIAL_ZONES_SPA_ZONES_NOT_LOCATED" and found.register_version == "17.0"
    assert "nie granice stref A, B i C" in found.warnings[0]
    missing = analyze_spa(register, "146501")  # Warszawa-Śródmieście bez wpisu (gmina spoza rejestru)
    assert missing.status == "no_match" and missing.entries == () and missing.reason_code is None
    assert analyze_spa(register, None).status == "unknown"


@pytest.mark.parametrize(
    ("identifier", "status"),
    [("121011_3.0001.100", "available"), ("141801_4.0701.23/8", "no_match"), (None, "unknown"), ("POLY-abc", "unknown"), ("MULTI-1", "unknown"), ("garbage", "unknown")],
)
def test_composition_derives_the_commune_only_from_a_real_parcel_identifier(identifier: str | None, status: str) -> None:
    assert analyze_special_zones_spa_section(identifier).status == status


def test_corrupted_snapshot_is_unavailable_not_no_match(tmp_path: Path) -> None:
    class Broken:
        def lookup(self, code):  # type: ignore[no-untyped-def]
            raise ValueError("uszkodzone")

    assert analyze_special_zones_spa_section("121011_3.0001.100", register=Broken()).status == "unavailable"
    (tmp_path / "bad.json").write_text("{nie json", encoding="utf-8")
    with pytest.raises(ValueError):
        JsonSpaRegister(tmp_path / "bad.json")
