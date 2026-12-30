"""MP-06 (ADR-037): indeks offline aktów MPZP na zamrożonych tekstach ``mpzp_live`` — bez sieci i bez modelu.

Zadanie wsadowe (idempotencja, unieważnienie po zmianie skrótu i po nowym akcie zmieniającym, reaktywacja), odczyt w analizie
(ta sama wartość co w torze w żądaniu, ``index_ref`` przy każdej wartości, polityka publikacji), kolejka indeksowania, kolejka
przeglądu i pomiar czasu sekcji MPZP z indeksu (kryterium p95 < 2 s).
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.db.session import SessionLocal
from app.modules.planning.api import mpzp_index_cli
from app.modules.planning.domain.mpzp_index import ActIndexSpec, AmendingDocument
from app.modules.planning.infrastructure.mpzp_index_repository import PostgresMpzpIndexRepository
from app.schemas.source import SourceMetadata
from app.services import analysis_orchestrator as orchestrator
from app.services import mpzp_index
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_zones import map_parser_zone_to_analyze_response
from tests.mpzp_index_support import FrozenSource, frozen_extraction

pytestmark = pytest.mark.integration

CZARNY_BOR = "czarny_bor_lxxxi_420_2024"
LEGNICA = "legnica_xxiv_220_16"
PARCEL = "126105_9.0001.1"
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


class CountingParser:
    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        return await parse_mpzp_document(*args, **kwargs)


@pytest.fixture()
def db() -> Iterator[Session]:
    prefix = f"mp06-{uuid.uuid4().hex[:8]}"
    with SessionLocal() as session:
        session.info["prefix"] = prefix
        yield session
        session.rollback()
        session.execute(text("DELETE FROM mpzp_index_acts WHERE act_key LIKE :p"), {"p": f"{prefix}%"})
        session.execute(text("DELETE FROM mpzp_index_queue WHERE act_key LIKE :p"), {"p": f"{prefix}%"})
        session.commit()


def make_spec(db: Session, slug: str, **overrides: Any) -> ActIndexSpec:
    arguments: dict[str, Any] = dict(
        act_key=f"{db.info['prefix']}-{slug}", document_url=f"https://frozen.test/{slug}.pdf", teryt="1261059", title=slug
    )
    arguments.update(overrides)
    return ActIndexSpec(**arguments)


def run_index(db: Session, source: FrozenSource, spec: ActIndexSpec, parser: Any = None, **kwargs: Any) -> mpzp_index.IndexOutcome:
    async def go() -> mpzp_index.IndexOutcome:
        return await mpzp_index.index_act(db, spec, fetcher=source.fetch, parser=parser or parse_mpzp_document, now=NOW, **kwargs)

    with frozen_extraction():
        return asyncio.run(go())


def versions(db: Session, act_key: str) -> list[tuple[int, str, str | None]]:
    rows = db.execute(
        text(
            "SELECT v.id, v.status, v.invalidation_reason FROM mpzp_index_versions v JOIN mpzp_index_acts a ON a.id = v.act_id "
            "WHERE a.act_key = :k ORDER BY v.id"
        ),
        {"k": act_key},
    ).all()
    return [(row[0], row[1], row[2]) for row in rows]


def edit_legnica_intensity(pages: list[str]) -> list[str]:
    edited = [page.replace("0,40 – 1,25", "0,40 – 1,40", 1) for page in pages]
    assert edited != pages, "fixture przestał zawierać zapis do zmiany"
    return edited


def zone_values(zones: Any, symbol: str, name: str) -> list[float | str | None]:
    zone = next(item for item in zones if item.zone_symbol == symbol)
    return [parameter.normalized_value for parameter in zone.parameters if parameter.name == name]


# --- zadanie wsadowe ------------------------------------------------------------------------------------------------


def test_indexing_an_act_stores_all_zones_values_evidence_and_review_status(db: Session) -> None:
    source = FrozenSource()
    spec = make_spec(db, LEGNICA)
    source.register(spec.document_url, LEGNICA)
    outcome = run_index(db, source, spec)
    assert outcome.action == "new_act" and outcome.zones >= 4 and outcome.values >= 20
    repo = PostgresMpzpIndexRepository(db)
    version = repo.active_version(spec.act_key)
    assert version is not None and version.status == "active"
    assert version.parser_mode == "v3" and len(version.document_sha256) == 64
    zones = {zone.zone_symbol: zone for zone in repo.zones(version.id)}
    assert {"1MW", "1MN", "1E"} <= set(zones)
    height = next(item for item in zones["1MW"].values if item.parameter_name == "max_intensity")
    assert height.payload["normalized_value"] == 1.25 and height.review_status == "auto"
    assert height.payload["page_number"] == 6 and height.payload["source_text"]
    assert height.payload["char_start"] is not None  # dowód: zakres znaków (tryb blokowy)
    # migawka kontraktu stanu parametrów (ADR-035) zapisana przy strefie
    assert any(item["parameter"] == "max_intensity" and item["status"] == "stated" for item in zones["1MW"].parameter_statuses or [])
    assert db.execute(text("SELECT last_checked_at FROM mpzp_index_acts WHERE act_key = :k"), {"k": spec.act_key}).scalar() == NOW


def test_contested_values_land_in_the_review_queue_with_their_reasons(db: Session) -> None:
    source = FrozenSource()
    spec = make_spec(db, CZARNY_BOR)
    source.register(spec.document_url, CZARNY_BOR)
    run_index(db, source, spec)
    repo = PostgresMpzpIndexRepository(db)
    queue = [item for item in repo.review_queue(limit=200) if item.act_key == spec.act_key]
    # Dwie sprzeczne wartości maksimum i jedno minimum tuż pod progiem pewności 0,93376 (kara za symbole odkryte w dokumencie).
    assert sorted(item.parameter_name for item in queue) == ["roof_angle_max_deg", "roof_angle_max_deg", "roof_angle_min_deg"]
    assert all(("conflict" in item.review_flags) == (item.parameter_name == "roof_angle_max_deg") for item in queue)
    assert all(item.quote and item.page_number == 8 for item in queue)


def test_same_document_twice_creates_no_new_version_and_does_not_parse_again(db: Session) -> None:
    source, parser = FrozenSource(), CountingParser()
    spec = make_spec(db, LEGNICA)
    source.register(spec.document_url, LEGNICA)
    first = run_index(db, source, spec, parser)
    second = run_index(db, source, spec, parser)
    assert (first.action, second.action) == ("new_act", "unchanged")
    assert second.version_id == first.version_id and parser.calls == 1
    assert [status for _id, status, _reason in versions(db, spec.act_key)] == ["active"]


def test_changed_source_document_invalidates_the_version_and_the_new_value_is_served(db: Session) -> None:
    source = FrozenSource()
    spec = make_spec(db, LEGNICA)
    source.register(spec.document_url, LEGNICA)
    first = run_index(db, source, spec)
    source.register(spec.document_url, LEGNICA, edit=edit_legnica_intensity)  # zamrożona zmiana dokumentu
    second = run_index(db, source, spec)
    assert second.action == "new_version" and second.invalidated_reason == "document_changed"
    assert versions(db, spec.act_key) == [(first.version_id, "invalidated", "document_changed"), (second.version_id, "active", None)]
    read = mpzp_index.read_indexed_act(db, spec.act_key)
    assert read is not None and read.info.version.id == second.version_id
    assert zone_values(read.parsed.zones, "1MW", "max_intensity") == [1.4]


def test_new_amending_document_invalidates_even_when_the_text_is_the_same(db: Session) -> None:
    source = FrozenSource()
    spec = make_spec(db, LEGNICA)
    source.register(spec.document_url, LEGNICA)
    first = run_index(db, source, spec)
    amended = make_spec(db, LEGNICA, amending_documents=(AmendingDocument("LX/12/2026", None),))
    second = run_index(db, source, amended)
    assert second.action == "new_version" and second.invalidated_reason == "amendment_added"
    assert versions(db, spec.act_key) == [(first.version_id, "invalidated", "amendment_added"), (second.version_id, "active", None)]


def test_document_returning_to_a_known_text_reactivates_that_version_with_its_reviews(db: Session) -> None:
    source = FrozenSource()
    spec = make_spec(db, LEGNICA)
    source.register(spec.document_url, LEGNICA)
    first = run_index(db, source, spec)
    repo = PostgresMpzpIndexRepository(db)
    value = repo.zones(first.version_id or 0)[0].values[0]
    mpzp_index.review_value(db, value.id, action="approve", actor="tester", reason="zgodne z cytatem")
    source.register(spec.document_url, LEGNICA, edit=edit_legnica_intensity)
    run_index(db, source, spec)
    source.register(spec.document_url, LEGNICA)
    back = run_index(db, source, spec)
    assert back.action == "reactivated" and back.version_id == first.version_id
    reactivated = repo.zones(first.version_id or 0)[0].values[0]
    assert reactivated.review_status == "reviewed" and reactivated.reviewed_by == "tester"
    assert [status for _id, status, _r in versions(db, spec.act_key)] == ["active", "invalidated"]


def test_fetch_failure_changes_nothing_and_reports_the_error(db: Session) -> None:
    source = FrozenSource()
    spec = make_spec(db, LEGNICA)
    outcome = run_index(db, source, spec)  # adres nieznany źródłu
    assert outcome.action == "failed" and outcome.error == "fetch:MpzpDocumentFetchError"
    assert versions(db, spec.act_key) == []


def test_recheck_finds_only_stale_acts_and_detects_the_change(db: Session) -> None:
    source = FrozenSource()
    spec = make_spec(db, LEGNICA)
    source.register(spec.document_url, LEGNICA)
    run_index(db, source, spec)
    fresh = asyncio.run(mpzp_index.recheck_due(db, older_than_hours=24, fetcher=source.fetch, now=NOW + timedelta(hours=1)))
    assert [item for item in fresh if item.act_key == spec.act_key] == []
    source.register(spec.document_url, LEGNICA, edit=edit_legnica_intensity)
    with frozen_extraction():
        stale = asyncio.run(mpzp_index.recheck_due(db, older_than_hours=24, fetcher=source.fetch, now=NOW + timedelta(hours=25)))
    mine = [item for item in stale if item.act_key == spec.act_key]
    assert len(mine) == 1 and mine[0].action == "new_version" and mine[0].invalidated_reason == "document_changed"


# --- odczyt w analizie ----------------------------------------------------------------------------------------------


@pytest.fixture()
def orchestrator_offline(monkeypatch: pytest.MonkeyPatch) -> FrozenSource:
    source = FrozenSource()
    monkeypatch.setattr(settings, "mpzp_parser_mode", "v3")
    monkeypatch.setattr(settings, "mpzp_index_enabled", False)
    monkeypatch.setattr(orchestrator, "fetch_mpzp_document", source.fetch)
    monkeypatch.setattr(orchestrator, "persist_parser_audit", lambda *args, **kwargs: None)
    monkeypatch.setattr(orchestrator, "build_ocr_provider", lambda: None)
    return source


def parse_in_analysis(db: Session, spec: ActIndexSpec, symbols: list[str]) -> Any:
    async def go() -> Any:
        return await orchestrator._parse_document_with_audit(
            spec.document_url, symbols, planning_act_identifier=spec.act_key, act_version=None, parcel_identifier=PARCEL, db=db
        )

    with frozen_extraction():
        return asyncio.run(go())


def api_zones(parsed: Any, evidence: Any) -> list[Any]:
    source = SourceMetadata(source_name="MPZP_BIP", source_url="https://x", confidence=0.9, manual_review_required=False)
    zones = []
    context = orchestrator.parse_context(parsed.warnings)
    for parser_zone in parsed.zones:
        mapped, _skipped = map_parser_zone_to_analyze_response(parser_zone, 500.0, source, evidence=evidence)
        zones.append(orchestrator._attach_zone_contract(mapped, parser_zone, context.for_zone(parser_zone.zone_symbol), evidence))
    return zones


def comparable(zone: Any) -> dict[str, Any]:
    """Wartości strefy bez pochodzenia (``index_ref``) i bez liczbowej pewności — to, co musi być identyczne w obu torach.

    Liczbowa ``confidence`` może się różnić: indeks odkrywa symbole stref w dokumencie, a kalibracja nakłada na symbole odkryte
    (niepodane) niewielką karę. Pasmo (``confidence_band``) porównuje osobno ``band_differences``."""
    return {
        "flat": zone.model_dump(
            include={"zone_symbol", "max_building_height_m", "max_floors", "min_biologically_active_pct", "max_floor_area_ratio",
                     "min_floor_area_ratio", "max_building_coverage_pct", "primary_use", "supplementary_use"}
        ),
        "parameters": [
            (p.name, p.normalized_value, p.unit, p.raw_value, p.evidence_text, p.page_number, p.value_kind)
            for p in zone.parameters
        ],
        "statuses": [
            (s.parameter, s.status, s.reason_code, [(v.value, v.unit, v.quote, v.page_number, v.value_kind, v.scope_kind) for v in s.values])
            for s in zone.parameter_statuses or []
        ],
        "provisions": [(p.kind, p.text, p.quote, p.page_number) for p in zone.descriptive_provisions or []],
    }


def band_differences(request_zones: list[Any], index_zones: list[Any]) -> list[tuple[Any, ...]]:
    """Wartości, których pasmo pewności różni się między torami: (strefa, parametr, wartość, pasmo w żądaniu, pasmo z indeksu)."""
    return [
        (want.zone_symbol, a.name, a.normalized_value, a.confidence_band, b.confidence_band)
        for want, got in zip(request_zones, index_zones, strict=True)
        for a, b in zip(want.parameters, got.parameters, strict=True)
        if a.confidence_band != b.confidence_band
    ]


# Jedyna wartość, którą kara za symbol odkryty w dokumencie przenosi pod próg pasma „high”: indeks jest tu ostrożniejszy niż żądanie.
KNOWN_BAND_DIFFERENCES: dict[str, list[tuple[Any, ...]]] = {
    LEGNICA: [],
    CZARNY_BOR: [("1MN", "roof_angle_min_deg", 35.0, "high", "low")],
}


@pytest.mark.parametrize("slug", [LEGNICA, CZARNY_BOR])
def test_section_from_the_index_has_the_same_values_as_the_request_path(
    db: Session, orchestrator_offline: FrozenSource, monkeypatch: pytest.MonkeyPatch, slug: str
) -> None:
    spec = make_spec(db, slug)
    orchestrator_offline.register(spec.document_url, slug)
    run_index(db, orchestrator_offline, spec)
    read = mpzp_index.read_indexed_act(db, spec.act_key)
    assert read is not None
    symbols = [zone.zone_symbol for zone in read.parsed.zones]

    request_parsed, _src, request_evidence, _warnings = parse_in_analysis(db, spec, symbols)  # indeks wyłączony
    monkeypatch.setattr(settings, "mpzp_index_enabled", True)
    parser = CountingParser()
    orchestrator_offline.fetches.clear()
    index_parsed, index_source, index_evidence, index_warnings = parse_in_analysis(db, spec, symbols)
    assert orchestrator_offline.fetches == []  # z indeksu: bez pobierania dokumentu
    assert index_evidence.index_info is not None and parser.calls == 0
    assert [w.code for w in index_warnings] == ["MPZP_INDEX_SERVED"]
    assert index_source.artifact_sha256 == read.info.version.document_sha256

    from_request = [comparable(zone) for zone in api_zones(request_parsed, request_evidence)]
    from_index = api_zones(index_parsed, index_evidence)
    got = [comparable(zone) for zone in from_index]
    for want_zone, got_zone in zip(from_request, got):
        for part in want_zone:
            assert got_zone[part] == want_zone[part], (want_zone["flat"]["zone_symbol"], part)
    assert got == from_request
    assert band_differences(api_zones(request_parsed, request_evidence), from_index) == KNOWN_BAND_DIFFERENCES[slug]
    assert any(zone["parameters"] for zone in from_request)

    # każda wartość z indeksu ma wersję aktu, datę odczytu i status przeglądu (kryterium MP-06)
    version_id = read.info.version.id
    for zone in from_index:
        for parameter in zone.parameters:
            assert parameter.index_ref is not None and parameter.index_ref.version_id == version_id
            assert parameter.index_ref.read_at == NOW and parameter.index_ref.review_status in {"auto", "needs_review"}
            assert parameter.index_ref.review_label
        for status in zone.parameter_statuses or []:
            assert all(v.index_ref is not None and v.index_ref.version_id == version_id for v in status.values)
        assert all(p.index_ref is not None for p in zone.descriptive_provisions or [])
    # tor w żądaniu nie niesie pochodzenia z indeksu i nie dokłada pola do JSON parametru
    assert all(p.index_ref is None for zone in api_zones(request_parsed, request_evidence) for p in zone.parameters)
    assert "index_ref" not in api_zones(request_parsed, request_evidence)[0].parameters[0].model_dump(mode="json")


def test_act_outside_the_index_uses_the_request_path_and_joins_the_queue(
    db: Session, orchestrator_offline: FrozenSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "mpzp_index_enabled", True)
    spec = make_spec(db, LEGNICA)
    orchestrator_offline.register(spec.document_url, LEGNICA)
    parsed, _source, evidence, warnings = parse_in_analysis(db, spec, ["1MW"])
    assert parsed is not None and evidence.index_info is None
    assert "MPZP_INDEX_SERVED" not in [w.code for w in warnings]
    assert orchestrator_offline.fetches == [spec.document_url]  # dotychczasowy tor: pobranie w żądaniu
    assert zone_values(parsed.zones, "1MW", "max_intensity") == [1.25]
    parse_in_analysis(db, spec, ["1MW"])
    rows = db.execute(
        text("SELECT reason, request_count, state, teryt FROM mpzp_index_queue WHERE act_key = :k"), {"k": spec.act_key}
    ).all()
    assert [tuple(row) for row in rows] == [("not_in_index", 2, "pending", "1261059")]


def test_symbol_unknown_to_the_index_is_a_miss_not_a_claim_of_absence(
    db: Session, orchestrator_offline: FrozenSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = make_spec(db, LEGNICA)
    orchestrator_offline.register(spec.document_url, LEGNICA)
    run_index(db, orchestrator_offline, spec)
    monkeypatch.setattr(settings, "mpzp_index_enabled", True)
    orchestrator_offline.fetches.clear()
    _parsed, _src, evidence, _warnings = parse_in_analysis(db, spec, ["1MW", "99XX"])
    assert evidence.index_info is None and orchestrator_offline.fetches == [spec.document_url]
    reason = db.execute(text("SELECT reason FROM mpzp_index_queue WHERE act_key = :k AND state = 'pending'"), {"k": spec.act_key}).scalar()
    assert reason == "symbol_not_in_index"


def test_invalidated_act_is_not_served_and_is_queued_as_invalidated(
    db: Session, orchestrator_offline: FrozenSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = make_spec(db, LEGNICA)
    orchestrator_offline.register(spec.document_url, LEGNICA)
    run_index(db, orchestrator_offline, spec)
    PostgresMpzpIndexRepository(db).invalidate_active(PostgresMpzpIndexRepository(db).get_act(spec.act_key).id, "document_changed", NOW)  # type: ignore[union-attr]
    monkeypatch.setattr(settings, "mpzp_index_enabled", True)
    _parsed, _src, evidence, _warnings = parse_in_analysis(db, spec, ["1MW"])
    assert evidence.index_info is None
    reason = db.execute(text("SELECT reason FROM mpzp_index_queue WHERE act_key = :k AND state = 'pending'"), {"k": spec.act_key}).scalar()
    assert reason == "invalidated"


def test_index_failure_never_breaks_the_analysis(
    db: Session, orchestrator_offline: FrozenSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "mpzp_index_enabled", True)
    spec = make_spec(db, LEGNICA)
    orchestrator_offline.register(spec.document_url, LEGNICA)

    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("baza niedostępna")

    monkeypatch.setattr(orchestrator, "serve_or_enqueue", broken)
    parsed, _src, evidence, _warnings = parse_in_analysis(db, spec, ["1MW"])
    assert parsed is not None and evidence.index_info is None


# --- przegląd i polityka publikacji ----------------------------------------------------------------------------------


def test_review_decisions_change_what_the_analysis_serves_and_are_logged(db: Session) -> None:
    source = FrozenSource()
    spec = make_spec(db, CZARNY_BOR)
    source.register(spec.document_url, CZARNY_BOR)
    run_index(db, source, spec)
    repo = PostgresMpzpIndexRepository(db)
    queue = [item for item in repo.review_queue(limit=200) if item.act_key == spec.act_key]
    first, second = sorted((item for item in queue if "conflict" in item.review_flags), key=lambda item: item.value_id)
    before = mpzp_index.read_indexed_act(db, spec.act_key)
    assert before is not None and zone_values(before.parsed.zones, "1MN", "roof_angle_max_deg") == [35.0, 45.0]

    mpzp_index.review_value(db, first.value_id, action="correct", actor="anna", reason="OCR: źle odczytano", correction={"normalized_value": 40, "unit": "deg"})
    mpzp_index.review_value(db, second.value_id, action="reject", actor="anna", reason="cudza sekcja")
    after = mpzp_index.read_indexed_act(db, spec.act_key)
    assert after is not None
    zone = next(item for item in after.parsed.zones if item.zone_symbol == "1MN")
    values = [p.normalized_value for p in zone.parameters if p.name == "roof_angle_max_deg"]
    assert values == [40.0]  # popraw: nowa wartość z zachowanym dowodem; odrzucona nie jest serwowana
    corrected = next(p for p in zone.parameters if p.name == "roof_angle_max_deg")
    assert corrected.source_text and corrected.page_number == 8 and corrected.manual_review_required is False
    ref = after.info.refs[("roof_angle_max_deg", "40.0", corrected.raw_value or "", 8, corrected.source_text or "")][0]
    assert ref.review_status == "reviewed" and ref.review_label == "przeglądnięte"
    events = repo.review_events(first.value_id)
    assert [(e["actor"], e["action"], e["from_status"], e["to_status"], e["reason"]) for e in events] == [
        ("anna", "correct", "needs_review", "reviewed", "OCR: źle odczytano")
    ]
    assert all(item.value_id not in {first.value_id, second.value_id} for item in repo.review_queue(limit=200))
    with pytest.raises(mpzp_index.ReviewError):
        mpzp_index.review_value(db, first.value_id, action="approve", actor="anna", reason="")
    with pytest.raises(mpzp_index.ReviewTargetError):
        mpzp_index.review_value(db, 0, action="approve", actor="anna", reason="brak takiej wartości")


def test_publication_policy_can_hide_values_that_still_need_review(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    source = FrozenSource()
    spec = make_spec(db, CZARNY_BOR)
    source.register(spec.document_url, CZARNY_BOR)
    run_index(db, source, spec)
    shown = mpzp_index.read_indexed_act(db, spec.act_key)
    assert shown is not None and shown.info.needs_review_served == 3 and shown.source.manual_review_required
    monkeypatch.setattr(settings, "mpzp_index_show_needs_review", False)
    hidden = mpzp_index.read_indexed_act(db, spec.act_key)
    assert hidden is not None and hidden.info.hidden_values == 3 and hidden.info.needs_review_served == 0
    assert zone_values(hidden.parsed.zones, "1MN", "roof_angle_max_deg") == []
    assert zone_values(hidden.parsed.zones, "1MN", "roof_angle_min_deg") == []
    assert zone_values(hidden.parsed.zones, "1MN", "min_plot_area_m2") == [1200.0]


def test_review_of_an_invalidated_version_is_refused(db: Session) -> None:
    source = FrozenSource()
    spec = make_spec(db, LEGNICA)
    source.register(spec.document_url, LEGNICA)
    first = run_index(db, source, spec)
    value = PostgresMpzpIndexRepository(db).zones(first.version_id or 0)[0].values[0]
    source.register(spec.document_url, LEGNICA, edit=edit_legnica_intensity)
    run_index(db, source, spec)
    with pytest.raises(mpzp_index.ReviewTargetError, match="nie jest już aktywna"):
        mpzp_index.review_value(db, value.id, action="approve", actor="anna", reason="stara wersja")


# --- CLI -------------------------------------------------------------------------------------------------------------


def test_cli_indexes_lists_and_reviews(db: Session, capsys: pytest.CaptureFixture[str]) -> None:
    source = FrozenSource()
    spec = make_spec(db, CZARNY_BOR)
    source.register(spec.document_url, CZARNY_BOR)
    with frozen_extraction():
        code, payload = mpzp_index_cli.run(
            ["index", "--act-key", spec.act_key, "--url", spec.document_url, "--teryt", "1261059", "--no-ocr"],
            session_factory=SessionLocal,
            fetcher=source.fetch,
        )
    assert code == 0 and payload["results"][0]["action"] == "new_act" and payload["failed"] == 0
    code, listing = mpzp_index_cli.run(["review-list", "--teryt-prefix", "1261059", "--limit", "200"], session_factory=SessionLocal)
    entries = [item for item in listing["entries"] if item["act_key"] == spec.act_key]
    assert code == 0 and len(entries) == 3
    code, decision = mpzp_index_cli.run(
        ["review", "approve", str(entries[0]["value_id"]), "--actor", "anna", "--reason", "zgodne z cytatem"], session_factory=SessionLocal
    )
    assert code == 0 and decision["to_status"] == "reviewed"
    code, refused = mpzp_index_cli.run(
        ["review", "approve", str(entries[0]["value_id"]), "--actor", "anna", "--reason", "x"], session_factory=SessionLocal
    )
    assert code == 1 and "uzasadnienia" in refused["error"]
    code, stats = mpzp_index_cli.run(["stats"], session_factory=SessionLocal)
    assert code == 0 and stats["review_counts"]["reviewed"] >= 1


# --- pomiar czasu sekcji z indeksu -----------------------------------------------------------------------------------


def test_index_section_latency_p95_is_below_two_seconds(db: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Kryterium MP-06: p95 czasu sekcji MPZP dla aktów w indeksie < 2 s (zamrożone dane, baza lokalna w kontenerze).

    Sekcja = ścieżka odczytu analizy: ``_parse_document_with_audit`` z indeksu (odtworzenie wyniku parsera) + mapowanie stref
    na API z kontraktem stanu i ``index_ref``. Pomiar obejmuje 8 aktów korpusu (z Krakowem: 99 stron, 6 stref).
    """
    source = FrozenSource()
    slugs = [
        "krakow_stare_miasto_xii_131_11", "krakow_kleparz_liii_1464_21", "krakow_bienczyce_lxx_1007_13", "gora_kalwaria_iv_30_2024",
        "pisz_xxi_232_20", LEGNICA, CZARNY_BOR, "ruciane_nida_lxxiv_686_2023",
    ]
    specs = []
    for slug in slugs:
        spec = make_spec(db, slug)
        source.register(spec.document_url, slug)
        outcome = run_index(db, source, spec)
        assert outcome.action == "new_act" and outcome.zones >= 1, slug
        specs.append(spec)
    monkeypatch.setattr(settings, "mpzp_index_enabled", True)
    monkeypatch.setattr(orchestrator, "fetch_mpzp_document", source.fetch)
    samples: list[float] = []
    for _round in range(15):
        for spec in specs:
            read = mpzp_index.read_indexed_act(db, spec.act_key)
            assert read is not None
            symbols = [zone.zone_symbol for zone in read.parsed.zones][:3]
            started = time.perf_counter()
            parsed, _src, evidence, _warnings = parse_in_analysis(db, spec, symbols)
            zones = api_zones(parsed, evidence)
            samples.append(time.perf_counter() - started)
            assert evidence.index_info is not None and zones
    samples.sort()
    p95 = samples[int(0.95 * len(samples)) - 1]
    with capsys.disabled():
        print(f"\nMP-06 latency: n={len(samples)} p50={samples[len(samples) // 2] * 1000:.0f} ms p95={p95 * 1000:.0f} ms max={samples[-1] * 1000:.0f} ms")
    assert p95 < 2.0
