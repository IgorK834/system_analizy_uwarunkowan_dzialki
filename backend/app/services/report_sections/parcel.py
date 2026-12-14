"""Sekcja raportu PDF: parcel (wydzielone z report.py, #334)."""

from __future__ import annotations

from typing import Any, Final
from app.modules.reporting.domain.sections import NOT_SPECIFIED
from app.schemas.analyze import BoundaryPointsTable, AnalyzeResponse
from app.schemas.area import AreaComposition, AreaPartLayer
from app.schemas.egib import EgibResult
from app.schemas.accessibility import AccessibilityResult
from app.schemas.additional import AdditionalConstraintsResult
from app.schemas.permits import PermitsResult
from app.schemas.market import MarketResult
from app.services.geometry import (
    RECTANGLE_DEFINITION,
    SHAPE_FACTOR_DEFINITION,
    SHAPE_FACTOR_FORMULA,
)
from app.shared.labels import label as labels_label
from app.shared.data_quality import reason_label_pl
from app.services.report_sections.common import (
    _area,
    _format_bool,
    _format_datetime,
    _format_number,
    _meters,
    _share,
    _source_brief,
)

# --- 1. Identyfikacja i geometria ------------------------------------------------


# W PDF tabela wierzchołków jest skrócona (obrys z ULDK bywa bardzo długi); pełna lista jest w plikach do pobrania.
PDF_BOUNDARY_ROWS = 40

_PART_LAYER_REASONS: Final[dict[str, str]] = {
    "ZONES_NOT_ESTABLISHED": "stref nie ustalono",
    "ZONES_WITHOUT_GEOMETRY": "strefy bez geometrii wektorowej — rozbicia nie wyznaczono",
    "SECTION_NOT_AVAILABLE": "sekcja niedostępna",
    "BREAKDOWN_FAILED": "obliczenie rozbicia nie powiodło się",
    "BREAKDOWN_NOT_COMPUTED": "rozbicia nie wyliczono",
}
_GEOMETRY_STATE_LABELS: Final[dict[str, str]] = {
    "valid": "geometria poprawna (OGC)",
    "repaired": "geometria naprawiona przed obliczeniami (wymaga weryfikacji)",
}


def _parcel_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    parcel = response.parcel
    if parcel is None:
        return None
    metrics = parcel.metrics
    return {
        "identifier": parcel.parcel_identifier,
        "source": _source_brief(parcel.source),
        "area": _composition_context(response.area_composition),
        "rows": [
            ("Pole powierzchni działki", _area(metrics.area_sqm), "computed"),
            ("Pole powierzchni działki [ha]", f"{_format_number(metrics.area_ha, 4)} ha", "computed"),
            ("Obwód", _meters(metrics.perimeter_m, 2), "computed"),
            ("Długość (dłuższy bok minimalnego prostokąta obrysu)", _meters(metrics.length_m, 2), "computed"),
            ("Szerokość (krótszy bok minimalnego prostokąta obrysu)", _meters(metrics.width_m, 2), "computed"),
            (
                f"Współczynnik kształtu ({SHAPE_FACTOR_FORMULA})",
                _format_number(metrics.shape_factor, 4) or NOT_SPECIFIED,
                "computed",
            ),
            ("Geometria poprawna (OGC)", _format_bool(metrics.is_valid), "computed"),
            ("Geometria naprawiana przed obliczeniami", _format_bool(metrics.geometry_repaired), "computed"),
            (
                "Szacowany obszar zabudowy po technicznym odsunięciu od granic",
                _area(response.buildable_area_sqm),
                "approximation",
            ),
        ],
        "definitions": [RECTANGLE_DEFINITION, SHAPE_FACTOR_DEFINITION],
        "boundary": _boundary_context(parcel.boundary),
    }


_EGIB_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "dane odczytane",
    "no_match": "usługa nie zwróciła rekordu działki",
    "no_coverage": "brak pokrycia",
    "unavailable": "usługa niedostępna",
    "unknown": "nie ustalono",
}


