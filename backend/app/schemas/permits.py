"""Wersjonowany kontrakt kontekstu pozwoleń na budowę (BK-804).

Kanałem są pliki zbiorcze GUNB RWDZ zaimportowane do bazy (``contract_status=confirmed``); wynik zawsze niesie urzędowy link
do wyszukiwarki GUNB, ograniczenia i informację, że brak dokumentów w plikach nie oznacza braku pozwoleń. Rekordy mają odrębne
rodzaje dokumentu i statusy (plik decyzji nie rozróżnia pozwolenia, odmowy ani uchylenia — status ``registered``) oraz metodę
dopasowania z pewnością; pola osobowe (inwestor, projektant) i tekst wolny nie istnieją w kontrakcie. Opis pokrycia (które pliki,
jak świeże) jest częścią wyniku.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.permits import (
    OFFICIAL_SEARCH_URL,
    PERMITS_INTERPRETATION_NOTE,
    PERMITS_LIMITATIONS,
)
from app.schemas.source import SourceMetadata

# 1.0 (BK-804): sekcja ``permits`` — rekordy dokumentów z jawną metodą dopasowania; domyślnie research/unavailable.
# 1.1: kanał potwierdzony (pliki CSV GUNB w bazie): kategoria, zakres, kubatura, numer decyzji, data wpływu, opis pokrycia plików.
PERMITS_RESULT_SCHEMA_VERSION = "1.1"
PermitsStatus = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]


class PermitItem(BaseModel):
    permit_id: str
    authority: str
    document_kind: Literal["application", "decision", "notification"]
    document_kind_label: str
    status: str
    status_label: str
    document_date: date | None = None
    parcel_identifier: str | None = None
    location: str | None = None
    official_url: str | None = None
    match_method: Literal["parcel_id", "address_candidate", "geometry_candidate"]
    confidence: Literal["high", "low"]
    match_note: str
    filed_date: date | None = None
    decision_number: str | None = None
    category: str | None = Field(default=None, description="Kategoria obiektu budowlanego (liczba rzymska I–XXX wg załącznika do Prawa budowlanego).")
    project_type: str | None = None
    scope: str | None = Field(default=None, description="Rodzaj zamierzenia ze słownika pliku (budowa, rozbudowa, rozbiórka…).")
    volume_m3: float | None = Field(default=None, gt=0, description="Kubatura [m³]; brak wartości to null, nigdy 0.")

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.match_method != "parcel_id" and self.confidence != "low":
            raise ValueError("Adres i geometria dają wyłącznie kandydata o niskiej pewności.")
        if self.match_method == "parcel_id" and self.confidence != "high":
            raise ValueError("Zgodny identyfikator działki to pewne powiązanie.")
        return self


class PermitCoverageItem(BaseModel):
    """Plik GUNB użyty w odpowiedzi: skąd pochodzi i jak świeży jest."""

    partition_key: str
    label: str
    source_file: str
    source_last_modified: datetime | None = Field(default=None, description="Czas wygenerowania pliku przez GUNB (Last-Modified).")
    imported_at: datetime
    rows_stored: int = Field(ge=0)
    latest_document_date: date | None = None


class PermitsResult(BaseModel):
    schema_version: str = PERMITS_RESULT_SCHEMA_VERSION
    status: PermitsStatus
    reason_code: str | None = None
    contract_status: Literal["research", "confirmed"] = "research"
    research_report: str = "docs/data_sources/building_permits.md"
    official_url: str = OFFICIAL_SEARCH_URL
    items: list[PermitItem] = Field(default_factory=list)
    documents_total: int = Field(default=0, ge=0, description="Liczba dokumentów działki w plikach (items może być obcięte).")
    coverage: list[PermitCoverageItem] = Field(default_factory=list)
    missing_partitions: list[str] = Field(default_factory=list, description="Pliki, których nie zaimportowano (wynik jest wtedy niepełny).")
    limitations: list[str] = Field(default_factory=lambda: list(PERMITS_LIMITATIONS))
    source: SourceMetadata | None = None
    interpretation_note: str = PERMITS_INTERPRETATION_NOTE
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.status != "available" and self.items:
            raise ValueError("Rekordy mogą występować tylko przy statusie available.")
        if self.status == "available" and not self.items:
            raise ValueError("Wynik available wymaga co najmniej jednego rekordu.")
        if self.status != "available" and self.status != "no_match" and not self.reason_code:
            raise ValueError("Brak wyniku wymaga reason_code.")
        return self
