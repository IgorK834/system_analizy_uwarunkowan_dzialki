"""Wykresy raportu (#334): lokalne SVG, jawne „brak danych”, null ≠ 0, determinizm."""

from __future__ import annotations

from app.services.report_charts import (
    ASPECT_FLAT_NOTE,
    ASPECT_MISSING_NOTE,
    PROFILE_MISSING_NOTE,
    SLOPE_MISSING_NOTE,
    ProfileSample,
    SlopeClassBar,
    aspect_rose_chart,
    slope_histogram_chart,
    terrain_profile_chart,
)

SECTORS = {"N": 10.0, "NE": 20.0, "E": 0.0, "SE": 5.0, "S": 15.0, "SW": 20.0, "W": 20.0, "NW": 10.0}


def _samples(heights: list[float | None]) -> list[ProfileSample]:
    return [ProfileSample(distance_m=float(i * 5), height_m=h) for i, h in enumerate(heights)]


def test_profile_chart_draws_line_with_gap_for_missing_height() -> None:
    chart = terrain_profile_chart(_samples([100.0, 101.0, None, 100.5, 100.2]), 20.0)
    assert chart.available and chart.note is None and chart.svg is not None
    svg = str(chart.svg)
    assert svg.startswith("<svg") and "http://" not in svg.replace("http://www.w3.org/2000/svg", "")
    assert svg.count("<polyline") >= 2  # NoData przerywa linię zamiast ją interpolować


def test_profile_chart_without_data_is_an_explicit_note_not_a_flat_line() -> None:
    for samples, length in ((None, 10.0), ([], 10.0), (_samples([None, None]), 10.0), (_samples([1.0, 2.0]), None)):
        chart = terrain_profile_chart(samples, length)
        assert chart.svg is None and chart.note == PROFILE_MISSING_NOTE


def test_profile_chart_with_zero_height_is_data_not_missing() -> None:
    chart = terrain_profile_chart(_samples([0.0, 0.0, 0.0]), 10.0)
    assert chart.available  # wysokość 0 m n.p.m. jest wartością, nie brakiem


def test_slope_histogram_treats_missing_share_as_missing_and_zero_as_zero() -> None:
    bars = [
        SlopeClassBar("A", "0–2°", 60.0),
        SlopeClassBar("B", "2–5°", 0.0),
        SlopeClassBar("C", "5–10°", None),
    ]
    chart = slope_histogram_chart(bars)
    assert chart.available
    svg = str(chart.svg)
    assert "brak" in svg  # klasa bez danych jest opisana jako brak, nie jako 0%
    assert "stroke-dasharray" in svg
    assert slope_histogram_chart(None).note == SLOPE_MISSING_NOTE
    assert slope_histogram_chart([]).note == SLOPE_MISSING_NOTE


def test_aspect_rose_variants() -> None:
    chart = aspect_rose_chart(SECTORS, status="defined", mean_azimuth_deg=200.0)
    assert chart.available
    assert aspect_rose_chart(None, status="defined").note == ASPECT_MISSING_NOTE
    assert aspect_rose_chart(SECTORS, status="flat").note == ASPECT_FLAT_NOTE
    partial = aspect_rose_chart({**SECTORS, "N": None}, status="defined")  # type: ignore[dict-item]
    assert partial.available and "brak" in str(partial.svg)


def test_charts_are_deterministic() -> None:
    first = terrain_profile_chart(_samples([100.0, 101.2, 100.7]), 10.0)
    second = terrain_profile_chart(_samples([100.0, 101.2, 100.7]), 10.0)
    assert first.svg == second.svg
    assert aspect_rose_chart(SECTORS, status="defined").svg == aspect_rose_chart(SECTORS, status="defined").svg
