"""Rzut wyniku analizy na porównywalne sekcje (#347, ADR-068).

Obserwowanie działki porównuje nowy wynik z poprzednim **sekcja po sekcji**. Rzut sekcji składa się z

* ``status`` — stan rozstrzygalności: ``available|no_match|no_coverage`` (źródło odpowiedziało) albo
  ``unavailable|unknown|error`` (źródło nie odpowiedziało / sekcji nie policzono). Ten drugi stan **nigdy** nie jest zmianą
  planistyczną: diff go pomija i zachowuje poprzedni stan (patrz ``diff.py``);
* ``data`` — wartości sekcji bez pól technicznych (czasy pobrania, identyfikatory żądań, geometrie, dowody parsera,
  numer stanu rejestru POG itp.), które zmieniają się bez zmiany stanu prawnego lub przyrodniczego działki.

Wejściem jest słownik z ``AnalyzeResponse.model_dump(mode="json")`` — moduł nie zależy od schematów aplikacji, więc
zmiana pól odpowiedzi nie łamie architektury (nowe pola trafiają do rzutu automatycznie, o ile nie są na liście ``DROP_KEYS``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Final

PROJECTION_VERSION: Final[int] = 1
"""Wersja kształtu rzutu; baseline w innej wersji jest budowany od nowa (bez raportowania zmian)."""

STATUS_AVAILABLE: Final[str] = "available"
UNDECIDABLE_STATUSES: Final[frozenset[str]] = frozenset({"unavailable", "unknown", "error"})

# Klucze usuwane z rzutu na każdym poziomie: czasy, identyfikatory techniczne, dowody, geometrie, opisy generowane.
DROP_KEYS: Final[frozenset[str]] = frozenset(
    {
        "source",
        "sources",
        "warnings",
        "evidence",
        "parameters",
        "parameter_statuses",
        "descriptive_provisions",
        "legal_status_evidence",
        "coverage_evidence",
        "raw_attributes",
        "presentation_style",
        "registry_state_id",
        "data_release_id",
        "data_release_ids",
        "artifact_sha256",
        "gml_url_verified",
        "card_url_verified",
        "contract_version",
        "schema_version",
        "access_token",
        "request_id",
        "analysis_id",
        "analyzed_at",
        "retrieved_at",
        "fetched_at",
        "evaluated_at",
        "checked_at",
        "generated_at",
        "status_confirmed_at",
        "data_availability",
        "label",
        "message",
        "headline",
        "geometry_geojson",
        "intersection_geojson",
        "boundary_geojson",
        "network_geometry_geojson",
        "protection_zone_geojson",
        "buildable_area_geojson",
        "intersection_wkt",
        "geometry",
        "geojson",
        "zone_id",
        "manual_selection",
        "boundary",
        "preliminary_assessment",
        "compatibility_assessment",
        "freshness",
    }
)

DEFAULT_SECTIONS: Final[tuple[str, ...]] = (
    "parcel",
    "mpzp",
    "pog",
    "risk_flood",
    "risk_nature",
    "landslides",
    "geology",
    "heritage",
    "power_lines",
    "road_context",
    "neighbour_buildings",
)

SECTION_LABELS: Final[Mapping[str, str]] = {
    "parcel": "Działka (geometria i pole)",
    "mpzp": "Miejscowy plan (MPZP)",
    "pog": "Plan ogólny gminy (POG)",
    "risk_flood": "Zagrożenie powodziowe",
    "risk_nature": "Formy ochrony przyrody",
    "terrain": "Rzeźba terenu",
    "land_cover": "Pokrycie terenu",
    "road_context": "Dostęp do drogi (BDOT10k)",
    "neighbour_buildings": "Zabudowa sąsiednia",
    "power_lines": "Linie energetyczne",
    "landslides": "Osuwiska i ruchy masowe",
    "geology": "Geologia i wody podziemne",
    "heritage": "Zabytki i ochrona archeologiczna",
    "egib": "Dane ewidencyjne (EGiB)",
    "market": "Transakcje (RCN)",
    "accessibility": "Dostępność usług",
    "permits": "Pozwolenia na budowę",
    "additional_constraints": "Dodatkowe uwarunkowania",
}

SECTION_TOPICS: Final[Mapping[str, str]] = {
    "parcel": "parcel",
    "mpzp": "planning",
    "pog": "planning",
    "risk_flood": "risk",
    "risk_nature": "risk",
    "landslides": "risk",
    "geology": "risk",
    "heritage": "risk",
}
"""Temat sekcji dla listy zmian: ``planning`` (MPZP/POG), ``risk``, ``parcel``; reszta to ``context``."""

_GENERIC_SECTIONS: Final[frozenset[str]] = frozenset(
    {
        "terrain",
        "land_cover",
        "road_context",
        "neighbour_buildings",
        "power_lines",
        "landslides",
        "geology",
        "heritage",
        "egib",
        "market",
        "accessibility",
        "permits",
        "additional_constraints",
    }
)

KNOWN_SECTIONS: Final[tuple[str, ...]] = tuple(SECTION_LABELS)


def topic_of(section: str) -> str:
    return SECTION_TOPICS.get(section, "context")


def parse_sections(raw: str | Sequence[str] | None) -> tuple[str, ...]:
    """Lista sekcji z ustawienia (``a,b,c``); nieznane nazwy są odrzucane, pusta lista daje domyślny zestaw."""
    if raw is None:
        return DEFAULT_SECTIONS
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    chosen = tuple(dict.fromkeys(item.strip() for item in items if item.strip() in SECTION_LABELS))
    return chosen or DEFAULT_SECTIONS


def strip_volatile(value: Any) -> Any:
    """Usuwa pola techniczne (``DROP_KEYS``) rekurencyjnie; wartości ``None`` zostają (``null`` ≠ 0)."""
    if isinstance(value, dict):
        return {key: strip_volatile(item) for key, item in value.items() if key not in DROP_KEYS}
    if isinstance(value, list):
        return [strip_volatile(item) for item in value]
    return value


def _entry(status: str | None, data: Any) -> dict[str, Any]:
    """Wpis sekcji; ``status`` rzutu jest osobnym polem, więc nie powtarzamy go w ``data`` (jedna zmiana = jeden wpis)."""
    cleaned = strip_volatile(data)
    if isinstance(cleaned, dict):
        cleaned = {key: value for key, value in cleaned.items() if key != "status"}
    return {"status": status if isinstance(status, str) and status else "unknown", "data": cleaned}


def _as_dict(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _parcel(response: Mapping[str, Any]) -> dict[str, Any]:
    parcel = _as_dict(response.get("parcel"))
    if parcel is None:
        return _entry("unknown", None)
    data = {"parcel_identifier": parcel.get("parcel_identifier"), "metrics": parcel.get("metrics")}
    return _entry("available", data)


def _mpzp(response: Mapping[str, Any]) -> dict[str, Any]:
    status = _as_dict(response.get("mpzp_status"))
    discovery = _as_dict(response.get("mpzp_discovery")) or {}
    if status is None:
        # Zapis sprzed AU-103 nie ma rozłącznego stanu MPZP: nie wiemy, więc nie porównujemy.
        return _entry("unknown", None)
    data = {
        "reason_code": status.get("reason_code"),
        "channel_agreement": status.get("channel_agreement"),
        "zones": response.get("mpzp_zones") or [],
        "acts": response.get("mpzp_acts") or [],
        "selected_act": discovery.get("selected_act"),
    }
    # Tylko gdy reguła zadziałała: brak klucza nie tworzy różnicy względem zapisów sprzed reguły.
    dominant = (_as_dict(status.get("document_selection")) or {}).get("dominant_act")
    if dominant:
        data["dominant_act"] = dominant
    return _entry(status.get("status"), data)


def _pog(response: Mapping[str, Any]) -> dict[str, Any]:
    pog = _as_dict(response.get("pog"))
    if pog is None:
        return _entry("unknown", None)
    if pog.get("data_availability") == "unavailable":
        return _entry("unavailable", pog)
    coverage = pog.get("coverage_status")
    if coverage in (None, "unknown"):
        return _entry("unknown", pog)
    return _entry("available", pog)


def _risk(name: str) -> Callable[[Mapping[str, Any]], dict[str, Any]]:
    def build(response: Mapping[str, Any]) -> dict[str, Any]:
        sections = [item for item in (response.get("risk_sections") or []) if isinstance(item, dict)]
        section = next((item for item in sections if item.get("section") == name), None)
        if section is None:
            return _entry("unknown", None)
        features = [
            item for item in (response.get("risks") or []) if isinstance(item, dict) and item.get("section") == name
        ]
        details = {key: value for key, value in section.items() if key != "status"}
        return _entry(section.get("status"), {"section": details, "features": features})

    return build


def _generic(key: str) -> Callable[[Mapping[str, Any]], dict[str, Any]]:
    def build(response: Mapping[str, Any]) -> dict[str, Any]:
        value = _as_dict(response.get(key))
        if value is None:
            return _entry("unknown", None)  # sekcji nie policzono (wyłączona albo zapis sprzed sekcji)
        return _entry(value.get("status"), value)

    return build


_BUILDERS: Final[Mapping[str, Callable[[Mapping[str, Any]], dict[str, Any]]]] = {
    "parcel": _parcel,
    "mpzp": _mpzp,
    "pog": _pog,
    "risk_flood": _risk("flood"),
    "risk_nature": _risk("nature"),
    **{key: _generic(key) for key in _GENERIC_SECTIONS},
}


def build_projections(response: Mapping[str, Any], sections: Sequence[str]) -> dict[str, dict[str, Any]]:
    """Rzut wyniku analizy na wskazane sekcje: ``{klucz: {"status": ..., "data": ...}}``."""
    return {key: _BUILDERS[key](response) for key in sections if key in _BUILDERS}
