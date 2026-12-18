"""Sekcja raportu PDF: common (wydzielone z report.py, #334)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable
from app.core.report_config import describe_confidence
from app.modules.reporting.domain.sections import NOT_SPECIFIED
from app.schemas.analyze import AnalyzeResponse
from app.schemas.source import SourceMetadata, WarningMessage
from app.shared.labels import label as labels_label
from app.shared.model_reading import is_model_reading
from app.shared.data_quality import reason_label_pl

@dataclass(frozen=True)
class AnalysisRecordMeta:
    """Metadane wiersza analizy spoza kontraktu API (wersje, wydania)."""

    result_contract_version: str | None = None
    data_release_ids: tuple[int, ...] = ()
    cache_signature: str | None = None


_ANALYSIS_STATUS_LABELS: dict[str, str] = {
    "complete": "analiza kompletna — wszystkie sekcje w zakresie sprawdzono",
    "partial": "analiza częściowa — nie wszystkie sekcje w zakresie sprawdzono (szczegóły: pasek kompletności)",
    "waiting_for_user_input": "analiza wstrzymana — wymaga symbolu strefy MPZP",
    "waiting_for_zone_symbol": "analiza wstrzymana — wymaga symbolu strefy MPZP",
    "failed": "analiza zakończona błędem",
}


def _has_model_reading(response: AnalyzeResponse) -> bool:
    return any(is_model_reading(parameter) for zone in response.mpzp_zones for parameter in zone.parameters)


# --- 9. Źródła i provenance --------------------------------------------------------


def _reason_labels(codes: Iterable[str]) -> str | None:
    """Czytelna lista przyczyn (etykiety ze wspólnego słownika) albo ``None`` bez przyczyn."""
    return "; ".join(reason_label_pl(code) for code in codes) or None


def _source_context(source: SourceMetadata) -> dict[str, Any]:
    return {
        "source_name": labels_label("source", source.source_name),
        "source_id": source.source_id,
        "source_version": source.source_version,
        "source_url": source.source_url,
        "data_release_id": source.data_release_id,
        "act_version": source.act_version,
        "artifact_sha256": source.artifact_sha256,
        "fetched_at": _format_datetime(source.fetched_at) if source.fetched_at else None,
        "response_status": (str(source.response_status) if source.response_status is not None else "brak danych"),
        "confidence_pct": _format_percent(source.confidence * 100.0),
        "confidence_label": describe_confidence(source.confidence, source.manual_review_required),
        "manual_review_required": source.manual_review_required,
    }


def _source_brief(source: SourceMetadata | None) -> dict[str, Any] | None:
    if source is None:
        return None
    return {
        "name": labels_label("source", source.source_name),
        "fetched_at": _format_datetime(source.fetched_at) if source.fetched_at else None,
        "response_status": source.response_status,
        "release": source.data_release_id,
        "version": source.source_version,
        "sha256": source.artifact_sha256,
        "confidence": _confidence_context(source),
    }


def _code_labels(codes: Iterable[str]) -> list[str]:
    """Etykiety kodów zgrupowanego ostrzeżenia bez powtórzeń; zastępcza etykieta „bez opisu” tylko, gdy nie ma żadnej innej."""
    fallback = labels_label("reason", None)
    unique = list(dict.fromkeys(labels_label("reason", code) for code in codes))
    return [item for item in unique if item != fallback] or unique


def _warning_context(warning: WarningMessage) -> dict[str, Any]:
    return {
        "code": warning.code,
        "message": warning.message,
        "severity": warning.severity,
        "severity_label": labels_label("warning_severity", warning.severity),
        "source_name": warning.source_name,
        "sections": [labels_label("source", name) for name in warning.sections],
        "labels": _code_labels(warning.codes),
        "label": labels_label("reason", warning.code),
    }


def _confidence_context(source: SourceMetadata | None) -> dict[str, Any] | None:
    if source is None:
        return None
    return {
        "pct": _format_percent(source.confidence * 100.0),
        "label": describe_confidence(source.confidence, source.manual_review_required),
        "manual_review_required": source.manual_review_required,
    }


# --- Formatowanie (pl-PL; null → „nie określono”, 0 renderowane liczbowo) -----------


def _format_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.strftime("%d.%m.%Y %H:%M")


def _format_iso(value: str) -> str:
    try:
        return _format_datetime(datetime.fromisoformat(value)) or value
    except ValueError:
        return value


def _format_date(value: date | None) -> str | None:
    if value is None:
        return None
    return value.strftime("%d.%m.%Y")


def _format_number(value: float | None, decimals: int = 2) -> str | None:
    """Liczba ze spacją jako separatorem tysięcy i przecinkiem dziesiętnym."""
    if value is None:
        return None
    formatted = f"{value:,.{decimals}f}"
    return formatted.replace(",", " ").replace(".", ",")


def _format_trimmed(value: float | None, max_decimals: int = 3) -> str | None:
    """Liczba bez zbędnych zer (112.3 → 112,3; 0.0 → 0), pl-PL."""
    if value is None:
        return None
    formatted = _format_number(value, decimals=max_decimals) or ""
    if "," in formatted:
        formatted = formatted.rstrip("0").rstrip(",")
    return "0" if formatted in {"-0", ""} else formatted


def _format_percent(value: float | None) -> str | None:
    if value is None:
        return None
    return f"{_format_number(value, decimals=1)}%"


def _area(value: float | None) -> str:
    """Pole z dokładnością prezentacji 0,01 m² (dane źródłowe bez zmian)."""
    return f"{_format_number(value, 2)} m²" if value is not None else NOT_SPECIFIED


def _share(value: float | None) -> str:
    """Udział z dokładnością 0,01% — bez korekty zaokrągleń do sumy 100%."""
    return f"{_format_number(value, 2)}%" if value is not None else NOT_SPECIFIED


def _meters(value: float | None, decimals: int | None = None) -> str:
    if value is None:
        return NOT_SPECIFIED
    number = _format_number(value, decimals) if decimals is not None else _format_trimmed(value)
    return f"{number} m"


def _unit_suffix(unit: str | None) -> str:
    if not unit:
        return ""
    return unit if unit == "%" else f" {unit}"


def _shares_sum(values: list[float | None]) -> dict[str, str] | None:
    """Suma udziałów wierszy i odchylenie od 100% w punktach procentowych."""
    known = [value for value in values if value is not None]
    if len(known) < 2:
        return None
    total = sum(known)
    deviation = round(total - 100.0, 2)
    sign = "" if deviation == 0 else "+" if deviation > 0 else chr(0x2212)
    return {
        "total": _share(total),
        "deviation": f"{sign}{_format_number(abs(deviation), 2)}" + chr(0xA0) + "pp",
        "complete": len(known) == len(values),
    }


def _sentence(text: str) -> str:
    """Pierwsza litera wielka, jedna kropka na końcu (bez „..”)."""
    text = text.strip().rstrip(".")
    return (text[:1].upper() + text[1:] + ".") if text else text


def _format_bool(value: bool) -> str:
    return "tak" if value else "nie"


def _plural(count: int, one: str, few: str, many: str) -> str:
    if count == 1:
        return one
    if count % 10 in {2, 3, 4} and count % 100 not in {12, 13, 14}:
        return few
    return many
