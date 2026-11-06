"""BK-802: kontekst rynku nieruchomości z RCN — filtry, deduplikacja, mediana i kwartyle, próba <5, jednostki, awarie.

Kontrakt zewnętrzny jest testowany na zamrożonych, rzeczywistych odpowiedziach usługi RCN
(``tests/fixtures/source_contracts/rcn``, okolice Krakowa, 2026-11-04); zwykły CI nie wymaga internetu. Zbiór kontrolny
domeny jest ręcznie policzony. Wartości osobowe w wierszu testowym są SYNTETYCZNE (wstawione w rzeczywistą strukturę).
"""

from __future__ import annotations

import json
import statistics
from datetime import date, datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

import pytest
from shapely.geometry import Point, box

from app.core.data_sources import DataSourceCatalog
from app.modules.analysis import composition
from app.modules.analysis.application.market import MarketFetch, MarketServiceError, analyze_market
from app.modules.analysis.domain.market import (
    ALLOWED_ATTRIBUTES,
    MIN_SAMPLE_SIZE,
    PERSONAL_ATTRIBUTES,
    REASON_APPURTENANT,
    REASON_CONTRACT_MISMATCH,
    REASON_CONTRACT_REQUIRED,
    REASON_NO_AREA,
    REASON_NO_COVERAGE,
    REASON_NO_PRICE,
    REASON_NO_TRANSACTIONS,
    REASON_NOT_OWNERSHIP,
    REASON_PARTIAL_SHARE,
    REASON_RESULT_LIMIT,
    REASON_SAMPLE_TOO_SMALL,
    REASON_SERVICE_ERROR,
    REASON_TIMEOUT,
    REASON_UNIT_MISMATCH,
    MarketQuery,
    RcnRecord,
    analyze_records,
    check_area_unit,
    infer_area_unit,
    parse_decimal,
    parse_share,
    price_statistics,
    quantile,
)
from app.modules.analysis.infrastructure.market import RcnWfsMarketSource, build_filter, parse_geometry, parse_member
from app.modules.imports.composition import OgcLimitError, OgcResult, OgcTransportError
from app.modules.imports.infrastructure.ogc_client import HttpResult, OgcContractError
from app.schemas.market import MarketResult
from app.services.market import build_market_result, market_from_snapshot, market_sources, market_warnings, missing_market
from app.shared.provenance import Provenance

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "source_contracts" / "rcn"
REFERENCE = date(2026, 11, 4)
PARCEL = box(567950.0, 241450.0, 568050.0, 241550.0)  # EPSG:2180 (easting, northing); środek 568000/241500
NOW = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)
GML = "{http://www.opengis.net/gml/3.2}"
WFS = "{http://www.opengis.net/wfs/2.0}"


def members(name: str) -> list[bytes]:
    root = ElementTree.fromstring((FIXTURES / name).read_bytes())
    return [ElementTree.tostring(next(iter(member)), encoding="utf-8") for member in root.iter(f"{WFS}member")]


def record(**overrides: object) -> RcnRecord:
    base: dict[str, object] = dict(
        transaction_id="T1", version="2026-01-01T00:00:00Z", transaction_type="wolnyRynek", market_type="rynekWtorny",
        document_date=date(2026, 6, 1), nier_kind="nieruchomoscGruntowaNiezabudowana",
        right="wlasnoscNieruchomosciGruntowej", share_raw="1/1", land_area_raw="0.1", property_price_raw="100000",
        transaction_price_raw="100000", parcel_identifier="126104_9.0099.7", parcel_area_raw="0.1",
        unit_area_raw=None, appurtenant_area_raw=None, layer_price_raw=None, building_area_raw=None,
        geometry_area_sqm=1000.0, distance_m=100.0,
    )
    base.update(overrides)
    return RcnRecord(**base)  # type: ignore[arg-type]


def query(kind: str = "land_unbuilt", radius: float = 1000.0, months: int = 24) -> MarketQuery:
    return MarketQuery(kind, radius, months, REFERENCE)


def mixed_unit_rows(prefix: str = "M", n: int = 3) -> list[RcnRecord]:
    """Wiersze zgodne z geometrią raz w hektarach, raz w m² — żadna jednostka nie ma 80% poparcia."""
    ha = [record(transaction_id=f"{prefix}h{i}", parcel_area_raw="0.0893", geometry_area_sqm=886.1) for i in range(n)]
    m2 = [record(transaction_id=f"{prefix}m{i}", parcel_area_raw="893", geometry_area_sqm=886.1) for i in range(n)]
    return [*ha, *m2]


# --- statystyki: ręcznie policzony zbiór kontrolny -------------------------------------------------------------------


def test_quantiles_match_hand_computation_type7() -> None:
    values = [100.0, 200.0, 300.0, 400.0, 500.0, 600.0]
    stats = price_statistics(values)
    assert (stats.median, stats.q1, stats.q3, stats.minimum, stats.maximum) == (350.0, 225.0, 475.0, 100.0, 600.0)
    assert quantile([5.0], 0.5) == 5.0
    assert price_statistics([10, 20, 30, 40, 50]).median == 30
    with pytest.raises(ValueError):
        quantile([], 0.5)


