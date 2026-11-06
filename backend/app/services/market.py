"""Mapowanie wyniku kontekstu rynku (RCN) na kontrakt API i bezpieczny odczyt historyczny (BK-802)."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import ValidationError

from app.modules.analysis.application.market import MarketOutcome
from app.modules.analysis.domain.market import (
    MARKET_SOURCE_ID,
    REASON_NOT_RECORDED,
    REASON_UNEXPECTED_ERROR,
    GroupResult,
)
from app.schemas.analyze import WarningMessage
from app.schemas.market import MarketGroup, MarketQueryInfo, MarketResult, MarketStatistics
from app.schemas.source import SourceMetadata

SOURCE_NAME = "Rejestr Cen Nieruchomości (usługa WFS GUGiK)"
SOURCE_VERSION = "specyfikacja usług: Dz. U. 2026 poz. 1094, zał. 2"
_AVAILABLE_CONFIDENCE = 0.7


def _source(outcome: MarketOutcome) -> SourceMetadata:
    available = outcome.status in {"available", "no_match"}
    return SourceMetadata(
        source_id=MARKET_SOURCE_ID,
        source_name=SOURCE_NAME,
        source_version=SOURCE_VERSION,
        source_url=outcome.source_url,
        fetched_at=outcome.fetched_at,
        artifact_sha256=outcome.artifact_sha256,
        confidence=_AVAILABLE_CONFIDENCE if available else 0.0,
        manual_review_required=True,
        data_as_of_reason="Usługa RCN nie podaje daty zestawu danych; podano okres obserwacji (data dokumentu).",
    )


def missing_market(status: str = "unknown", reason: str = REASON_NOT_RECORDED) -> MarketResult:
    """Sekcja bez danych: zapis sprzed BK-802 (``unknown``) albo błąd (``unavailable``) — nigdy „pusty rynek”."""
    source = None
    if status != "unknown":
        source = SourceMetadata(
            source_id=MARKET_SOURCE_ID, source_name=SOURCE_NAME, confidence=0.0, manual_review_required=True
        )
    return MarketResult(
        status=status,  # type: ignore[arg-type]
        reason_code=reason,
        source=source,
        warnings=["Kontekstu rynku nie ustalono. Brak danych nie oznacza braku transakcji ani ceny równej zero."],
    )


def market_from_snapshot(raw: dict[str, Any] | None) -> MarketResult:
    if raw is None:
        return missing_market()
    try:
        return MarketResult.model_validate(raw)
    except ValidationError:
        return missing_market("unavailable", "SNAPSHOT_SCHEMA_INVALID")


def _group(item: GroupResult) -> MarketGroup:
    stats = item.statistics
    return MarketGroup(
        kind=item.kind,
        label=item.label,
        denominator=item.denominator,
        transaction_count=item.transaction_count,
        free_market_count=item.free_market_count,
        priced_count=item.priced_count,
        excluded=dict(item.excluded),
        non_market=dict(item.non_market),
        period_start=item.period_start,
        period_end=item.period_end,
        median_area_sqm=item.median_area_sqm,
        statistics=(
            MarketStatistics(
                median=stats.median, q1=stats.q1, q3=stats.q3, minimum=stats.minimum, maximum=stats.maximum
            )
            if stats is not None
            else None
        ),
        hidden_reason=item.hidden_reason,
        min_sample_size=item.min_sample_size,
    )


def build_market_result(
    outcome: MarketOutcome, *, kinds: list[str], radius_m: float, window_months: int, reference_date: date
) -> MarketResult:
    warnings: list[str] = []
    groups: list[MarketGroup] = []
    query: MarketQueryInfo | None = None
    raw = duplicates = old = 0
    for analysis in outcome.analyses:
        groups.extend(_group(item) for item in analysis.groups)
        raw += analysis.raw_rows
        duplicates += analysis.duplicates_collapsed
        old += analysis.old_versions_dropped
        if analysis.unit_inferred:
            warnings.append(
                f"Powierzchnie gruntu przeliczono na m²; jednostka źródła ustalona z geometrii odpowiedzi: {analysis.source_unit} "
                "(katalog zakłada ha) — usługa RCN agreguje źródła powiatowe o różnych jednostkach."
            )
        query = MarketQueryInfo(
            radius_m=radius_m,
            window_months=window_months,
            window_start=analysis.query.window_start,
            window_end=reference_date,
            kinds=kinds,
        )
    if outcome.status not in {"available", "no_match"}:
        # Wynik niepewny (np. niezgodność jednostek) nie niesie statystyk ani liczności — nie udajemy pomiaru.
        groups, query, raw, duplicates, old = [], None, 0, 0, 0
    if outcome.status != "available":
        warnings.append("Kontekstu rynku nie ustalono dla tej działki. Brak danych nie oznacza braku transakcji ani ceny 0.")
    elif any(group.statistics is None for group in groups):
        warnings.append("Przy małej próbie statystyki cen są ukryte — liczebność nie pozwala na rzetelną ocenę.")
    return MarketResult(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code,
        query=query,
        groups=groups,
        raw_rows=raw,
        duplicates_collapsed=duplicates,
        old_versions_dropped=old,
        same_parcel_transactions=outcome.same_parcel_transactions,
        source_area_units=dict(outcome.source_area_units),
        source=_source(outcome),
        warnings=list(dict.fromkeys(warnings)),
    )


# Przyczyny, przy których usługa była faktycznie odpytana (nieudana próba też jest provenance); bez próby (sekcja wyłączona,
# brak kontraktu, zapis sprzed sekcji, wielokąt) źródło nie trafia na listę źródeł analizy.
_ATTEMPTED_REASONS = frozenset(
    {"MARKET_SERVICE_TIMEOUT", "MARKET_SERVICE_ERROR", "MARKET_CONTRACT_MISMATCH", "MARKET_RESULT_LIMIT_EXCEEDED"}
)


def market_sources(result: MarketResult | None) -> list[SourceMetadata]:
    """Źródło rynku na liście źródeł analizy tylko, gdy usługa została odpytana (``fetched_at`` albo nieudana próba)."""
    if result is None or result.source is None:
        return []
    if result.source.fetched_at is not None or result.reason_code in _ATTEMPTED_REASONS:
        return [result.source]
    return []


def market_warnings(result: MarketResult) -> list[WarningMessage]:
    """Ostrzeżenie tylko przy awarii usługi; brak pokrycia i brak kontraktu są stałymi stanami sekcji."""
    if result.status != "unavailable" and result.reason_code != REASON_UNEXPECTED_ERROR:
        return []
    return [
        WarningMessage(
            code=f"MARKET_{result.reason_code or 'UNAVAILABLE'}",
            message="Nie udało się odczytać kontekstu rynku (RCN). Brak danych nie oznacza braku transakcji.",
            severity="warning",
            source_name=MARKET_SOURCE_ID,
        )
    ]
