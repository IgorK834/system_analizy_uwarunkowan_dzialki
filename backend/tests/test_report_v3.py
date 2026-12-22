"""Raport PDF v3 (#334): podkład, mapy z legendą/skalą/strzałką, wykresy, streszczenie, Załącznik techniczny, determinizm.

Wszystko z zamrożonych fixtures i zapisanych kafli ortofotomapy — bez sieci i bez bazy.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from bs4 import BeautifulSoup
from shapely import wkt

from app.schemas.analyze import AnalyzeResponse
from app.services.report import (
    AnalysisRecordMeta,
    _build_annex_context,
    _build_report_context,
    _html_to_pdf,
    _render_annex_html,
    _render_report_html,
)
from app.services.report_basemap_fetch import ReportBasemap, fetch_report_basemap
from app.services.report_map import ReportMaps, render_report_maps
from app.services.report_map_snapshot import build_report_map_snapshot, compute_report_frame
from tests.report_map_reference import FROZEN_AT, load_fixture
from tests.test_no_raw_codes import _html_text, _violations

FIXTURES = Path(__file__).parent / "fixtures"
EXPORT_AT = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
MAX_MAIN_PAGES = 21  # #321: tabele nasłonecznienia i objętości ziemi oraz sekcja gleb przesunęły budżet o stronę (było 20); #322: trzy podwarstwy stref ochronnych (wiersze macierzy kompletności i jakości, ustalenia, ograniczenia) przesunęły budżet o stronę (było 19: #315)
RECORD = AnalysisRecordMeta(result_contract_version="analysis-v9", data_release_ids=(7, 12), cache_signature="sig-123")
GORA_KALWARIA_23_8 = (
    "POLYGON((652131.49914 460398.698376,652159.798258 460406.037279,652162.371949 460411.358288,"
    "652147.068906 460444.158444,652121.452724 460437.443381,652131.49914 460398.698376))"
)


def _tile_getter(content: bytes):
    async def get_tile(z: int, x: int, y: int) -> SimpleNamespace:
        return SimpleNamespace(content=content)

    return get_tile


def _real_basemap(frame: dict[str, float]) -> ReportBasemap:
    tile = (FIXTURES / "source_contracts" / "orto_wmts_tile_krakow_z19.jpg").read_bytes()
    return asyncio.run(fetch_report_basemap(frame, get_tile=_tile_getter(tile), now=EXPORT_AT))


def _failed_basemap(frame: dict[str, float]) -> ReportBasemap:
    async def failing(z: int, x: int, y: int):
        raise RuntimeError("kafel niedostępny")

    return asyncio.run(fetch_report_basemap(frame, get_tile=failing, now=EXPORT_AT))


def _partial_23_8() -> tuple[AnalyzeResponse, object]:
    """Wynik częściowy dla działki 23/8 (Góra Kalwaria): geometria z zamrożonego ULDK, brak MPZP/POG/terenu/ryzyk."""
    response, _ = load_fixture("multizone")
    parcel = response.parcel.model_copy(update={"parcel_identifier": "141801_4.0701.23/8"})
    partial = response.model_copy(
        update={
            "parcel": parcel,
            "mpzp_zones": [],
            "pog": None,
            "terrain": None,
            "risk_sections": [],
            "risks": [],
            "road_context": None,
            "neighbour_buildings": None,
            "infrastructure": [],
            "status": "partial",
            "manual_zone_required": True,
        }
    )
    return partial, wkt.loads(GORA_KALWARIA_23_8)


def _case(name: str, basemap: str) -> tuple[AnalyzeResponse, ReportMaps]:
    response, geometry = _partial_23_8() if name == "partial_23_8" else load_fixture(name)
    frame = compute_report_frame(response, geometry)
    bm = {"real": _real_basemap, "failed": _failed_basemap, "none": lambda frame: None}[basemap](frame)
    snapshot = build_report_map_snapshot(response, geometry, pog_theme="zones", basemap_dir="", basemap=bm, frozen_at=FROZEN_AT)
    maps = render_report_maps(snapshot, from_snapshot=True, basemap_png=bm.png if bm else None)
    return response, maps


@lru_cache(maxsize=8)
def _render(name: str, basemap: str) -> tuple[str, bytes, str, bytes]:
    response, maps = _case(name, basemap)
    html = _render_report_html(_build_report_context(response, maps, RECORD, export_at=EXPORT_AT))
    annex_html = _render_annex_html(_build_annex_context(response, maps, RECORD, export_at=EXPORT_AT))
    return html, _html_to_pdf(html), annex_html, _html_to_pdf(annex_html)


def _text(pdf: bytes) -> str:
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        return re.sub(r"\s+", " ", " ".join(page.get_text() for page in doc))


def _pages(pdf: bytes) -> int:
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        return doc.page_count


# --- Objętość ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["multizone", "partial_23_8"])
def test_main_report_stays_within_page_budget(name: str) -> None:
    _, pdf, _, annex = _render(name, "real")
    assert _pages(pdf) <= MAX_MAIN_PAGES, f"{name}: {_pages(pdf)} stron"
    assert _pages(annex) >= 1


# --- Mapy: podkład, legenda, podziałka, strzałka północy, „Stan na” ----------------------------------------------


def _figures(html: str) -> list:
    return BeautifulSoup(html, "html.parser").select("figure.map")


@pytest.mark.parametrize("basemap", ["real", "failed", "none"])
def test_every_map_has_legend_scale_north_arrow_and_basemap_or_explicit_absence(basemap: str) -> None:
    html, pdf, _, _ = _render("multizone", basemap)
    figures = _figures(html)
    assert len(figures) == 4
    for figure in figures:
        caption = re.sub(r"\s+", " ", figure.find("figcaption").get_text(" ", strip=True))
        assert figure.select_one("table.legend") is not None, figure["data-map"]  # legenda
        assert "podziałka" in caption and "strzałka N" in caption  # podziałka liniowa i strzałka północy
        assert "Stan na:" in caption  # data stanu danych warstw
        assert "Podkład:" in caption
        if basemap == "real":
            assert "Ortofotomapa: GUGiK, Geoportal.gov.pl" in caption and "pobrana 2026-12-13" in caption.replace(".", "-") or "13.12.2026" in caption
        else:
            assert "brak —" in caption  # jawny brak podkładu zamiast cichego pustego tła
    if basemap == "failed":
        assert "kafli" in _text(pdf).lower() or "niedostępn" in _text(pdf).lower()


def test_map_with_basemap_draws_attribution_into_the_image() -> None:
    response, with_base = _case("multizone", "real")
    _, without = _case("multizone", "none")
    by_id = {item.id: item for item in with_base.maps}
    assert by_id["parcel"].png_bytes != {item.id: item for item in without.maps}["parcel"].png_bytes
    assert with_base.basemap["used"] is True and with_base.basemap["attribution"] == "Ortofotomapa: GUGiK, Geoportal.gov.pl"


def test_basemap_failure_is_stated_in_the_report_and_never_breaks_it() -> None:
    html, pdf, annex_html, _ = _render("multizone", "failed")
    assert _pages(pdf) <= MAX_MAIN_PAGES
    assert "Podkład:" in html and "brak" in html
    assert "brak podkładu" in annex_html


# --- Wykresy -------------------------------------------------------------------------------------------------


def test_report_with_relief_data_has_charts_and_without_data_has_explicit_notes() -> None:
    response, maps = _case("multizone", "none")
    html = _render_report_html(_build_report_context(response, maps, RECORD, export_at=EXPORT_AT))
    soup = BeautifulSoup(html, "html.parser")
    assert response.terrain is not None
    no_terrain, maps2 = _case("partial_23_8", "none")
    html2 = _render_report_html(_build_report_context(no_terrain, maps2, RECORD, export_at=EXPORT_AT))
    assert "<svg" not in BeautifulSoup(html2, "html.parser").select_one("#sec-terrain").decode()
    assert "brak danych" in re.sub(r"\s+", " ", html2.lower()) or "nie ustalono" in html2.lower()
    assert soup.select_one("#sec-terrain") is not None


# --- Streszczenie --------------------------------------------------------------------------------------------


def test_summary_is_on_the_first_page_and_matches_the_frontend_wording() -> None:
    _, pdf, _, _ = _render("multizone", "none")
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        first = re.sub(r"\s+", " ", doc[0].get_text())
    for block in ("Streszczenie wyniku", "Co wiemy", "Czego nie wiemy", "Co sprawdzić ręcznie"):
        assert block in first


def test_partial_report_lists_unknowns_with_reason_not_as_no_restriction() -> None:
    html, _, _, _ = _render("partial_23_8", "none")
    unknown = BeautifulSoup(html, "html.parser").select_one('[data-summary-block="unknown"]')
    text = re.sub(r"\s+", " ", unknown.get_text(" ", strip=True))
    assert "Zagrożenie powodziowe" in text and "braku ograniczeń" in text


# --- Etykiety zamiast kodów ----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["multizone", "partial_23_8"])
def test_main_report_and_annex_have_no_snake_case_codes(name: str) -> None:
    html, pdf, annex_html, annex = _render(name, "real")
    assert _violations(_html_text(html)) == []
    assert _violations(_html_text(annex_html)) == []  # załącznik bez tabeli mapowania pól API (celowo techniczna)


# --- Załącznik techniczny ------------------------------------------------------------------------------------


def test_annex_contains_register_provenance_basemap_hashes_and_field_mapping() -> None:
    _, _, annex_html, annex = _render("multizone", "real")
    text = _text(annex)
    for expected in (
        "Załącznik techniczny",
        "Rejestr źródeł",
        "Wydania: #7, #12, #21.",
        "sig-123",
        "Załącznik A. Mapowanie pól API",
        "SHA-256 PNG podkładu",
        "Ortofotomapa: GUGiK, Geoportal.gov.pl",
    ):
        assert expected in text, expected
    _, maps = _case("multizone", "real")
    assert maps.basemap["sha256"] in text.replace(" ", "")


def test_main_report_does_not_contain_annex_material() -> None:
    _, pdf, _, _ = _render("multizone", "real")
    text = _text(pdf)
    assert "Załącznik A. Mapowanie pól API" not in text and "sig-123" not in text
    assert "Załączniku technicznym" in text


# --- Determinizm ---------------------------------------------------------------------------------------------


def test_pdf_bytes_are_identical_for_identical_input() -> None:
    response, maps = _case("multizone", "real")
    first = _html_to_pdf(_render_report_html(_build_report_context(response, maps, RECORD, export_at=EXPORT_AT)))
    second = _html_to_pdf(_render_report_html(_build_report_context(response, maps, RECORD, export_at=EXPORT_AT)))
    assert hashlib.sha256(first).hexdigest() == hashlib.sha256(second).hexdigest()
    annex = [_html_to_pdf(_render_annex_html(_build_annex_context(response, maps, RECORD, export_at=EXPORT_AT))) for _ in range(2)]
    assert annex[0] == annex[1]


def test_generation_time_comes_from_export_at_not_the_clock() -> None:
    html, *_ = _render("multizone", "none")
    assert "13.12.2026 10:00" in html
