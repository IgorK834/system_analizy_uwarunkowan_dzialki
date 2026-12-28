"""Stronicowanie obciętej odpowiedzi PIG-PIB: syntetyczna usługa (zmyślone obiekty i współrzędne), bez surowych odpowiedzi źródła."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Callable

import pytest

from app.core.data_sources import get_catalog
from app.core.settings import settings
from app.modules.analysis import composition
from app.modules.analysis.application.geology import analyze_geology
from app.modules.analysis.infrastructure import geology
from app.modules.analysis.infrastructure.arcgis_paging import PagedResponse, PagingError, PagingLimits, query_all
from app.modules.analysis.infrastructure.geology import GeologyRestSource
from app.modules.imports.composition import OgcTransportError
from app.shared.provenance import Provenance

PARCEL = "POLYGON((1000 1000,1020 1000,1020 1020,1000 1020,1000 1000))"
RADIUS = 200.0
BOREHOLES = "geology_cbdg"


def _borehole(oid: int) -> dict[str, Any]:
    return {
        "attributes": {"OBJECTID": oid, "ID_CBDG": 9000 + oid, "NAZWA": f"Otwór {oid}", "GLEBOKOSC": 10.0},
        "geometry": {"x": 1030.0 + oid, "y": 1010.0},
    }


@dataclass
class _Http:
    content: bytes
    source: Provenance


class FakeArcGis:
    """Usługa z limitem ``page_size`` rekordów; ``tamper`` psuje odpowiedź strony o danym przesunięciu."""

    def __init__(
        self, count: int, *, page_size: int = 3, reverse_unordered: bool = False,
        tamper: Callable[[int, list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
        fail_offset: int | None = None,
    ) -> None:
        self.features = [_borehole(oid) for oid in range(1, count + 1)]
        self.page_size = page_size
        self.reverse_unordered = reverse_unordered
        self.tamper = tamper
        self.fail_offset = fail_offset
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.page_hashes: list[str] = []
        self.hashes: list[str] = []

    def fetch_resource(self, url: str, *, params: dict[str, str] | None = None, operation: str = "HTTP", **_: object) -> _Http:
        role, params = operation.rsplit(":", 1)[-1], dict(params or {})
        self.calls.append((role, params))
        if role != BOREHOLES:
            payload: dict[str, Any] = {"features": []}
        elif "returnIdsOnly" in params:
            payload = {"objectIdFieldName": "OBJECTID", "objectIds": [f["attributes"]["OBJECTID"] for f in reversed(self.features)]}
        else:
            offset = int(params.get("resultOffset", 0))
            if offset == self.fail_offset and "resultOffset" in params:
                raise OgcTransportError("HTTP 503", source=Provenance(source_id="pig_geology_rest"))
            ordered = list(self.features)
            if "orderByFields" not in params and self.reverse_unordered:
                ordered.reverse()
            batch = ordered[offset : offset + self.page_size]
            if self.tamper is not None and "resultOffset" in params:
                batch = self.tamper(offset, batch)
            payload = {"features": batch}
            if offset + self.page_size < len(ordered):
                payload["exceededTransferLimit"] = True
        content = json.dumps(payload).encode()
        digest = hashlib.sha256(content).hexdigest()
        self.hashes.append(digest)
        if "resultOffset" in params:
            self.page_hashes.append(digest)
        return _Http(content, Provenance(source_id="pig_geology_rest", content_hash=digest))


def _run(fake: FakeArcGis, limits: PagingLimits | None = None):  # type: ignore[no-untyped-def]
    source = GeologyRestSource(get_catalog().get("pig_geology_rest"), fake, limits)  # type: ignore[arg-type]
    return analyze_geology(source, PARCEL, radius_m=RADIUS, candidate_limit=100)


def _joined(hashes: list[str]) -> str:
    return hashlib.sha256("|".join(sorted(hashes)).encode()).hexdigest()


def _assert_incomplete(outcome: Any, reason: str) -> None:
    assert outcome.status == "unavailable" and outcome.objects_status == "unavailable"
    assert outcome.objects_reason == reason
    assert outcome.objects == () and outcome.objects_summary is None


def test_single_page_keeps_requests_and_hash() -> None:
    fake = FakeArcGis(3)
    outcome = _run(fake)
    assert len(outcome.objects) == 3 and outcome.request_count == 3 == len(fake.calls)
    assert all(not {"orderByFields", "resultOffset", "returnIdsOnly"} & params.keys() for _, params in fake.calls)
    assert outcome.artifact_sha256 == _joined(fake.hashes)


def test_several_pages_are_complete_and_hash_covers_ordered_pages_only() -> None:
    fake = FakeArcGis(8)
    outcome = _run(fake)
    assert outcome.objects_status == "available"
    assert [item.obj.object_id for item in outcome.objects] == [str(9000 + oid) for oid in range(1, 9)]
    pages = [params for _, params in fake.calls if "resultOffset" in params]
    assert [(p["orderByFields"], p["resultOffset"], p["resultRecordCount"]) for p in pages] == [
        ("OBJECTID", "0", "3"), ("OBJECTID", "3", "3"), ("OBJECTID", "6", "3"),
    ]
    assert outcome.request_count == 7 == len(fake.calls)  # warunki, CBDH, pierwsza odpowiedź CBDG, identyfikatory, 3 strony
    part = hashlib.sha256("\n".join(fake.page_hashes).encode()).hexdigest()
    assert outcome.artifact_sha256 == _joined([fake.hashes[0], fake.hashes[1], part])
    # Inna kolejność nieuporządkowanej pierwszej odpowiedzi nie zmienia skrótu; zmiana obiektu na ostatniej stronie zmienia.
    assert _run(FakeArcGis(8, reverse_unordered=True)).artifact_sha256 == outcome.artifact_sha256

    def rename(offset: int, batch: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{**f, "attributes": {**f["attributes"], "NAZWA": "inna"}} for f in batch] if offset == 6 else batch

    assert _run(FakeArcGis(8, tamper=rename)).artifact_sha256 != outcome.artifact_sha256


@pytest.mark.parametrize(
    "tamper",
    [
        pytest.param(lambda offset, batch: [_borehole(3), *batch[1:]] if offset == 3 else batch, id="powtorzenie-miedzy-stronami"),
        pytest.param(lambda offset, batch: batch[1:] if offset == 3 else batch, id="luka-na-stronie"),
        pytest.param(lambda offset, batch: batch[:-1] if offset == 6 else batch, id="luka-na-koncu"),
        pytest.param(lambda offset, batch: [] if offset == 3 else batch, id="pusta-strona"),
        pytest.param(lambda offset, batch: [*batch, _borehole(99)] if offset == 6 else batch, id="obiekt-spoza-listy"),
    ],
)
def test_pages_not_matching_id_list_fail_the_part(tamper: Callable[[int, list[dict[str, Any]]], list[dict[str, Any]]]) -> None:
    _assert_incomplete(_run(FakeArcGis(8, tamper=tamper)), "GEOLOGY_PAGING_INCONSISTENT")


def test_error_on_second_page_fails_the_part_and_keeps_other_parts() -> None:
    fake = FakeArcGis(8, fail_offset=3)
    outcome = _run(fake)
    _assert_incomplete(outcome, "GEOLOGY_SERVICE_ERROR")
    assert outcome.conditions_status == "no_coverage" and outcome.request_count == len(fake.calls)


@pytest.mark.parametrize(
    "limits",
    [
        pytest.param(PagingLimits(max_pages=2), id="strony"),
        pytest.param(PagingLimits(max_records=7), id="rekordy"),
        pytest.param(PagingLimits(max_total_bytes=600), id="bajty"),
    ],
)
def test_exceeded_limit_is_incomplete_with_reason(limits: PagingLimits) -> None:
    _assert_incomplete(_run(FakeArcGis(8), limits), "GEOLOGY_PAGING_LIMIT_EXCEEDED")


def test_total_time_limit_stops_between_pages_and_shortens_request_timeout() -> None:
    clock = [0.0]
    timeouts: list[float | None] = []

    def fetch(params: dict[str, str], timeout: float | None) -> PagedResponse:
        timeouts.append(timeout)
        clock[0] += 4.0
        if "returnIdsOnly" in params:
            return PagedResponse({"objectIds": [1, 2, 3, 4]}, "a", 1)
        offset = int(params.get("resultOffset", 0))
        batch = [{"attributes": {"OBJECTID": offset + 1}}]
        return PagedResponse({"features": batch, "exceededTransferLimit": True}, "a", 1)

    with pytest.raises(PagingError) as error:
        query_all(fetch, {}, order_by="OBJECTID", limits=PagingLimits(total_timeout_seconds=10.0, request_timeout_seconds=5.0),
                  monotonic=lambda: clock[0])
    assert error.value.kind == "limit" and timeouts == [None, 5.0, 2.0]


def test_layer_without_paging_keeps_truncated_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(geology._ORDER_BY, BOREHOLES, None)
    fake = FakeArcGis(8)
    _assert_incomplete(_run(fake), "GEOLOGY_RESPONSE_TRUNCATED")
    assert len(fake.calls) == 3


def test_composition_passes_configured_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "geology_max_records", 7)
    outcome = composition.analyze_geology_context_section(PARCEL, client=FakeArcGis(8))  # type: ignore[arg-type]
    _assert_incomplete(outcome, "GEOLOGY_PAGING_LIMIT_EXCEEDED")
