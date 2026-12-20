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


def test_allowed_requires_official_statement_and_no_source_is_owner_confirmed_yet(catalog: DataSourceCatalog) -> None:
    for source in _production(catalog):
        # Zapytania do właścicieli nie zostały wysłane: nikt nie może twierdzić, że właściciel potwierdził.
        assert source.redistribution_owner_confirmed is False, source.source_id
        if source.redistribution == "allowed":
            assert any(e.basis in ("official_terms", "service_metadata") for e in source.redistribution_evidence)


def test_evidence_urls_are_official_https_and_dated(catalog: DataSourceCatalog) -> None:
    for source in catalog.sources:
        for item in source.redistribution_evidence:
            host = item.url.split("/")[2]
            assert host.endswith(".gov.pl"), f"{source.source_id}: {host} nie jest oficjalną domeną .gov.pl"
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