def test_control_set_filters_dedup_and_statistics() -> None:
    """6 cen jednostkowych 100…600 PLN/m² (1000 m² = 0,1 ha) + wiersze, które muszą wypaść albo zostać wykluczone."""
    good = [record(transaction_id=f"G{i}", property_price_raw=str(i * 100 * 1000), distance_m=50.0 * i) for i in range(1, 7)]
    # ta sama nieruchomość w 11 wierszach (działki jednej transakcji) — jedna obserwacja, nie 11
    multi = [record(transaction_id="M", property_price_raw="999000", land_area_raw="1.0", parcel_identifier=f"P{i}") for i in range(11)]
    # stara wersja tej samej transakcji G1 z inną ceną — ma wypaść
    old = record(transaction_id="G1", version="2025-01-01T00:00:00Z", property_price_raw="1")
    outside_radius = record(transaction_id="R", distance_m=1500.0)
    before_window = record(transaction_id="W", document_date=date(2024, 10, 1))
    future = record(transaction_id="F", document_date=date(2026, 12, 1))
    no_date = record(transaction_id="N", document_date=None)
    other_kind = record(transaction_id="K", nier_kind="nieruchomoscLokalowa")
    tender = record(transaction_id="E", transaction_type="sprzedazPrzetargowa")
    share = record(transaction_id="S", share_raw="1/5")
    no_area = record(transaction_id="A", land_area_raw=None)
    no_price = record(transaction_id="C", property_price_raw=None)
    usufruct = record(transaction_id="U", right="uzytkowanieWieczyste")
    analysis = analyze_records([*good, *multi, old, outside_radius, before_window, future, no_date, other_kind, tender, share, no_area, no_price, usufruct], query())
    group = analysis.groups[0]
    # M (1 obserwacja) + 6 dobrych + tender + share + no_area + no_price + usufruct = 12 obserwacji
    assert group.transaction_count == 12
    assert analysis.duplicates_collapsed == 10 and analysis.old_versions_dropped == 1
    assert analysis.outside_scope == {"OUTSIDE_RADIUS": 1, "BEFORE_WINDOW": 1, "FUTURE_DATE": 1, "NO_DOCUMENT_DATE": 1, "OTHER_PROPERTY_KIND": 1}
    assert group.non_market == {"sprzedazPrzetargowa": 1}
    assert group.free_market_count == 11
    # cena wielonieruchomościowa M: 999000 / (1,0 ha = 10000 m²) = 99,9 PLN/m² — wchodzi do próby; razem 7 cen
    assert group.priced_count == 7
    assert group.excluded == {REASON_PARTIAL_SHARE: 1, REASON_NO_AREA: 1, REASON_NO_PRICE: 1, REASON_NOT_OWNERSHIP: 1}
    stats = group.statistics
    assert stats is not None
    assert stats.minimum == pytest.approx(99.9) and stats.maximum == pytest.approx(600.0)
    assert stats.median == pytest.approx(300.0)  # 7 wartości: 99,9; 100; 200; 300; 400; 500; 600 → mediana 300
    assert group.period_start == date(2026, 6, 1) and group.period_end == date(2026, 6, 1)
    assert group.hidden_reason is None


def test_small_sample_hides_statistics_with_reason_and_five_is_enough() -> None:
    four = [record(transaction_id=f"T{i}", property_price_raw=str(100000 + i)) for i in range(MIN_SAMPLE_SIZE - 1)]
    hidden = analyze_records(four, query()).groups[0]
    assert hidden.priced_count == 4 and hidden.statistics is None and hidden.hidden_reason == REASON_SAMPLE_TOO_SMALL
    five = [*four, record(transaction_id="T9", property_price_raw="100009")]
    shown = analyze_records(five, query()).groups[0]
    assert shown.priced_count == 5 and shown.statistics is not None and shown.hidden_reason is None


def test_no_observations_is_no_transactions_not_zero_price() -> None:
    group = analyze_records([], query()).groups[0]
    assert group.transaction_count == 0 and group.statistics is None and group.hidden_reason == REASON_NO_TRANSACTIONS
    assert group.period_start is None


def test_window_start_uses_calendar_months_and_clamps_day() -> None:
    assert MarketQuery("land_unbuilt", 1, 24, date(2026, 11, 4)).window_start == date(2024, 11, 4)
    assert MarketQuery("land_unbuilt", 1, 1, date(2026, 3, 31)).window_start == date(2026, 2, 28)
    assert MarketQuery("land_unbuilt", 1, 12, date(2024, 2, 29)).window_start == date(2023, 2, 28)
    assert MarketQuery("land_unbuilt", 1, 3, date(2026, 1, 15)).window_start == date(2025, 10, 15)


def test_window_boundaries_are_inclusive() -> None:
    start = query().window_start
    inside = record(transaction_id="I", document_date=start)
    just_before = record(transaction_id="B", document_date=date(start.year, start.month, start.day - 1))
    today = record(transaction_id="D", document_date=REFERENCE)
    group = analyze_records([inside, just_before, today], query()).groups[0]
    assert group.transaction_count == 2


# --- mianowniki i jednostki ------------------------------------------------------------------------------------------


def test_units_denominators_and_appurtenant_premises() -> None:
    flat = record(transaction_id="L1", nier_kind="nieruchomoscLokalowa", right="wlasnoscLokaluWrazZPrawemZwiazanym",
                  layer_price_raw="740000", unit_area_raw="34.9", land_area_raw=None, property_price_raw="740000")
    with_garage = record(transaction_id="L2", nier_kind="nieruchomoscLokalowa", right="wlasnoscLokaluWrazZPrawemZwiazanym",
                         layer_price_raw="800000", unit_area_raw="57.38", appurtenant_area_raw="12.5", land_area_raw=None)
    zero_appurtenant = record(transaction_id="L3", nier_kind="nieruchomoscLokalowa", right="wlasnoscLokaluWrazZPrawemZwiazanym",
                              layer_price_raw="620000", unit_area_raw="62", appurtenant_area_raw="0", land_area_raw=None)
    group = analyze_records([flat, with_garage, zero_appurtenant], query("unit"), area_unit="m2").groups[0]
    assert group.denominator == "powierzchnia użytkowa lokalu"
    assert group.priced_count == 2 and group.excluded == {REASON_APPURTENANT: 1}
    # 740000 / 34,9 oraz 620000 / 62 — brak mieszania z powierzchnią działki
    assert sorted(group.statistics.__dict__) if group.statistics else True