def _cover_subject(response: AnalyzeResponse) -> str | None:
    parcel = response.parcel
    if parcel is None:
        return None
    composition = response.area_composition
    if composition is None:
        return parcel.parcel_identifier
    name = composition.display_name
    return name if len(name) <= 90 else name[:89] + "…"


def _egib_status_label(status: str, reason: str | None) -> str:
    """Wielokąt użytkownika nie jest działką: sekcja „nie dotyczy”, a nie „brak kontraktu powiatu”."""
    if reason == "EGIB_POLYGON_NOT_A_PARCEL":
        return "nie dotyczy"
    return _EGIB_STATUS_LABELS.get(status, status)


def _egib_context(egib: EgibResult | None) -> dict[str, Any] | None:
    """Tabela 1.5: nieosobowe dane ewidencyjne per działka; pola osobowe nie istnieją w kontrakcie."""
    if egib is None:
        return None
    rows = []
    for item in egib.parcels:
        land_use = "; ".join(
            token.raw if token.recognized else f"{token.raw} (poza słownikiem)" for token in item.land_use
        ) or (item.land_use_raw or NOT_SPECIFIED)
        rows.append(
            {
                "identifier": item.parcel_identifier,
                "status": _egib_status_label(item.status, item.reason_code),
                "reason": reason_label_pl(item.reason_code) if item.reason_code else None,
                "official_area": _area(item.official_area_sqm),
                "geometric_area": _area(item.geometric_area_sqm),
                "difference": _area(item.area_difference_sqm) if item.area_difference_sqm is not None else NOT_SPECIFIED,
                "land_use": land_use,
            }
        )
    return {
        "status": _egib_status_label(egib.status, egib.reason_code),
        "reason": reason_label_pl(egib.reason_code) if egib.reason_code else None,
        "rows": rows,
        "policy": egib.personal_data_policy,
        "note": egib.interpretation_note,
        "warnings": list(egib.warnings),
    }


_MARKET_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "dane odczytane",
    "no_match": "brak transakcji w zakresie zapytania",
    "no_coverage": "brak pokrycia rejestru",
    "unavailable": "usługa niedostępna",
    "unknown": "nie ustalono",
}
_MARKET_EXCLUSIONS: Final[dict[str, str]] = {
    "MARKET_PARTIAL_SHARE": "udział ułamkowy",
    "MARKET_NO_DENOMINATOR_AREA": "brak powierzchni właściwej dla rodzaju",
    "MARKET_NO_PROPERTY_PRICE": "brak ceny nieruchomości",
    "MARKET_RIGHT_NOT_OWNERSHIP": "prawo inne niż własność",
    "MARKET_UNIT_WITH_APPURTENANT_PREMISES": "lokal z pomieszczeniami przynależnymi",
    "MARKET_NOT_FREE_MARKET": "poza wolnym rynkiem",
}


def _price(value: float | None) -> str:
    return NOT_SPECIFIED if value is None else f"{round(value):,}".replace(",", " ") + " PLN/m²"


