"""Dowody pod polem ``redistribution`` katalogu źródeł (AU-407, ADR-046): nic nie jest "potwierdzone" bez dowodu."""

from __future__ import annotations

import pytest

from app.core.data_sources import DataSourceCatalog, SourceStatus, load_catalog
from tests.docker_compose_config import find_repo_root


@pytest.fixture(scope="module")
def catalog() -> DataSourceCatalog:
    return load_catalog(find_repo_root() / "docs" / "data_sources" / "catalog.yaml")


def _production(catalog: DataSourceCatalog) -> list:
    return [s for s in catalog.sources if s.status is SourceStatus.PRODUCTION]


def test_every_production_source_has_evidence_or_justified_unconfirmed(catalog: DataSourceCatalog) -> None:
    for source in _production(catalog):
        if source.redistribution in ("allowed", "derived_only"):
            assert source.redistribution_evidence, f"{source.source_id}: {source.redistribution} bez redistribution_evidence"
            assert (source.redistribution_note or "").strip(), f"{source.source_id}: brak redistribution_note"
        else:
            assert source.redistribution == "unconfirmed", f"{source.source_id}: nieoczekiwane {source.redistribution}"
            assert len((source.redistribution_note or "").strip()) >= 40, f"{source.source_id}: unconfirmed bez uzasadnienia"


PROJECT_OWNER_DECISION_SOURCES = {"sopo_rest", "nid_heritage_wfs", "nid_heritage_wms", "pig_geology_rest"}


def test_project_owner_decision_2026_12_21_is_explicit_and_never_posed_as_owner_confirmation(catalog: DataSourceCatalog) -> None:
    """Decyzja właściciela projektu (praca niekomercyjna) to jawna podstawa, a nie pisemne potwierdzenie właściciela danych."""
    for source_id in PROJECT_OWNER_DECISION_SOURCES:
        source = catalog.get(source_id)
        assert source.redistribution == "allowed", source_id
        assert source.redistribution_owner_confirmed is False, source_id
        decision = source.redistribution_decision
        assert decision is not None and decision.basis == "project_owner_decision", source_id
        assert decision.scope == "non_commercial" and decision.attribution_required is True
        assert decision.decided_on.isoformat() == "2026-12-21"
        note = (source.redistribution_note or "").lower()
        assert "niekomercyjn" in note and "nie jest" in note and "redistribution-queries/" in note, source_id
        assert source.redistribution_evidence, source_id  # dowody oficjalne zostają obok decyzji
        assert source.attribution.strip(), source_id
    # Żadne inne źródło nie ma takiej decyzji: nie rozszerzamy jej domyślnie.
    assert {s.source_id for s in catalog.sources if s.redistribution_decision} == PROJECT_OWNER_DECISION_SOURCES


def test_decision_field_requires_allowed_value_and_non_commercial_note() -> None:
    from pydantic import ValidationError

    from app.core.data_sources import DataSourceEntry

    base = load_catalog(find_repo_root() / "docs" / "data_sources" / "catalog.yaml").get("sopo_rest").model_dump(mode="json")
    with pytest.raises(ValidationError):
        DataSourceEntry.model_validate({**base, "redistribution": "unconfirmed"})
    with pytest.raises(ValidationError):
        DataSourceEntry.model_validate({**base, "redistribution_note": "Zapytanie: redistribution-queries/05-pig-pib.md"})
    with pytest.raises(ValidationError):
        DataSourceEntry.model_validate({**base, "redistribution_decision": {**base["redistribution_decision"], "scope": "commercial"}})


def test_allowed_requires_official_statement_and_no_source_is_owner_confirmed_yet(catalog: DataSourceCatalog) -> None:
    for source in _production(catalog):
        # Zapytania do właścicieli nie zostały wysłane: nikt nie może twierdzić, że właściciel potwierdził.
        assert source.redistribution_owner_confirmed is False, source.source_id
        if source.redistribution == "allowed":
            assert any(e.basis in ("official_terms", "service_metadata") for e in source.redistribution_evidence)


# Dane miejskie: właściciel publikuje warunki we własnej domenie, nie w .gov.pl. Host jest przypisany do jednego źródła.
MUNICIPAL_EVIDENCE_HOSTS = {"mpzp_symbols_wroclaw": "geoportal.wroclaw.pl", "mpzp_symbols_poznan": "www.mpu.pl"}


def test_evidence_urls_are_official_https_and_dated(catalog: DataSourceCatalog) -> None:
    for source in catalog.sources:
        for item in source.redistribution_evidence:
            assert item.url.startswith("https://"), f"{source.source_id}: {item.url}"
            host = item.url.split("/")[2]
            assert host.endswith(".gov.pl") or host == MUNICIPAL_EVIDENCE_HOSTS.get(source.source_id), (
                f"{source.source_id}: {host} nie jest oficjalną domeną właściciela danych"
            )
            assert item.retrieved_on.year >= 2026


def test_owner_confirmation_requires_official_terms_evidence(catalog: DataSourceCatalog) -> None:
    for source in catalog.sources:
        if source.redistribution_owner_confirmed:
            assert any(e.basis == "official_terms" for e in source.redistribution_evidence), source.source_id


def test_each_unconfirmed_or_derived_source_points_to_a_query_file(catalog: DataSourceCatalog) -> None:
    root = find_repo_root()
    for source in _production(catalog):
        note = source.redistribution_note or ""
        assert "redistribution-queries/" in note, f"{source.source_id}: brak odnośnika do zapytania"
        path = note.split("redistribution-queries/")[1].split(".md")[0]
        assert (root / "docs" / "data_sources" / "redistribution-queries" / f"{path}.md").exists(), f"{source.source_id}: {path}"