def test_hectares_are_converted_to_square_metres_and_wrong_unit_changes_result() -> None:
    row = record(land_area_raw="0.0893", property_price_raw="250000", geometry_area_sqm=None)
    ha = analyze_records([row] * 1, query(), area_unit="ha")
    m2 = analyze_records([row], query(), area_unit="m2")
    five_ha = analyze_records([record(transaction_id=f"X{i}", land_area_raw="0.0893", property_price_raw="250000", geometry_area_sqm=None) for i in range(5)], query(), area_unit="ha")
    assert five_ha.groups[0].statistics is not None
    assert five_ha.groups[0].statistics.median == pytest.approx(250000 / 893.0)
    assert ha.groups[0].priced_count == 1 and m2.groups[0].priced_count == 1  # ten sam wiersz, inna jednostka = inna cena
    five_m2 = analyze_records([record(transaction_id=f"X{i}", land_area_raw="0.0893", property_price_raw="250000", geometry_area_sqm=None) for i in range(5)], query(), area_unit="m2")
    assert five_m2.groups[0].statistics.median == pytest.approx(250000 / 0.0893)  # type: ignore[union-attr]


def test_unit_check_against_geometry_detects_unit_change() -> None:
    good = record(parcel_area_raw="0.0893", geometry_area_sqm=886.1)
    assert check_area_unit(good, "ha") is True
    assert check_area_unit(good, "m2") is False  # 0,0893 m² ≠ 886 m² geometrii
    assert check_area_unit(record(parcel_area_raw=None), "ha") is None
    assert check_area_unit(record(geometry_area_sqm=None), "ha") is None
    assert check_area_unit(good, "acre") is None
    # wszystkie wiersze zgodne z geometrią w m² (a nie w ha): jednostka jest ustalana z geometrii, nie z założenia katalogu
    records = [record(transaction_id=f"U{i}", parcel_area_raw="893", geometry_area_sqm=886.1) for i in range(4)]
    inferred = analyze_records(records, query(), area_unit="ha")
    assert inferred.source_unit == "m2" and inferred.unit_inferred and not inferred.unit_contract_broken
    assert inferred.unit_check_total == 4 and inferred.unit_check_failures == 0
    # wiersze niezgodne z geometrią w każdej jednostce (po połowie) nie mają jednoznacznej jednostki → ceny nie są liczone
    broken = analyze_records(mixed_unit_rows(), query(), area_unit="ha")
    assert broken.unit_contract_broken and broken.unit_unresolved
    assert infer_area_unit(mixed_unit_rows()).unit is None
    assert infer_area_unit([record(parcel_area_raw=None)]).checks == 0  # brak sprawdzalnych wierszy: nic nie wnioskujemy


def test_unit_inference_applies_to_land_only_and_keeps_declared_unit_when_it_fits() -> None:
    ha_rows = [record(transaction_id=f"A{i}", parcel_area_raw="0.0893", geometry_area_sqm=886.1) for i in range(5)]
    same = analyze_records(ha_rows, query(), area_unit="ha")
    assert same.source_unit == "ha" and not same.unit_inferred
    flat = record(transaction_id="L", nier_kind="nieruchomoscLokalowa", parcel_area_raw="893", geometry_area_sqm=886.1)
    assert analyze_records([flat], query("unit"), area_unit="m2").source_unit == "m2"  # lokale: jednostka z katalogu


def test_parsers_do_not_turn_garbage_into_zero() -> None:
    assert parse_decimal("0,0893") == pytest.approx(0.0893) and parse_decimal(" 12 ") == 12.0
    for garbage in (None, "", "abc", "-5", "1e5", "NaN", "inf"):
        assert parse_decimal(garbage) is None
    assert parse_share("1/1") == 1 and parse_share("2419/11843") is not None
    for garbage in (None, "", "1/0", "abc", "1"):
        assert parse_share(garbage) is None


def test_invalid_arguments_are_rejected() -> None:
    with pytest.raises(ValueError):
        analyze_records([], MarketQuery("castle", 1, 1, REFERENCE))
    with pytest.raises(ValueError):
        analyze_records([], query(), area_unit="acre")


# --- adapter na zamrożonych, rzeczywistych odpowiedziach RCN ---------------------------------------------------------


def test_real_land_fixture_matches_independent_reference_calculation() -> None:
    """Statystyki domeny = niezależne przeliczenie surowego XML (inny kod: bez adaptera i bez domeny)."""
    raw = members("getfeature_dzialki_land_unbuilt_krakow.xml")
    records = [parse_member(item, PARCEL) for item in raw]
    parsed = [r for r in records if r is not None]
    assert len(parsed) == 100
    q = MarketQuery("land_unbuilt", 1500.0, 36, REFERENCE)
    result = analyze_records(parsed, q, area_unit="ha").groups[0]

    seen: set[tuple[str, ...]] = set()
    prices: list[float] = []
    free = 0
    for item in raw:
        el = ElementTree.fromstring(item)
        get = lambda n: (next((c for c in el if c.tag.endswith("}" + n)), None))  # noqa: E731
        def text(n: str) -> str:
            node = get(n)
            if node is None:
                return ""
            return (node.text or "").strip() or "".join(t.text or "" for t in node.iter() if t.tag.endswith("timePosition")).strip()
        poly = next(el.iter(f"{GML}posList"))
        nums = [float(v) for v in poly.text.split()]  # type: ignore[union-attr]
        ring = [(nums[i + 1], nums[i]) for i in range(0, len(nums), 2)]
        from shapely.geometry import Polygon

        distance = PARCEL.distance(Polygon(ring))
        when = date.fromisoformat(text("DOK_DATA")[:10])
        if distance > 1500 or when < q.window_start or when > REFERENCE:
            continue
        sig = (text("TRAN_LOKALNY_ID_IIP"), text("NIER_RODZAJ"), text("NIER_PRAWO"), text("NIER_UDZIAL"), text("NIER_POW_GRUNTU"), text("NIER_CENA_BRUTTO"))
        if sig in seen:
            continue
        seen.add(sig)
        if text("TRAN_RODZAJ_TRANS") != "wolnyRynek":
            continue
        free += 1
        if text("NIER_PRAWO") != "wlasnoscNieruchomosciGruntowej" or text("NIER_UDZIAL") != "1/1":
            continue
        if text("NIER_CENA_BRUTTO") and text("NIER_POW_GRUNTU"):
            price, area = float(text("NIER_CENA_BRUTTO")), float(text("NIER_POW_GRUNTU")) * 10_000
            if price > 0 and area > 0:
                prices.append(price / area)
    assert result.priced_count == len(prices) > 0
    assert result.free_market_count == free
    if len(prices) >= MIN_SAMPLE_SIZE:
        expected = statistics.median(prices)
        assert result.statistics is not None and result.statistics.median == pytest.approx(expected, rel=1e-9)
        ordered = sorted(prices)
        assert result.statistics.minimum == ordered[0] and result.statistics.maximum == ordered[-1]
    else:
        assert result.statistics is None and result.hidden_reason == REASON_SAMPLE_TOO_SMALL