def _market_context(market: MarketResult | None) -> dict[str, Any] | None:
    """Tabela 1.6: kontekst rynku (RCN) — obserwacje z jawnego zakresu, nie wycena; próba <5 ukrywa statystyki."""
    if market is None:
        return None
    rows = []
    for group in market.groups:
        stats = group.statistics
        rows.append(
            {
                "kind": group.label,
                "denominator": group.denominator,
                "transactions": f"{group.transaction_count} (wolny rynek: {group.free_market_count})",
                "sample": f"{group.priced_count} (min. {group.min_sample_size})",
                "period": (
                    NOT_SPECIFIED
                    if group.period_start is None
                    else f"{group.period_start} – {group.period_end}"
                ),
                "median": _price(stats.median) if stats else None,
                "median_area": f"{round(group.median_area_sqm):,} m²".replace(",", " ") if group.median_area_sqm else None,
                "quartiles": f"{_price(stats.q1)} – {_price(stats.q3)}" if stats else None,
                "range": f"{_price(stats.minimum)} – {_price(stats.maximum)}" if stats else None,
                "hidden": (
                    reason_label_pl(group.hidden_reason) if stats is None and group.hidden_reason else None
                ),
                "excluded": [
                    f"{count} × {_MARKET_EXCLUSIONS.get(code, code)}" for code, count in group.excluded.items()
                ],
                "non_market": [f"{count} × {code}" for code, count in group.non_market.items()],
            }
        )
    query = market.query
    return {
        "status": _MARKET_STATUS_LABELS.get(market.status, market.status),
        "reason": reason_label_pl(market.reason_code) if market.reason_code else None,
        "query": (
            f"promień {query.radius_m:g} m od granicy działki; okno {query.window_months} mies. "
            f"({query.window_start} – {query.window_end}, wg daty dokumentu); ceny {query.price_basis} w {query.currency}, "
            f"jednostka {query.price_unit}, wszystkie powierzchnie w m²; kwantyle: {query.quantile_method}"
            if query
            else None
        ),
        "rows": rows,
        "dedup": (
            f"Z rejestru zwrócono {market.raw_rows} wierszy; złączono {market.duplicates_collapsed} powtórzeń tej samej "
            f"nieruchomości i odrzucono {market.old_versions_dropped} starszych wersji transakcji; transakcje na tej "
            f"działce ({market.same_parcel_transactions}) nie wchodzą do statystyk."
            if market.status == "available"
            else None
        ),
        "source": (
            f"{labels_label('source', market.source.source_name)}"
            + (f", pobrano {market.source.fetched_at.date().isoformat()}" if market.source.fetched_at else "")
            if market.source
            else None
        ),
        "policy": market.personal_data_policy,
        "note": market.interpretation_note,
        "warnings": list(market.warnings),
    }


def _market_finding(market: MarketResult | None) -> tuple[str, str | None]:
    if market is None:
        return "Kontekst rynku (RCN): zapis sprzed tej sekcji — nie ustalono", None
    return f"Kontekst rynku (RCN): {_MARKET_STATUS_LABELS.get(market.status, market.status)}", None


_ADDITIONAL_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "dane odczytane lub obliczone",
    "no_match": "brak przecięcia",
    "no_coverage": "brak pokrycia",
    "unavailable": "usługa niedostępna",
    "unknown": "nie ustalono",
    "research": "research — poza wnioskami",
}


def _hours(value: float) -> str:
    whole = int(value)
    return f"{whole} h {round((value - whole) * 60):02d} min"


def _additional_summary(item: Any) -> list[str]:
    lines: list[str] = []
    for hit in item.hydrogeology:
        depth = (
            f"; głębokość {hit.depth_from_m:g}–{hit.depth_to_m:g} m"
            if hit.depth_from_m is not None and hit.depth_to_m is not None
            else ""
        )
        year = f", rok {hit.documentation_year}" if hit.documentation_year else ""
        lines.append(
            f"{hit.layer_label} nr {hit.number or NOT_SPECIFIED} „{hit.name or NOT_SPECIFIED}” ({hit.rank or NOT_SPECIFIED}, "
            f"{hit.documentation_state or NOT_SPECIFIED}{year}): {_area(hit.overlap_sqm)} = {hit.overlap_share_pct:.1f}% działki{depth}"
        )
    if item.forest is not None:
        forest = item.forest
        share = (
            f"{_area(forest.forest_on_parcel_sqm)} ({forest.forest_on_parcel_share_pct:.1f}% działki)"
            if forest.forest_on_parcel_sqm is not None and forest.forest_on_parcel_share_pct is not None
            else NOT_SPECIFIED
        )
        distance = (
            f"{forest.nearest_forest_distance_m:.0f} m" if forest.nearest_forest_distance_m is not None else NOT_SPECIFIED
        )
        lines.append(f"las na działce: {share}; najbliższy las: {distance}")
    if item.sunlight is not None:
        for day in item.sunlight.days:
            ratio = f"{day.tilt_ratio:.2f}".replace(".", ",") if day.tilt_ratio is not None else NOT_SPECIFIED
            lines.append(
                f"{day.label} ({day.date.day:02d}.{day.date.month:02d}): dzień {_hours(day.day_length_h)}, Słońce w południe "
                f"{day.solar_noon_altitude_deg:.1f}°, współczynnik nachylenia {ratio}"
            )
    return lines


