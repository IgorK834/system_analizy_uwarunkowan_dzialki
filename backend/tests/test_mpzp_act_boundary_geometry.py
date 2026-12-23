"""Granica aktu z luźnymi odcinkami nie może wyzerować tabeli aktów.

Geometria jest syntetyczna (surowych geometrii Rejestru Urbanistycznego nie publikujemy), ale ma tę samą wadę co granica
aktu działki ``161101_2.0073.457``: po ``make_valid`` jest to ``GeometryCollection`` (wielokąt i odcinki), bez pola
``coordinates`` w GeoJSON.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
import shapely

from app.services import analysis_orchestrator, mpzp_acts
from app.modules.planning.domain.mpzp_acts import MpzpActRecord

PARCEL = shapely.box(500040, 300040, 500060, 300060)
# Obrys z dwoma „kolcami” (odcinki tam i z powrotem) jest niepoprawny; ``make_valid`` zamienia kolce w luźne odcinki.
ACT_BOUNDARY = shapely.Polygon(
    [
        (500000, 300000), (500100, 300000), (500100, 300050), (500130, 300050), (500100, 300050),
        (500100, 300100), (500050, 300100), (500050, 300130), (500050, 300100), (500000, 300100),
    ]
)


def _resolution() -> mpzp_acts.MpzpActsResolution:
    record = MpzpActRecord(
        act_identifier="PL.TEST.1/161101-MPZP/1",
        title=None,
        resolution_number="I/1/2011",
        resolution_number_basis="identifier",
        effective_from=None,
        effective_to=None,
        legal_status="binding",
        raw_status=None,
        document_url=None,
        document_kind=None,
        legend_url=None,
        drawing_url=None,
        sources=("mpzp_ru",),
        ru=SimpleNamespace(geometry=ACT_BOUNDARY),  # type: ignore[arg-type]
    )
    return mpzp_acts.MpzpActsResolution(
        records=(record,), rejected=(), channels=(), sources={}, agreement="single_channel", warnings=(), parcel=PARCEL
    )


def test_synthetic_boundary_has_the_reported_defect() -> None:
    repaired = shapely.make_valid(ACT_BOUNDARY)

    assert repaired.geom_type == "GeometryCollection"
    assert {part.geom_type for part in repaired.geoms} >= {"Polygon"}
    assert any("LineString" in part.geom_type for part in repaired.geoms)


def test_boundary_collection_is_shown_as_its_polygonal_part() -> None:
    (act,) = mpzp_acts.acts_to_contract(_resolution())

    assert act.boundary_geojson is not None
    assert act.boundary_geojson["geometry"]["type"] in {"Polygon", "MultiPolygon"}
    assert mpzp_acts.MPZP_ACT_BOUNDARY_OMITTED not in act.reason_codes


def test_failed_contract_is_not_an_empty_list_of_acts(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_: Any) -> list[Any]:
        raise KeyError("coordinates")

    monkeypatch.setattr(analysis_orchestrator, "acts_to_contract", broken)

    assert analysis_orchestrator._acts_contract_safely(_resolution()) is None