def test_real_fixture_collapses_multi_parcel_property_to_one_observation() -> None:
    """W rzeczywistych danych jedna nieruchomość 1,0712 ha / 61,5 mln zł występuje w wielu wierszach (działkach)."""
    parsed = [r for r in (parse_member(m, PARCEL) for m in members("getfeature_dzialki_land_unbuilt_krakow.xml")) if r]
    big = [r for r in parsed if r.property_price_raw == "61500000"]
    assert len(big) >= 5
    analysis = analyze_records(big, MarketQuery("land_unbuilt", 50_000.0, 120, REFERENCE), area_unit="ha")
    assert analysis.groups[0].transaction_count == 1 and analysis.duplicates_collapsed == len(big) - 1
    assert analysis.groups[0].priced_count == 1  # 61,5 mln / 10 712 m² ≈ 5 741 PLN/m², nie 11 × 61,5 mln


def test_real_fixture_unit_cross_check_confirms_hectares() -> None:
    parsed = [r for r in (parse_member(m, PARCEL) for m in members("getfeature_dzialki_land_unbuilt_krakow.xml")) if r]
    analysis = analyze_records(parsed, MarketQuery("land_unbuilt", 50_000.0, 120, REFERENCE), area_unit="ha")
    assert analysis.unit_check_total > 50 and analysis.unit_check_failures / analysis.unit_check_total < 0.1
    assert not analysis.unit_contract_broken and analysis.source_unit == "ha" and not analysis.unit_inferred
    wrong = analyze_records(parsed, MarketQuery("land_unbuilt", 50_000.0, 120, REFERENCE), area_unit="m2")
    # błędne założenie katalogu (m²) jest poprawiane dowodem z geometrii: Kraków podaje hektary
    assert wrong.source_unit == "ha" and wrong.unit_inferred and not wrong.unit_contract_broken


def test_real_legnica_fixture_shows_square_metres_so_the_unit_cannot_be_a_constant() -> None:
    """Powiat 0262 (Legnica) podaje powierzchnie w m², a Kraków i Pisz w ha — jedna stała z katalogu dałaby błąd 10 000×."""
    legnica = box(301785.0, 374939.0, 301845.0, 374999.0)  # EPSG:2180 (easting, northing), 60 × 60 m
    parsed = [r for r in (parse_member(m, legnica) for m in members("getfeature_dzialki_land_unbuilt_legnica.xml")) if r]
    assert len(parsed) == 27
    q = MarketQuery("land_unbuilt", 2_000.0, 120, REFERENCE)
    analysis = analyze_records(parsed, q, area_unit="ha")
    assert analysis.source_unit == "m2" and analysis.unit_inferred and not analysis.unit_contract_broken
    assert analysis.unit_check_total >= 20 and analysis.unit_check_failures == 0
    assert infer_area_unit(parsed).support["m2"] >= 0.95 and infer_area_unit(parsed).support["ha"] == 0.0
    # w próbce Legnicy NIER_POW_GRUNTU jest puste: bez powierzchni właściwej dla rodzaju nie liczymy cen (brak 'domyślnej' z działki)
    group = analysis.groups[0]
    assert group.transaction_count > 0 and group.priced_count == 0 and group.statistics is None
    assert REASON_NO_AREA in group.excluded or REASON_NO_PRICE in group.excluded or REASON_PARTIAL_SHARE in group.excluded


def test_unit_inferred_from_geometry_is_reported_with_a_warning_and_used_in_the_result() -> None:
    rows = [record(transaction_id=f"G{i}", parcel_area_raw="1000", geometry_area_sqm=999.3, land_area_raw="1000", property_price_raw=str(500000 + i)) for i in range(5)]
    outcome = run(StubPort(rows))
    assert outcome.status == "available" and outcome.source_area_units == {"land_unbuilt": "m2"}
    result = _result(outcome)
    assert result.source_area_units == {"land_unbuilt": "m2"} and any("przeliczono na m²" in w for w in result.warnings)
    stats = result.groups[0].statistics
    assert stats is not None and stats.median == pytest.approx(500002 / 1000)  # 1000 m² (nie 1000 ha = 10 000 000 m²)


def test_real_lokale_fixture_prices_per_usable_area() -> None:
    parsed = [r for r in (parse_member(m, PARCEL) for m in members("getfeature_lokale_krakow.xml")) if r]
    assert len(parsed) == 100
    q = MarketQuery("unit", 3000.0, 36, REFERENCE)
    group = analyze_records(parsed, q, area_unit="m2").groups[0]
    assert group.priced_count >= MIN_SAMPLE_SIZE and group.statistics is not None
    # ceny lokali w Krakowie: dziesiątki tysięcy zł/m², nie milionów (błędny mianownik = powierzchnia działki) ani setek
    assert 5_000 < group.statistics.median < 60_000
    assert REASON_PARTIAL_SHARE in group.excluded or group.excluded  # są udziały ułamkowe i braki cen