def _additional_context(result: AdditionalConstraintsResult | None) -> dict[str, Any] | None:
    """Tabela 1.9: macierz ośmiu klas; klasy research są jawnie wyłączone z wniosków."""
    if result is None:
        return None
    rows = []
    for item in result.categories:
        rows.append(
            {
                "label": item.label,
                "status": _ADDITIONAL_STATUS_LABELS.get(item.status, item.status),
                "reason": reason_label_pl(item.reason_code) if item.reason_code else None,
                "source": item.source_description,
                "unit": item.unit,
                "scale": item.scale_time,
                "contract": item.contract,
                "license": item.license,
                "summary": _additional_summary(item),
                "limits": item.limitations,
                "assumptions": list(item.sunlight.assumptions) if item.sunlight is not None else [],
                "warnings": list(item.warnings),
            }
        )
    return {"rows": rows, "note": result.interpretation_note, "matrix_version": result.matrix_version, "warnings": list(result.warnings)}


def _minutes(seconds: float | None) -> str:
    return NOT_SPECIFIED if seconds is None else f"{seconds / 60:.1f} min".replace(".", ",")


def _accessibility_context(result: AccessibilityResult | None) -> dict[str, Any] | None:
    """Tabela 1.7: dostępność po sieci; czas trasy i odległość w linii prostej są osobnymi kolumnami."""
    if result is None:
        return None
    modes = []
    for mode in result.modes:
        modes.append(
            {
                "label": mode.label,
                "snap": (
                    f"węzeł {mode.snap.node_id}, {mode.snap.distance_m:.0f} m od punktu startu" if mode.snap else NOT_SPECIFIED
                ),
                "isochrones": [
                    f"{iso.minutes} min: {_area(iso.area_sqm)}, {iso.reachable_nodes} węzłów" for iso in mode.isochrones
                ],
                "routes": [
                    {
                        "name": route.name or route.category,
                        "category": route.category,
                        "straight": f"{route.straight_line_m:.0f} m",
                        "duration": _minutes(route.duration_s) if route.reachable else "brak połączenia",
                        "distance": f"{route.distance_m:.0f} m" if route.distance_m is not None else NOT_SPECIFIED,
                    }
                    for route in mode.poi_routes
                ],
                "assumptions": list(mode.assumptions),
            }
        )
    return {
        "status": _ADDITIONAL_STATUS_LABELS.get(result.status, result.status),
        "reason": reason_label_pl(result.reason_code) if result.reason_code else None,
        "versions": (
            f"silnik {result.engine_version}, sieć {result.network_version}, profil {result.profile_version}"
            + (f", punkty usług {result.poi_version}" if result.poi_version else "")
            if result.engine_version
            else None
        ),
        "modes": modes,
        "report": result.research_report,
        "note": result.interpretation_note,
        "warnings": list(result.warnings),
    }


def _permits_context(result: PermitsResult | None) -> dict[str, Any] | None:
    """Tabela 1.8: pozwolenia — urzędowy link, metoda dopasowania i ograniczenia; niedostępność nie jest brakiem pozwoleń."""
    if result is None:
        return None
    return {
        "status": _ADDITIONAL_STATUS_LABELS.get(result.status, result.status),
        "reason": reason_label_pl(result.reason_code) if result.reason_code else None,
        "url": result.official_url,
        "documents": [
            {
                "id": item.permit_id,
                "authority": item.authority,
                "kind": item.document_kind_label,
                "status": item.status_label,
                "date": item.document_date.isoformat() if item.document_date else NOT_SPECIFIED,
                "match": f"{item.match_method} ({'pewne' if item.confidence == 'high' else 'kandydat'}): {item.match_note}",
                "link": item.official_url or NOT_SPECIFIED,
            }
            for item in result.items
        ],
        "limitations": list(result.limitations),
        "report": result.research_report,
        "note": result.interpretation_note,
        "warnings": list(result.warnings),
    }


