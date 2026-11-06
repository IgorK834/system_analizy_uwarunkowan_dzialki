"""Wersjonowany kontrakt kontekstu rynku nieruchomości z RCN (BK-802).

Kontrakt opisuje obserwacje z okresu i próby, nie wycenę działki. Nie ma pól na strony transakcji, notariusza, numery
dokumentów, opisy i adresy (test własności po schemacie: ``tests/test_no_personal_data.py``). ``null`` oznacza brak
wartości (nie ustalono), nigdy zero: statystyki są ``null``, gdy próba jest mniejsza niż ``min_sample_size`` — z kodem
powodu w ``hidden_reason``.
"""

from __future__ import annotations

from datetime import date
from typing import Literal, Self

from pydantic import AliasChoices, BaseModel, Field, model_validator

from app.modules.analysis.domain.market import (
    AREA_UNIT,
    CURRENCY,
    MARKET_INTERPRETATION_NOTE,
    MARKET_PERSONAL_DATA_POLICY,
    MIN_SAMPLE_SIZE,
    PRICE_BASIS,
    PRICE_UNIT_LABEL,
    QUANTILE_METHOD,
)
from app.schemas.source import SourceMetadata

# 1.0 (BK-802): sekcja ``market`` — statystyki cen jednostkowych transakcji z RCN w jawnym oknie, promieniu i rodzaju.
# 1.1: jedna jednostka powierzchni wyniku — m² (``area_unit``); jednostka źródła (ha/m2) tylko jako ślad (``source_area_units``),
#      mediana powierzchni próby (``median_area_sqm``). Zapisane snapshoty 1.0 czytają się dalej (alias ``area_units``).
MARKET_RESULT_SCHEMA_VERSION = "1.1"

MarketStatus = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]


class MarketQueryInfo(BaseModel):
    """Jawne parametry zapytania — razem z wynikiem są zapisane w snapshocie."""

    radius_m: float = Field(gt=0, description="Promień od granicy działki [m] (odległość geometrii od geometrii).")
    window_months: int = Field(gt=0, description="Okno czasu wstecz od daty odniesienia [miesiące kalendarzowe].")
    window_start: date
    window_end: date = Field(description="Data odniesienia (dzień analizy); transakcje późniejsze są odrzucane.")
    kinds: list[str] = Field(description="Rodzaje nieruchomości objęte zapytaniem.")
    currency: Literal["PLN"] = CURRENCY  # type: ignore[assignment]
    price_basis: Literal["brutto"] = PRICE_BASIS  # type: ignore[assignment]
    price_unit: str = PRICE_UNIT_LABEL
    quantile_method: str = QUANTILE_METHOD
    date_basis: str = "data sporządzenia dokumentu (DOK_DATA)"


class MarketStatistics(BaseModel):
    median: float = Field(gt=0, description="Mediana ceny jednostkowej [PLN/m²].")
    q1: float = Field(gt=0, description="Pierwszy kwartyl [PLN/m²].")
    q3: float = Field(gt=0, description="Trzeci kwartyl [PLN/m²].")
    minimum: float = Field(gt=0)
    maximum: float = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if not self.minimum <= self.q1 <= self.median <= self.q3 <= self.maximum:
            raise ValueError("Statystyki muszą spełniać min ≤ Q1 ≤ mediana ≤ Q3 ≤ max.")
        return self


class MarketGroup(BaseModel):
    kind: str
    label: str
    denominator: str = Field(description="Powierzchnia, przez którą dzielono cenę (mianownik ceny jednostkowej).")
    transaction_count: int = Field(ge=0, description="Obserwacje (transakcja × nieruchomość) po deduplikacji.")
    free_market_count: int = Field(ge=0)
    priced_count: int = Field(ge=0, description="Liczność próby cen jednostkowych (wolny rynek, właściwy mianownik).")
    excluded: dict[str, int] = Field(default_factory=dict, description="Obserwacje wolnego rynku bez ceny jednostkowej, wg kodu.")
    non_market: dict[str, int] = Field(default_factory=dict, description="Transakcje inne niż wolny rynek, wg rodzaju.")
    period_start: date | None = None
    period_end: date | None = None
    statistics: MarketStatistics | None = None
    median_area_sqm: float | None = Field(
        default=None, gt=0, description="Mediana powierzchni mianownika próby cen [m²]; ukryta razem ze statystykami (próba < min_sample_size)."
    )
    hidden_reason: str | None = None
    min_sample_size: int = MIN_SAMPLE_SIZE

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.statistics is None and self.median_area_sqm is not None:
            raise ValueError("Mediana powierzchni próby jest ukrywana razem ze statystykami.")
        if self.statistics is not None and self.priced_count < self.min_sample_size:
            raise ValueError("Statystyki wymagają próby nie mniejszej niż min_sample_size.")
        if self.statistics is None and self.priced_count >= self.min_sample_size:
            raise ValueError("Próba wystarczająca do statystyk nie może ich ukrywać.")
        if self.statistics is None and not self.hidden_reason:
            raise ValueError("Ukryte statystyki wymagają hidden_reason.")
        if self.priced_count > self.free_market_count or self.free_market_count > self.transaction_count:
            raise ValueError("Liczności muszą spełniać priced ≤ free_market ≤ transakcje.")
        return self


class MarketResult(BaseModel):
    schema_version: str = MARKET_RESULT_SCHEMA_VERSION
    status: MarketStatus
    reason_code: str | None = None
    query: MarketQueryInfo | None = None
    groups: list[MarketGroup] = Field(default_factory=list)
    raw_rows: int = Field(default=0, ge=0, description="Wiersze zwrócone przez usługę przed deduplikacją i filtrami.")
    duplicates_collapsed: int = Field(default=0, ge=0)
    old_versions_dropped: int = Field(default=0, ge=0)
    same_parcel_transactions: int = Field(default=0, ge=0, description="Transakcje na tej działce — poza statystyką, tylko liczba.")
    area_unit: Literal["m2"] = AREA_UNIT  # type: ignore[assignment]
    source_area_units: dict[str, str] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("source_area_units", "area_units"),
        description=(
            "Jednostka powierzchni gruntu w odpowiedzi usługi RCN per rodzaj (ha/m2) — ślad pochodzenia; wszystkie powierzchnie "
            "w wyniku są przeliczone na m² (area_unit)."
        ),
    )
    source: SourceMetadata | None = None
    personal_data_policy: str = MARKET_PERSONAL_DATA_POLICY
    interpretation_note: str = MARKET_INTERPRETATION_NOTE
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.status in {"available", "no_match"} and self.query is None:
            raise ValueError("Wynik z danymi wymaga jawnych parametrów zapytania.")
        if self.status != "available" and any(group.statistics is not None for group in self.groups):
            raise ValueError("Statystyki mogą występować tylko przy statusie available.")
        if self.status not in {"available"} and not self.reason_code:
            raise ValueError("Brak wyniku wymaga reason_code.")
        if self.status != "unknown" and self.source is None:
            raise ValueError("Sekcja wymaga provenance źródła.")
        return self