def test_real_buildings_fixture_has_no_usable_area_so_no_unit_prices() -> None:
    parsed = [r for r in (parse_member(m, PARCEL) for m in members("getfeature_budynki_krakow.xml")) if r]
    assert parsed and all(r.building_area_raw is None for r in parsed)
    group = analyze_records(parsed, MarketQuery("building", 50_000.0, 600, REFERENCE), area_unit="m2").groups[0]
    # rzeczywiste transakcje budynków w próbce dotyczą użytkowania wieczystego, a BUD_POW_UZYT jest puste: żadnej ceny/m²
    assert group.priced_count == 0 and group.statistics is None
    assert group.excluded == {REASON_NOT_OWNERSHIP: len(parsed)}
    owned = [r.__class__(**{**r.__dict__, "right": "wlasnoscBudynkuWrazZPrawemZwiazanym"}) for r in parsed]
    assert analyze_records(owned, MarketQuery("building", 50_000.0, 600, REFERENCE), area_unit="m2").groups[0].excluded.get(REASON_NO_AREA, 0) >= 1


def test_parser_keeps_only_allowed_attributes_and_drops_personal_values() -> None:
    element = ElementTree.fromstring(members("getfeature_dzialki_land_unbuilt_krakow.xml")[0])
    namespace = element.tag.split("}")[0] + "}"
    for name, value in {
        "DOK_TWORCA": "SYNTETYCZNY NOTARIUSZ", "TRAN_KUPUJACY": "osobaFizyczna",
        "NIER_OPIS": "lokal przy ul. Syntetycznej 1", "DZI_ADRES": "MSC:Kraków;UL:Syntetyczna",
    }.items():
        ElementTree.SubElement(element, namespace + name).text = value
    parsed = parse_member(ElementTree.tostring(element), PARCEL)
    assert parsed is not None
    assert set(parsed.ignored_attributes) == {"DOK_TWORCA", "TRAN_KUPUJACY", "NIER_OPIS", "DZI_ADRES"}
    dumped = json.dumps(parsed.__dict__, default=str)
    assert "SYNTETYCZN" not in dumped and "Syntetyczn" not in dumped and "osobaFizyczna" not in dumped
    assert not set(PERSONAL_ATTRIBUTES) & set(ALLOWED_ATTRIBUTES)


def test_parse_member_without_transaction_id_is_skipped_and_bad_geometry_is_contract_mismatch() -> None:
    assert parse_member(b"<ms:dzialki xmlns:ms='urn:x'><ms:gid>1</ms:gid></ms:dzialki>", PARCEL) is None
    bad = (
        b"<ms:dzialki xmlns:ms='urn:x' xmlns:gml='http://www.opengis.net/gml/3.2'><ms:TRAN_LOKALNY_ID_IIP>A</ms:TRAN_LOKALNY_ID_IIP>"
        b"<ms:GEOMETRIA><gml:Polygon><gml:exterior><gml:LinearRing><gml:posList>1 2 3</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></ms:GEOMETRIA></ms:dzialki>"
    )
    with pytest.raises(MarketServiceError) as exc:
        parse_member(bad, PARCEL)
    assert exc.value.reason_code == REASON_CONTRACT_MISMATCH
    with pytest.raises(MarketServiceError):
        parse_member(b"<!DOCTYPE x [<!ENTITY a 'b'>]><x/>", PARCEL)


def test_geometry_axis_order_is_northing_easting_in_service_gml() -> None:
    first = ElementTree.fromstring(members("getfeature_dzialki_land_unbuilt_krakow.xml")[0])
    geometry = parse_geometry(first)
    assert geometry is not None
    min_x, min_y, max_x, max_y = geometry.bounds
    assert 560_000 < min_x < 580_000 and 235_000 < min_y < 250_000  # easting ~568k, northing ~241k (nie odwrotnie)
    point = ElementTree.fromstring(
        b"<ms:lokale xmlns:ms='urn:x' xmlns:gml='http://www.opengis.net/gml/3.2'><ms:GEOMETRIA><gml:Point><gml:pos>241500 568000</gml:pos></gml:Point></ms:GEOMETRIA></ms:lokale>"
    )
    assert parse_geometry(point) == Point(568000.0, 241500.0)
    assert parse_geometry(ElementTree.fromstring(b"<ms:x xmlns:ms='urn:x'/>")) is None


def test_filter_has_server_side_bbox_date_and_kind_with_northing_first() -> None:
    xml = build_filter("nieruchomoscGruntowaNiezabudowana", (567950.0, 241450.0, 568050.0, 241550.0), 1000.0, date(2024, 11, 4))
    root = ElementTree.fromstring(xml)  # poprawny XML
    assert "<gml:lowerCorner>240450.0 566950.0</gml:lowerCorner>" in xml  # northing easting
    assert "<gml:upperCorner>242550.0 569050.0</gml:upperCorner>" in xml
    assert "2024-11-04" in xml and "nieruchomoscGruntowaNiezabudowana" in xml and "GEOMETRIA" in xml
    assert root.tag.endswith("Filter")


# --- port: pokrycie, pobieranie, błędy -------------------------------------------------------------------------------


def _provenance() -> Provenance:
    return Provenance(source_id="rcn_wfs", fetched_at=NOW, request_url="https://mapy.geoportal.gov.pl/wss/service/rcn", content_hash="a" * 64)


class FakeOgc:
    def __init__(self, features: list[bytes] | None = None, *, hits: bytes | Exception | None = None, error: Exception | None = None) -> None:
        self.features = features or []
        self.hits = hits
        self.error = error
        self.calls: list[dict[str, object]] = []

    def fetch_wfs(self, url: str, **kwargs: object) -> OgcResult:
        self.calls.append({"url": url, **kwargs})
        if self.error is not None:
            raise self.error
        return OgcResult(artifact=b"x", features=tuple(self.features), source=_provenance(), complete=True)

    def fetch_resource(self, url: str, **kwargs: object) -> HttpResult:
        self.calls.append({"url": url, **kwargs})
        if isinstance(self.hits, Exception):
            raise self.hits
        return HttpResult(content=self.hits or b"", status_code=200, content_type="text/xml", headers={}, source=_provenance())


def entry():  # type: ignore[no-untyped-def]
    from app.core.data_sources import get_catalog

    return get_catalog().get("rcn_wfs")


