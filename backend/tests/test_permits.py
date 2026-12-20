"""BK-804: kontekst pozwoleń na budowę — bramka źródła, rekordy, dopasowanie, statusy i kontrakt wyniku.

Rekordy domenowe w tym pliku są SYNTETYCZNE; kanał plików GUNB (parser, import, odczyt z bazy) jest testowany na zamrożonych
próbkach rzeczywistych plików w ``test_gunb_permits.py`` (``tests/fixtures/source_contracts/gunb``, bez danych osobowych).
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.data_sources import DataSourceCatalog, SourceNotRunnableError, SourceStatus, get_catalog
from app.modules.analysis.domain.permits import (
    DOCUMENT_KIND_LABELS,
    OFFICIAL_SEARCH_URL,
    PERMITS_LIMITATIONS,
    PermitRecord,
    PermitValidationError,
    is_valid_parcel_identifier,
    match_permits,
    normalize_address,
)
from app.modules.analysis.infrastructure.permits import build_permit_source
from app.schemas.permits import PermitItem, PermitsResult
from app.services.permits import build_permits_result, items_from_matches, missing_permits, permits_from_snapshot

PARCEL = "126104_9.0013.572/2"


def rec(permit_id: str, kind: str, status: str, **kw: object) -> PermitRecord:
    base: dict[str, object] = dict(
        authority="Prezydent Miasta Kraków", document_date=date(2025, 3, 1), parcel_identifier=None, location=None,
        official_url="https://wyszukiwarka.gunb.gov.pl/wniosek/1",
    )
    base.update(kw)
    return PermitRecord(permit_id, document_kind=kind, status=status, **base)  # type: ignore[arg-type]


def _catalog_with_status(status: str) -> DataSourceCatalog:
    base = get_catalog()
    changed = base.get("gunb_rwdz").model_copy(
        update={"status": SourceStatus(status), "production_ready": False, "contract_confirmed": False, "redistribution": "unconfirmed"}
    )
    return DataSourceCatalog(schema_version=base.schema_version, sources=[changed if i.source_id == "gunb_rwdz" else i for i in base.sources])


# --- bramka źródła -----------------------------------------------------------------------------------------------------


def test_catalog_confirms_the_csv_channel_and_the_gate_refuses_any_other_status() -> None:
    entry = get_catalog().get("gunb_rwdz")
    assert entry.status is SourceStatus.PRODUCTION and entry.production_ready and entry.contract_confirmed
    assert entry.redistribution == "unconfirmed"  # AU-407 (ADR-046): brak dowodu licencji GUNB, do odpowiedzi właściciela danych
    assert entry.freshness_policy is None  # sekcja jest poza macierzą jakości (ADR-032): bez reguły TTL
    resource = next(item for item in entry.resources if item.role == "permits_files")
    assert resource.url.startswith("https://wyszukiwarka.gunb.gov.pl/")
    _, source = build_permit_source(None, lambda: None)  # type: ignore[arg-type, return-value]
    assert source is not None
    for status in ("research", "contract_required"):
        with pytest.raises(SourceNotRunnableError):
            build_permit_source(_catalog_with_status(status), lambda: None)  # type: ignore[arg-type, return-value]
        result = build_permits_result(parcel_identifier=PARCEL, catalog=_catalog_with_status(status))
        assert (result.status, result.reason_code, result.contract_status) == ("unavailable", "PERMITS_CONTRACT_NOT_CONFIRMED", "research")
        assert result.items == [] and result.official_url == OFFICIAL_SEARCH_URL and result.source is not None
        assert "nie oznacza braku pozwoleń" in " ".join(result.warnings) + result.interpretation_note
    assert result.limitations == list(PERMITS_LIMITATIONS)


def test_polygon_or_missing_parcel_is_not_applicable_not_no_permits() -> None:
    for kwargs in ({"parcel_identifier": None}, {"parcel_identifier": PARCEL, "polygon": True}):
        result = build_permits_result(**kwargs)  # type: ignore[arg-type]
        assert (result.status, result.reason_code) == ("no_coverage", "PERMITS_NOT_APPLICABLE_NO_PARCEL")


def test_source_report_decides_legal_integration_and_lists_channels() -> None:
    repo = Path(os.environ.get("REPO_ROOT") or Path(__file__).resolve().parents[2])
    text = (repo / "docs" / "data_sources" / "building_permits.md").read_text(encoding="utf-8")
    for needle in ("gunb_rwdz", "production", "robots.txt", "wyszukiwarka.gunb.gov.pl", "licencj", "dane.gov.pl", "pobranie.html", "CSV", "`;`"):
        assert needle in text


# --- rekord: wniosek, decyzja, uchylenie pozostają odrębne -----------------------------------------------------------------


def test_application_decision_and_notification_statuses_cannot_be_mixed() -> None:
    rec("W1", "application", "pending")
    rec("D1", "decision", "granted")
    rec("D2", "decision", "revoked")
    rec("Z1", "notification", "no_objection")
    for kind, status in (("application", "granted"), ("decision", "pending"), ("application", "revoked"), ("notification", "granted")):
        with pytest.raises(PermitValidationError):
            rec("X", kind, status)
    with pytest.raises(PermitValidationError):
        rec(" ", "decision", "granted")
    with pytest.raises(PermitValidationError):
        rec("D3", "decision", "granted", official_url="http://wyszukiwarka.gunb.gov.pl/x")
    with pytest.raises(PermitValidationError):
        rec("D4", "decision", "granted", official_url="https://user:pass@gunb.gov.pl/x")
    assert set(DOCUMENT_KIND_LABELS) == {"application", "decision", "notification"}


def test_revoked_decision_is_kept_next_to_the_original_not_merged() -> None:
    granted = rec("D1", "decision", "granted", parcel_identifier=PARCEL)
    revoked = rec("D1-U", "decision", "revoked", parcel_identifier=PARCEL, document_date=date(2025, 9, 1))
    application = rec("W1", "application", "pending", parcel_identifier=PARCEL, document_date=date(2024, 12, 1))
    matches = match_permits([granted, revoked, application], parcel_identifier=PARCEL)
    assert [m.record.permit_id for m in matches] == ["W1", "D1", "D1-U"]  # chronologicznie, każdy osobno
    items = items_from_matches(matches)
    assert [i.status for i in items] == ["pending", "granted", "revoked"]
    assert [i.document_kind for i in items] == ["application", "decision", "decision"]
    assert "uchylone" in items[2].status_label and "w trakcie" in items[0].status_label


# --- dopasowanie: pewne tylko po identyfikatorze działki -----------------------------------------------------------------------


def test_parcel_id_is_the_only_certain_match_and_address_or_geometry_are_low_candidates() -> None:
    by_id = rec("A", "decision", "granted", parcel_identifier=PARCEL, location="ul. Długa 12")
    by_address = rec("B", "decision", "granted", location="DLUGA 12")
    by_geometry = rec("C", "decision", "granted", location="ul. Inna 5")
    other = rec("E", "decision", "granted", parcel_identifier="126104_9.0099.7", location="ul. Krótka 1")
    matches = match_permits([other, by_geometry, by_address, by_id], parcel_identifier=PARCEL, address="Długa 12", geometry_hits=frozenset({"C"}))
    assert [(m.record.permit_id, m.method, m.confidence) for m in matches] == [
        ("A", "parcel_id", "high"), ("B", "address_candidate", "low"), ("C", "geometry_candidate", "low"),
    ]
    assert "kandydat" in matches[1].note and "kandydat" in matches[2].note


def test_two_similar_addresses_do_not_create_a_false_match() -> None:
    twelve = rec("N12", "decision", "granted", location="ul. Długa 12")
    twelve_a = rec("N12A", "decision", "granted", location="ul. Długa 12A")
    twelve_slash = rec("N12/2", "decision", "granted", location="ul. Długa 12/2")
    other_street = rec("S", "decision", "granted", location="ul. Długosza 12")
    matches = match_permits([twelve, twelve_a, twelve_slash, other_street], parcel_identifier=None, address="ul. Długa 12")
    assert [m.record.permit_id for m in matches] == ["N12"]  # 12A, 12/2 i inna ulica nie pasują
    only_a = match_permits([twelve, twelve_a], parcel_identifier=None, address="Długa 12A")
    assert [m.record.permit_id for m in only_a] == ["N12A"]
    assert match_permits([twelve], parcel_identifier=None, address=None) == []
    assert match_permits([twelve], parcel_identifier=PARCEL, address="Inna 1") == []


def test_address_normalization_handles_prefix_case_and_diacritics_but_keeps_number_suffix() -> None:
    assert normalize_address("ul. Długa 12") == normalize_address("DLUGA  12") == "dluga 12"
    assert normalize_address("Aleja Słowackiego 3A") == "slowackiego 3a" and normalize_address("   ") is None
    assert normalize_address(None) is None and normalize_address("Długa 12") != normalize_address("Długa 12a")
    assert is_valid_parcel_identifier(PARCEL) and not is_valid_parcel_identifier("abc") and not is_valid_parcel_identifier(None)


# --- kontrakt wyniku ---------------------------------------------------------------------------------------------------------


def test_result_schema_rules_and_snapshot_roundtrip() -> None:
    matches = match_permits([rec("A", "decision", "granted", parcel_identifier=PARCEL)], parcel_identifier=PARCEL)
    available = PermitsResult(status="available", items=items_from_matches(matches), contract_status="confirmed")
    assert available.items[0].confidence == "high" and available.items[0].official_url
    assert permits_from_snapshot(json.loads(available.model_dump_json())) == available
    legacy = permits_from_snapshot(None)
    assert legacy.status == "unknown" and legacy.reason_code == "SECTION_NOT_RECORDED" and not legacy.items
    assert permits_from_snapshot({"status": "available"}).status == "unavailable"
    assert missing_permits("unavailable", "X").source is not None
    with pytest.raises(ValidationError):
        PermitsResult(status="unavailable", reason_code="X", items=available.items)  # rekordy tylko przy available
    with pytest.raises(ValidationError):
        PermitsResult(status="available")  # available bez rekordów
    with pytest.raises(ValidationError):
        PermitsResult(status="unavailable")  # brak powodu
    base = dict(
        permit_id="A", authority="x", document_kind="decision", document_kind_label="x", status="granted", status_label="x",
        match_note="x",
    )
    with pytest.raises(ValidationError):
        PermitItem(**base, match_method="address_candidate", confidence="high")
    with pytest.raises(ValidationError):
        PermitItem(**base, match_method="parcel_id", confidence="low")
    PermitItem(**base, match_method="geometry_candidate", confidence="low")


def test_no_personal_or_valuation_fields_in_the_contract() -> None:
    fields = set(PermitsResult.model_fields) | set(PermitItem.model_fields)
    assert not any(word in name for name in fields for word in ("investor", "inwestor", "owner", "designer", "projektant", "pesel"))
