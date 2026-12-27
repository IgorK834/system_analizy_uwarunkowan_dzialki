"""#359: powiat z enklawami — granica w kilku obiektach ``OT_ADJA_A`` tworzy zasięg wieloczęściowy.

Paczki syntetyczne: zamrożona paczka Legnicy (0262), w której klasa granic dostaje dodatkowe, wymyślone obiekty
(części, powtórzenia, starsze wersje, obiekty sprzeczne). Geometrie dodanych części są wymyślone.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pyproj import Transformer
from shapely.geometry import box
from shapely.wkb import dumps as dump_wkb
from shapely.wkb import loads as load_wkb
from sqlalchemy import text

from app.db.session import SessionLocal
from app.main import app
from app.modules.analysis.infrastructure.bdot_repository import PostgisBdotIndex
from app.modules.imports.domain.bdot10k import (
    REJECT_OVERLAPPING_EXTENT,
    Bdot10kValidationError,
    RawFeature,
    select_extent,
)
from app.modules.imports.infrastructure.bdot10k.geometry import ShapelyGeometryTools
from tests.bdot_support import import_package, package_path, purge_bdot
from tests.test_bdot10k_import_domain import MAPPING

_ADJA = "__OT_ADJA_A.xml"
_BASE_ID = "28C08C6A-52E3-CDC0-E053-CA2BA8C07CE4"
_VERSION = "2026-05-07T00:00:00"
# Dwie części ok. 15 km na zachód od Legnicy i przerwa między nimi (EPSG:2180, easting/northing).
EXCLAVE_A = box(280_000, 372_000, 280_400, 372_400)
EXCLAVE_B = box(281_000, 372_000, 281_200, 372_200)
GAP_POINT = (280_700, 372_100)


def _county_object(xml: str) -> str:
    for member in re.findall(r"<gml:featureMember>.*?</gml:featureMember>", xml, re.S):
        if "<ot:rodzaj>powiat</ot:rodzaj>" in member:
            return member
    raise AssertionError("brak obiektu powiatu w paczce")


def _variant(
    member: str,
    *,
    local_id: str,
    geometry=None,
    version: str = _VERSION,
    name: str = "Legnica",
    ended: str | None = None,
) -> str:
    member = member.replace(_BASE_ID, local_id).replace(_VERSION, version)
    member = member.replace("<ot:nazwa>Legnica</ot:nazwa>", f"<ot:nazwa>{name}</ot:nazwa>")
    if geometry is not None:
        positions = " ".join(f"{x:.2f} {y:.2f}" for x, y in geometry.exterior.coords)
        member = re.sub(r"<gml:posList>.*?</gml:posList>", f"<gml:posList>{positions}</gml:posList>", member, flags=re.S)
    if ended is not None:
        member = member.replace(
            "<ot:oznaczenieZmiany>", f"<ot:koniecWersjiObiektu>{ended}</ot:koniecWersjiObiektu><ot:oznaczenieZmiany>"
        )
    return member


def _package(target: Path, *extra) -> Path:
    """Paczka 0262 z dopisanymi obiektami granicy; ``extra`` to funkcje budujące obiekt z obiektu powiatu."""
    with zipfile.ZipFile(package_path("0262")) as source, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for info in source.infolist():
            data = source.read(info)
            if info.filename.endswith(_ADJA):
                xml = data.decode("utf-8-sig")
                base = _county_object(xml)
                added = "".join(build(base) for build in extra)
                data = xml.replace("</gml:FeatureCollection>", added + "</gml:FeatureCollection>").encode("utf-8")
            out.writestr(info.filename, data)
    return target


def _exclave_a(base: str) -> str:
    return _variant(base, local_id="SYNT-A", geometry=EXCLAVE_A)


def _exclave_b(base: str) -> str:
    return _variant(base, local_id="SYNT-B", geometry=EXCLAVE_B)


@pytest.fixture
def clean_bdot():
    with SessionLocal() as session:
        purge_bdot(session)
    yield
    with SessionLocal() as session:
        purge_bdot(session)


def _extent_of(session) -> tuple[int, float, bool]:
    row = session.execute(
        text("SELECT ST_NumGeometries(extent), ST_Area(extent), ST_IsValid(extent) FROM bdot_releases")
    ).one()
    return int(row[0]), float(row[1]), bool(row[2])


def _single_extent_area(tmp_path: Path) -> float:
    with SessionLocal() as session:
        import_package(session, "0262", tmp_path)
        parts, area, _ = _extent_of(session)
        purge_bdot(session)
    assert parts == 1
    return area


@pytest.mark.integration
def test_disjoint_parts_become_one_multipart_extent_used_by_coverage(tmp_path: Path, clean_bdot) -> None:
    main_area = _single_extent_area(tmp_path)
    package = _package(tmp_path / "0262_GML.zip", _exclave_a, _exclave_b)
    with SessionLocal() as session:
        outcome = import_package(session, "0262", tmp_path, package=package)
        parts, area, valid = _extent_of(session)
        assert outcome.status == "succeeded" and outcome.stats["extent_objects"] == 3
        assert (parts, valid) == (3, True)
        assert area == pytest.approx(main_area + EXCLAVE_A.area + EXCLAVE_B.area)
        boundaries = session.execute(text("SELECT class_stats->'boundaries' FROM bdot_releases")).scalar_one()
        assert boundaries["used"] == 3

        index = PostgisBdotIndex(session, statement_timeout_ms=10_000)
        inside = box(280_100, 372_100, 280_140, 372_140)
        (release,) = index.releases_for(inside.wkt, 50.0)
        assert release.teryt_powiat == "0262"
        near = index.coverage((release,), inside.wkt, 50.0)
        assert (near.parcel_covered, near.search_area_covered) == (True, True)
        wide = index.coverage((release,), inside.wkt, 500.0)
        assert (wide.parcel_covered, wide.search_area_covered) == (True, False)
        x, y = GAP_POINT
        assert index.releases_for(box(x - 20, y - 20, x + 20, y + 20).wkt, 50.0) == ()

    to_wgs84 = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True).transform
    client = TestClient(app)
    for point, covered in (((281_100, 372_100), True), (GAP_POINT, False)):
        lon, lat = to_wgs84(*point)
        body = client.get("/api/v1/coverage/bdot10k", params={"lon": lon, "lat": lat}).json()
        assert body["point"]["covered"] is covered


@pytest.mark.integration
def test_repeated_and_older_objects_do_not_change_the_extent(tmp_path: Path, clean_bdot) -> None:
    main_area = _single_extent_area(tmp_path)
    package = _package(
        tmp_path / "0262_GML.zip",
        lambda base: base,  # wierne powtórzenie obiektu powiatu
        lambda base: _variant(base, local_id=_BASE_ID, version="2020-01-01T00:00:00", geometry=EXCLAVE_B),
        lambda base: _variant(base, local_id="SYNT-A", geometry=EXCLAVE_A),
        lambda base: _variant(base, local_id="SYNT-A2", geometry=EXCLAVE_A),  # ten sam obrys, inny identyfikator
    )
    with SessionLocal() as session:
        outcome = import_package(session, "0262", tmp_path, package=package)
        parts, area, _ = _extent_of(session)
        boundaries = session.execute(text("SELECT class_stats->'boundaries' FROM bdot_releases")).scalar_one()

    assert outcome.status == "succeeded" and parts == 2
    assert area == pytest.approx(main_area + EXCLAVE_A.area)
    assert (boundaries["duplicates"], boundaries["superseded"]) == (1, 1)


@pytest.mark.integration
@pytest.mark.parametrize(
    ("build", "message"),
    [
        (lambda base: _variant(base, local_id="SYNT-A", geometry=EXCLAVE_A, name="Lubin"), "o różnych nazwach: Legnica, Lubin"),
        (lambda base: _variant(base, local_id="SYNT-A", geometry=EXCLAVE_A, version="2021-01-01T00:00:00"),
         "w różnych lub nieczytelnych wersjach: 2021-01-01, 2026-05-07"),
        (lambda base: _variant(base, local_id="SYNT-A", geometry=EXCLAVE_A, ended="2026-06-01T00:00:00"),
         "z zakończoną wersją"),
        (lambda base: _variant(base, local_id=_BASE_ID, geometry=EXCLAVE_A), "różne geometrie obiektu"),
        (lambda base: _variant(base, local_id="SYNT-A", geometry=box(295_000, 371_000, 300_000, 375_000)),
         "nakładają się"),
    ],
    ids=["inna-nazwa", "inna-wersja", "zakonczona-wersja", "ten-sam-id-inna-geometria", "nakladanie"],
)
def test_conflicting_objects_reject_the_package_and_publish_nothing(
    tmp_path: Path, clean_bdot, build, message: str
) -> None:
    package = _package(tmp_path / "0262_GML.zip", build)
    with SessionLocal() as session:
        with pytest.raises(Bdot10kValidationError, match=message) as error:
            import_package(session, "0262", tmp_path, package=package)
        session.rollback()
        assert session.execute(text("SELECT count(*) FROM bdot_releases")).scalar_one() == 0
    assert "0262" in str(error.value) and "zasięg wydania jest nieustalony" in str(error.value)


def _unit(local_id: str | None, geometry=None, **attributes: object) -> RawFeature:
    values = {"lokalnyId": local_id, "rodzaj": "powiat", "identyfikatorTERYTjednostki": "2402", "nazwa": "bielski",
              "wersja": _VERSION, **attributes}
    return RawFeature(values, dump_wkb(geometry if geometry is not None else EXCLAVE_A))


def test_objects_without_identifier_or_version_cannot_be_told_apart() -> None:
    with pytest.raises(Bdot10kValidationError, match="bez identyfikatora"):
        select_extent([_unit("A"), _unit(None, EXCLAVE_B)], MAPPING, "2402")
    with pytest.raises(Bdot10kValidationError, match="nieczytelnych wersjach"):
        select_extent([_unit("A", wersja=None), _unit("B", EXCLAVE_B)], MAPPING, "2402")
    with pytest.raises(Bdot10kValidationError, match="różne geometrie"):
        select_extent([_unit("A", wersja=None), _unit("A", EXCLAVE_B)], MAPPING, "2402")


def test_an_empty_part_is_never_silently_dropped() -> None:
    tools = ShapelyGeometryTools()
    empty = dump_wkb(box(0, 0, 0, 0))
    assert tools.merge_extent([dump_wkb(EXCLAVE_A), empty]).wkb is None


def test_touching_parts_are_merged_and_overlapping_parts_are_refused() -> None:
    tools = ShapelyGeometryTools()
    left, right, across = box(0, 0, 10, 10), box(10, 0, 20, 10), box(5, 0, 15, 10)

    merged = load_wkb(tools.merge_extent([dump_wkb(left), dump_wkb(right)]).wkb)
    refused = tools.merge_extent([dump_wkb(left), dump_wkb(across)])

    assert merged.geom_type == "MultiPolygon" and merged.area == 200.0
    assert refused.wkb is None and refused.reject_reason == REJECT_OVERLAPPING_EXTENT