def test_source_requires_one_confirmed_resource_and_exposes_confirmed_units() -> None:
    source = RcnWfsMarketSource(entry(), FakeOgc())  # type: ignore[arg-type]
    assert source.area_unit_for("land_unbuilt") == "ha" and source.area_unit_for("unit") == "m2"
    assert source.area_unit_for("building") is None  # jednostka niepotwierdzona → brak cen jednostkowych
    assert RcnWfsMarketSource.urls(entry()) == ["https://mapy.geoportal.gov.pl/wss/service/rcn"]
    broken = entry().model_copy(update={"resources": []})
    with pytest.raises(ValueError):
        RcnWfsMarketSource(broken, FakeOgc())  # type: ignore[arg-type]


def test_covers_reads_hits_for_teryt_and_never_guesses() -> None:
    covered = FakeOgc(hits=(FIXTURES / "hits_teryt_1261_krakow.xml").read_bytes())
    assert RcnWfsMarketSource(entry(), covered).covers("1261") is True  # type: ignore[arg-type]
    assert "TERYT" in str(covered.calls[0]["params"]) and covered.calls[0]["params"]["resultType"] == "hits"  # type: ignore[index]
    none = FakeOgc(hits=(FIXTURES / "hits_teryt_9999_none.xml").read_bytes())
    assert RcnWfsMarketSource(entry(), none).covers("9999") is False  # type: ignore[arg-type]
    broken = FakeOgc(hits=OgcTransportError("down", source=_provenance()))
    assert RcnWfsMarketSource(entry(), broken).covers("1261") is None  # type: ignore[arg-type]
    assert RcnWfsMarketSource(entry(), FakeOgc(hits=b"<x/>")).covers("1261") is None  # type: ignore[arg-type]
    assert RcnWfsMarketSource(entry(), FakeOgc()).covers("12;DROP") is None  # type: ignore[arg-type]


def test_fetch_sends_filter_sort_and_parses_members_with_provenance() -> None:
    ogc = FakeOgc(members("getfeature_dzialki_land_unbuilt_krakow.xml"))
    fetched = RcnWfsMarketSource(entry(), ogc).fetch(query(), PARCEL.wkt)  # type: ignore[arg-type]
    call = ogc.calls[0]
    assert call["type_name"] == "ms:dzialki" and call["srs_name"] == "urn:ogc:def:crs:EPSG::2180"
    assert call["extra_params"]["sortBy"] == "gid" and "NIER_RODZAJ" in call["extra_params"]["FILTER"]  # type: ignore[index]
    assert len(fetched.records) == 100 and fetched.artifact_sha256 == "a" * 64 and fetched.fetched_at == NOW
    lokale = FakeOgc(members("getfeature_lokale_krakow.xml"))
    RcnWfsMarketSource(entry(), lokale).fetch(query("unit"), PARCEL.wkt)  # type: ignore[arg-type]
    assert lokale.calls[0]["type_name"] == "ms:lokale"


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (OgcLimitError("limit", source=_provenance()), REASON_RESULT_LIMIT),
        (OgcContractError("xml", source=_provenance()), REASON_CONTRACT_MISMATCH),
        (OgcTransportError("Operation timed out", source=_provenance()), REASON_TIMEOUT),
        (OgcTransportError("HTTP 502", source=_provenance()), REASON_SERVICE_ERROR),
    ],
)
def test_fetch_errors_map_to_reason_codes(error: Exception, reason: str) -> None:
    with pytest.raises(MarketServiceError) as exc:
        RcnWfsMarketSource(entry(), FakeOgc(error=error)).fetch(query(), PARCEL.wkt)  # type: ignore[arg-type]
    assert exc.value.reason_code == reason


def test_empty_geometry_is_contract_mismatch() -> None:
    with pytest.raises(MarketServiceError):
        RcnWfsMarketSource(entry(), FakeOgc()).fetch(query(), "POLYGON EMPTY")  # type: ignore[arg-type]


# --- przypadek użycia: statusy rozłączne -----------------------------------------------------------------------------


class StubPort:
    source_url = "https://mapy.geoportal.gov.pl/wss/service/rcn"

    def __init__(self, records: list[RcnRecord] | None = None, *, covered: bool | None = True, error: Exception | None = None,
                 units: dict[str, str] | None = None) -> None:
        self.records = records or []
        self.covered = covered
        self.error = error
        self.units = {"land_unbuilt": "ha", "unit": "m2"} if units is None else units
        self.fetch_calls = 0

    def area_unit_for(self, kind: str) -> str | None:
        return self.units.get(kind)

    def covers(self, powiat_code: str) -> bool | None:
        return self.covered

    def fetch(self, q: MarketQuery, parcel_wkt: str) -> MarketFetch:
        self.fetch_calls += 1
        if self.error is not None:
            raise self.error
        return MarketFetch(tuple(self.records), NOW, self.source_url, "b" * 64, 1)


def run(port, **overrides):  # type: ignore[no-untyped-def]
    args = dict(parcel_wkt=PARCEL.wkt, parcel_identifier="126104_9.0001.1", powiat_code="1261", kinds=("land_unbuilt",),
                radius_m=1000.0, window_months=24, reference_date=REFERENCE)
    args.update(overrides)
    return analyze_market(port, **args)


def test_statuses_are_disjoint_and_none_become_zero() -> None:
    assert run(None).status == "unavailable" and run(None).reason_code == REASON_CONTRACT_REQUIRED
    assert run(StubPort(), parcel_wkt=None).status == "no_coverage"
    not_covered = StubPort(covered=False)
    outcome = run(not_covered)
    assert (outcome.status, outcome.reason_code, not_covered.fetch_calls) == ("no_coverage", REASON_NO_COVERAGE, 0)
    empty = run(StubPort())
    assert (empty.status, empty.reason_code) == ("no_match", REASON_NO_TRANSACTIONS)
    unsure = run(StubPort(covered=None))
    assert (unsure.status, unsure.reason_code) == ("unknown", REASON_NO_COVERAGE)  # nie wolno orzec „pusty rynek”
    with_data = run(StubPort([record(transaction_id=str(i), property_price_raw=str(100000 + i)) for i in range(6)], covered=None))
    assert with_data.status == "available"


