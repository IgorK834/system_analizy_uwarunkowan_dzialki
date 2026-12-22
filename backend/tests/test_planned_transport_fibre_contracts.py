"""Spike SW1 #323 (AU-217): planowane drogi i koleje oraz światłowód — dowody braku kontraktu.

Zamrożone odpowiedzi oficjalnych usług (``tests/fixtures/source_contracts/planned_transport_fibre``) uzasadniają status
``contract_required`` trzech źródeł katalogu. Test zmienia się na czerwono, gdy źródło zacznie spełniać kontrakt
(np. GDDKiA włączy WFS) albo gdy ktoś uruchomi źródło bez kontraktu.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app.core.data_sources import SourceNotRunnableError, ensure_source_runnable, get_catalog

FIXTURES = Path(__file__).parent / "fixtures" / "source_contracts" / "planned_transport_fibre"
SOURCE_IDS = ("gddkia_planned_roads", "plk_planned_rail", "uke_fibre_access")


@pytest.mark.parametrize("source_id", SOURCE_IDS)
def test_sources_are_contract_required_and_not_runnable(source_id: str) -> None:
    entry = get_catalog().get(source_id)
    assert entry.status.value == "contract_required"
    assert entry.contract_confirmed is False
    assert entry.production_ready is False
    assert entry.redistribution == "unconfirmed"
    with pytest.raises(SourceNotRunnableError):
        ensure_source_runnable(source_id)


def test_gddkia_geoportal_service_is_wms_only_without_investment_status() -> None:
    capabilities = (FIXTURES / "gddkia_siecdrogowa_wms_getcapabilities.xml").read_text(encoding="utf-8")
    names = re.findall(r"<Name>([^<]+)</Name>", capabilities)
    assert {"punkty", "glowne", "glownep", "ekspresowe", "autostrady"} <= set(names)
    assert not re.search(r"(?i)budow|planow|inwestycj", " ".join(names))
    wfs = (FIXTURES / "gddkia_siecdrogowa_wfs_not_enabled.xml").read_text(encoding="utf-8")
    assert "WFS request not enabled" in wfs


def test_gddkia_construction_status_table_has_no_geometry() -> None:
    structure = json.loads((FIXTURES / "dane_gov_stan_budowy_drog_2026-07-03_structure.json").read_text(encoding="utf-8"))
    assert structure["has_geometry_or_coordinates"] is False
    assert structure["has_voivodeship_or_teryt"] is False
    assert "stan" in structure["columns"]


def test_uke_machine_access_requires_authentication() -> None:
    for name in ("uke_internet_gov_pl_address_points_403.json", "uke_internet_gov_pl_investment_plans_export_401.json"):
        assert "uwierzytelniaj" in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["detail"]
    dataset = json.loads((FIXTURES / "dane_gov_dataset_3284.json").read_text(encoding="utf-8"))
    assert dataset["attributes"]["license_name"] == "CC0 1.0"
    legacy = json.loads((FIXTURES / "dane_gov_dataset_588.json").read_text(encoding="utf-8"))
    assert "nie będzie już aktualizowany" in legacy["attributes"]["notes"]


def test_uke_planned_investments_register_is_textual_and_stale() -> None:
    head = (FIXTURES / "uke_rejestr_inwestycji_planowanych_2020-04-30_head.csv").read_bytes().decode("cp1250").splitlines()[0]
    assert head.startswith("Region;Region;Region;Lokalizacja;")
    assert not re.search(r"(?i)wsp|geom|lat|lon|epsg", head)