def _additional_finding(result: AdditionalConstraintsResult | None) -> tuple[str, str | None]:
    if result is None:
        return "Dodatkowe uwarunkowania: zapis sprzed tej sekcji — nie ustalono", None
    enabled = [item for item in result.categories if item.enablement == "enabled"]
    return (
        f"Dodatkowe uwarunkowania: {sum(1 for i in enabled if i.status in {'available', 'no_match'})} z {len(enabled)} "
        f"włączonych klas ustalono; {len(result.categories) - len(enabled)} klas ma status research",
        None,
    )


def _egib_finding(egib: EgibResult | None) -> tuple[str, str | None]:
    """Wiersz podsumowania (sekcja 2): stan danych ewidencyjnych; brak danych nie jest brakiem użytku."""
    if egib is None:
        return "Dane ewidencyjne (EGiB): zapis sprzed tej sekcji — nie ustalono", None
    label = _egib_status_label(egib.status, egib.reason_code)
    return f"Dane ewidencyjne (EGiB): {label}", ("source_fact" if egib.status == "available" else None)


def _boundary_context(table: BoundaryPointsTable | None) -> dict[str, Any] | None:
    """Tabela 1.3: pierwsze ``PDF_BOUNDARY_ROWS`` wierzchołków z adnotacją; resztę niosą pliki do pobrania."""
    if table is None:
        return None
    shown = table.points[:PDF_BOUNDARY_ROWS]
    return {
        "rows": [
            (
                point.number,
                point.part,
                "zewn." if point.ring == 0 else f"otwór {point.ring}",
                _format_number(point.x_2180_m, 3),
                _format_number(point.y_2180_m, 3),
                f"{point.lon:.8f}".replace(".", ","),
                f"{point.lat:.8f}".replace(".", ","),
                _format_number(point.segment_length_m, 3),
            )
            for point in shown
        ],
        "total": table.point_count,
        "ring_count": table.ring_count,
        "omitted": table.point_count - len(shown),
        "state": _GEOMETRY_STATE_LABELS.get(table.geometry_state, table.geometry_state),
        "source": f"{labels_label('source', table.source_name)}, pobrano {_format_datetime(table.fetched_at) or NOT_SPECIFIED}",
        "annotation": table.annotation,
    }


def _part_layer_text(layer: AreaPartLayer) -> str:
    if layer.status == "available":
        return "; ".join(
            f"{share.symbol or 'bez symbolu'} {_share(share.share_pct)} ({_area(share.area_sqm)})"
            for share in layer.zones
        )
    if layer.status == "no_match":
        return "żadna ustalona strefa nie obejmuje części"
    reason = _PART_LAYER_REASONS.get(layer.reason_code or "") or (
        reason_label_pl(layer.reason_code) if layer.reason_code else "brak powodu"
    )
    return f"nie ustalono — {reason}"


def _composition_context(composition: AreaComposition | None) -> dict[str, Any] | None:
    """Tabela 1.4: skład terenu z kilku działek albo wielokąta; ``None`` dla pojedynczej działki."""
    if composition is None:
        return None
    return {
        "display_name": composition.display_name,
        "kind_label": "teren z kilku działek" if composition.kind == "parcels" else "wielokąt narysowany przez użytkownika",
        "rows": [
            ("Pole sumy geometrii (na niej policzono analizę)", _area(composition.union_area_sqm)),
            ("Suma pól części", _area(composition.parts_area_sum_sqm)),
            ("Nakładanie się części", _area(composition.overlap_area_sqm)),
            ("Liczba rozłącznych płatów", str(composition.component_count)),
            ("Klucz geometrii (SHA-256 znormalizowanej sumy, EPSG:2180)", composition.geometry_sha256),
        ],
        "parts": [
            {
                "index": part.index,
                "label": part.label,
                "area": _area(part.area_sqm),
                "perimeter": _meters(part.perimeter_m, 2),
                "share": _share(part.share_of_sum_pct),
                "mpzp": _part_layer_text(part.mpzp),
                "pog": _part_layer_text(part.pog),
            }
            for part in composition.parts
        ],
        "warnings": list(composition.warnings),
        "limits": (
            f"Limity: {composition.limits.max_parcels} działek, {composition.limits.max_area_ha:.0f} ha, "
            f"{composition.limits.max_vertices} wierzchołków wielokąta."
        ),
    }