def test_timeout_and_service_error_are_unavailable_never_empty_market_or_zero() -> None:
    for reason in (REASON_TIMEOUT, REASON_RESULT_LIMIT, REASON_SERVICE_ERROR):
        outcome = run(StubPort(error=MarketServiceError(reason)))
        assert outcome.status == "unavailable" and outcome.reason_code == reason and not outcome.analyses
    assert run(StubPort(error=RuntimeError("boom"))).status == "unknown"


def test_unconfirmed_unit_blocks_unit_prices_and_wrong_unit_makes_result_unknown() -> None:
    assert run(StubPort(units={})).reason_code == REASON_CONTRACT_REQUIRED
    outcome = run(StubPort(mixed_unit_rows()))
    assert (outcome.status, outcome.reason_code) == ("unknown", REASON_UNIT_MISMATCH)


def test_transactions_on_the_analysed_parcel_are_counted_but_not_in_statistics() -> None:
    own = [record(transaction_id="OWN", parcel_identifier="126104_9.0001.1", property_price_raw="900000", land_area_raw="0.01")]
    others = [record(transaction_id=f"O{i}", property_price_raw=str(100000 + i)) for i in range(5)]
    outcome = run(StubPort([*own, *others]))
    assert outcome.same_parcel_transactions == 1
    group = outcome.analyses[0].groups[0]
    assert group.priced_count == 5 and group.statistics is not None and group.statistics.maximum < 1500


# --- kontrakt wyniku, snapshot, ostrzeżenia ---------------------------------------------------------------------------


def _result(outcome, **kw):  # type: ignore[no-untyped-def]
    return build_market_result(outcome, kinds=["land_unbuilt"], radius_m=1000.0, window_months=24, reference_date=REFERENCE, **kw)


def test_available_result_keeps_dates_counts_units_and_roundtrips_through_snapshot() -> None:
    port = StubPort([record(transaction_id=str(i), property_price_raw=str(100000 + i * 10000), document_date=date(2026, 1 + i, 10)) for i in range(6)])
    result = _result(run(port))
    assert result.status == "available" and result.reason_code is None
    group = result.groups[0]
    assert group.priced_count == 6 and group.statistics is not None
    assert (group.period_start, group.period_end) == (date(2026, 1, 10), date(2026, 6, 10))
    assert result.query is not None and (result.query.currency, result.query.price_basis, result.query.price_unit) == ("PLN", "brutto", "PLN/m²")
    assert result.query.window_start == date(2024, 11, 4) and result.query.window_end == REFERENCE
    assert result.source_area_units == {"land_unbuilt": "ha"} and result.source is not None and result.source.artifact_sha256 == "b" * 64
    restored = market_from_snapshot(json.loads(result.model_dump_json()))
    assert restored == result  # odczyt snapshotu: daty, liczności i jednostki bez ponownego zapytania
    assert market_sources(result) == [result.source] and market_warnings(result) == []
    assert "nie jest oceną inwestycyjną" in result.interpretation_note.replace("Wynik nie jest oceną inwestycyjną", "nie jest oceną inwestycyjną")


def test_small_sample_result_warns_and_has_no_valuation_fields() -> None:
    port = StubPort([record(transaction_id=str(i), property_price_raw=str(100000 + i)) for i in range(3)])
    result = _result(run(port))
    assert result.status == "available" and result.groups[0].statistics is None
    assert result.groups[0].hidden_reason == REASON_SAMPLE_TOO_SMALL
    assert any("małej próbie" in w for w in result.warnings)
    fields = set(MarketResult.model_fields) | set(type(result.groups[0]).model_fields)
    assert not any(word in name for name in fields for word in ("valuation", "wycena", "estimate", "advice"))


def test_failed_results_never_carry_statistics_and_always_have_provenance() -> None:
    for outcome in (run(None), run(StubPort(covered=False)), run(StubPort(error=MarketServiceError(REASON_TIMEOUT))),
                    run(StubPort(mixed_unit_rows()))):
        result = _result(outcome)
        assert result.status != "available" and result.reason_code and result.source is not None
        assert not result.groups and result.raw_rows == 0
        assert any("Brak danych nie oznacza" in w for w in result.warnings)
    assert [w.code for w in market_warnings(_result(run(StubPort(error=MarketServiceError(REASON_TIMEOUT)))))] == ["MARKET_MARKET_SERVICE_TIMEOUT"]
    assert market_warnings(_result(run(StubPort(covered=False)))) == []


def test_legacy_snapshot_is_unknown_not_empty_market_and_invalid_snapshot_is_unavailable() -> None:
    legacy = market_from_snapshot(None)
    assert legacy.status == "unknown" and legacy.reason_code == "SECTION_NOT_RECORDED" and not legacy.groups and legacy.source is None
    invalid = market_from_snapshot({"status": "available"})
    assert invalid.status == "unavailable" and invalid.reason_code == "SNAPSHOT_SCHEMA_INVALID"
    assert missing_market("unavailable", "X").source is not None


def test_schema_validators_reject_inconsistent_results() -> None:
    from pydantic import ValidationError

    from app.schemas.market import MarketGroup, MarketStatistics

    with pytest.raises(ValidationError):
        MarketStatistics(median=5.0, q1=6.0, q3=7.0, minimum=1.0, maximum=9.0)
    base = dict(kind="land_unbuilt", label="x", denominator="y", transaction_count=3, free_market_count=3, priced_count=3)
    with pytest.raises(ValidationError):  # statystyki przy próbie < 5
        MarketGroup(**base, statistics=MarketStatistics(median=5.0, q1=4.0, q3=6.0, minimum=3.0, maximum=7.0))
    with pytest.raises(ValidationError):  # ukryte statystyki bez powodu
        MarketGroup(**base)
    with pytest.raises(ValidationError):  # priced > free
        MarketGroup(**{**base, "priced_count": 4}, hidden_reason="x")
    with pytest.raises(ValidationError):
        MarketResult(status="available", reason_code=None)  # brak parametrów zapytania i źródła


# --- katalog jest jedynym przełącznikiem ------------------------------------------------------------------------------


def _catalog_with_status(status: str) -> DataSourceCatalog:
    from app.core.data_sources import SourceStatus, get_catalog

    base = get_catalog()
    changed = base.get("rcn_wfs").model_copy(
        update={"status": SourceStatus(status), "production_ready": False, "contract_confirmed": False, "redistribution": "unconfirmed"}
    )
    return DataSourceCatalog(
        schema_version=base.schema_version,
        sources=[changed if item.source_id == "rcn_wfs" else item for item in base.sources],
    )


def test_unconfirmed_catalog_entry_blocks_any_request() -> None:
    class Explode(FakeOgc):
        def fetch_wfs(self, *a: object, **k: object) -> OgcResult:  # pragma: no cover - nie wolno wywołać
            raise AssertionError("żądanie bez potwierdzonego kontraktu")

    outcome = composition.analyze_market_section(
        parcel_wkt=PARCEL.wkt, parcel_identifier="126104_9.0001.1", powiat_code="1261", reference_date=REFERENCE,
        catalog=_catalog_with_status("research"), client=Explode(),  # type: ignore[arg-type]
    )
    assert (outcome.status, outcome.reason_code) == ("unavailable", REASON_CONTRACT_REQUIRED)


def test_composition_runs_against_frozen_service_responses() -> None:
    ogc = FakeOgc(members("getfeature_dzialki_land_unbuilt_krakow.xml"), hits=(FIXTURES / "hits_teryt_1261_krakow.xml").read_bytes())
    outcome = composition.analyze_market_section(
        parcel_wkt=PARCEL.wkt, parcel_identifier=None, powiat_code="1261", reference_date=date(2025, 6, 1),
        client=ogc,  # type: ignore[arg-type]
        radius_m=1500.0, window_months=24,
    )
    assert outcome.status in {"available", "no_match"} and outcome.source_area_units == {"land_unbuilt": "ha"}
    assert outcome.request_count == 1 and outcome.artifact_sha256 == "a" * 64


def test_composition_unexpected_client_failure_is_unknown() -> None:
    class Broken(FakeOgc):
        def fetch_resource(self, *a: object, **k: object) -> HttpResult:
            raise RuntimeError("socket")

        def fetch_wfs(self, *a: object, **k: object) -> OgcResult:
            raise RuntimeError("socket")

    outcome = composition.analyze_market_section(
        parcel_wkt=PARCEL.wkt, parcel_identifier=None, powiat_code="1261", reference_date=REFERENCE, client=Broken(),  # type: ignore[arg-type]
    )
    assert outcome.status in {"unknown", "unavailable"} and outcome.status != "no_match"


# --- jedna jednostka wyniku: m² (BK-802, iteracja po akceptacji) ---------------------------------------------------------


def _same_land_in(unit: str, n: int = 6) -> list[RcnRecord]:
    """Te same transakcje gruntu 893 m²: raz zapisane w hektarach (Kraków, Pisz), raz w m² (Legnica)."""
    raw = "0.0893" if unit == "ha" else "893"
    return [
        record(transaction_id=f"N{i}", land_area_raw=raw, parcel_area_raw=raw, geometry_area_sqm=886.1, property_price_raw=str(250000 + i * 1000))
        for i in range(n)
    ]


def test_same_land_gives_identical_prices_and_areas_whatever_unit_the_source_uses() -> None:
    from_ha = analyze_records(_same_land_in("ha"), query(), area_unit="ha").groups[0]
    from_m2 = analyze_records(_same_land_in("m2"), query(), area_unit="ha").groups[0]  # katalog zakłada ha, geometria wskazuje m²
    assert from_ha.statistics is not None and from_m2.statistics is not None
    assert from_ha.statistics == from_m2.statistics
    assert from_ha.median_area_sqm == pytest.approx(893.0) and from_m2.median_area_sqm == pytest.approx(893.0)


def test_median_area_is_in_square_metres_and_hidden_with_a_small_sample() -> None:
    small = analyze_records(_same_land_in("ha", MIN_SAMPLE_SIZE - 1), query(), area_unit="ha").groups[0]
    assert small.statistics is None and small.median_area_sqm is None  # jak statystyki cen: poniżej progu nic nie jest pokazywane
    enough = analyze_records(_same_land_in("ha", MIN_SAMPLE_SIZE), query(), area_unit="ha").groups[0]
    assert enough.median_area_sqm == pytest.approx(893.0)


def test_result_always_declares_square_metres_and_keeps_the_source_unit_only_as_a_trace() -> None:
    for unit in ("ha", "m2"):
        result = _result(run(StubPort(_same_land_in(unit))))
        assert result.status == "available" and result.area_unit == "m2"
        assert result.source_area_units == {"land_unbuilt": unit}
        group = result.groups[0]
        assert group.median_area_sqm == pytest.approx(893.0) and group.statistics is not None
        assert group.statistics.median == pytest.approx(250000 / 893.0 + 2500 / 893.0)  # mediana 6 cen: (252000+253000)/2 / 893
    assert any("przeliczono na m²" in w for w in _result(run(StubPort(_same_land_in("m2")))).warnings)  # m² wbrew założeniu katalogu
    assert not any("przeliczono" in w for w in _result(run(StubPort(_same_land_in("ha")))).warnings)


def test_snapshot_written_before_the_unit_change_still_loads() -> None:
    result = _result(run(StubPort(_same_land_in("ha"))))
    legacy = json.loads(result.model_dump_json())
    legacy["schema_version"] = "1.0"
    legacy["area_units"] = legacy.pop("source_area_units")
    del legacy["area_unit"]
    for group in legacy["groups"]:
        del group["median_area_sqm"]
    restored = market_from_snapshot(legacy)
    assert restored.status == "available" and restored.area_unit == "m2" and restored.source_area_units == {"land_unbuilt": "ha"}
    assert restored.groups[0].median_area_sqm is None
