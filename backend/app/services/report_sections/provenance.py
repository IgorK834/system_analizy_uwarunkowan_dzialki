"""Sekcja raportu PDF: provenance (wydzielone z report.py, #334)."""

from __future__ import annotations

from typing import Any
from app.modules.reporting.domain.field_mapping import MAPPING_KIND_LABELS
from app.modules.reporting.domain.sections import (
    NOT_SPECIFIED,
    REPORT_LAYOUT_VERSION,
    SECTION_BY_ID,
)
from app.schemas.analyze import AnalyzeResponse, TerrainResult
from app.schemas.source import SectionQualityMatrix
from app.services.report_fields import field_presence
from app.services.report_map import ReportMaps
from app.services.terrain import terrain_from_snapshot
from app.shared.mpzp_status_text import MPZP_STATUS_MISSING_MESSAGE
from app.shared.model_reading import MODEL_READING_DISCLAIMER, MODEL_READING_MARK
from app.shared.data_quality import reason_label_pl
from app.shared.planning_status import LEGAL_STATUS_LABELS_PL
from app.services.report_sections.geology import _geology_limitations
from app.services.report_sections.soils import _soils_limitations
from app.services.report_sections.special_zones import _special_zones_limitations
from app.services.report_sections.nuisances import _nuisances_limitations
from app.services.report_sections.landslides import _landslides_limitations
from app.services.report_sections.heritage import _heritage_limitations
from app.services.report_sections.common import (
    AnalysisRecordMeta,
    _format_iso,
    _has_model_reading,
)
from app.services.report_sections.infrastructure import (
    _bdot_limitations,
)
from app.services.report_sections.risks import (
    RISK_SECTION_TITLES,
    RISK_STATUS_LABELS,
    _risk_sections,
)
from app.services.report_sections.terrain import (
    _TERRAIN_STATUS_LABELS,
)

def _provenance_context(
    response: AnalyzeResponse,
    maps: ReportMaps | None,
    record: AnalysisRecordMeta,
    quality: SectionQualityMatrix | None = None,
) -> dict[str, Any]:
    releases = sorted(
        {
            *record.data_release_ids,
            *(source.data_release_id for source in response.sources if source.data_release_id),
        }
    )
    contracts = [
        ("Kontrakt wyniku analizy", record.result_contract_version),
        ("Układ raportu", REPORT_LAYOUT_VERSION),
        ("Wynik POG", response.pog.schema_version if response.pog else None),
        (
            "Ocena relacji MPZP–POG",
            response.pog.compatibility_assessment.schema_version
            if response.pog and response.pog.compatibility_assessment
            else None,
        ),
        (
            "Sekcje ryzyka",
            ", ".join(sorted({section.schema_version for section in response.risk_sections})) or None,
        ),
        ("Macierz jakości sekcji", quality.schema_version if quality else None),
        (
            "Kompletność analizy (reguła)",
            f"{response.completeness.schema_version} / {response.completeness.rule_version}"
            if response.completeness
            else None,
        ),
        ("Polityka jakości (wersja)", quality.policy_version if quality else None),
        ("Teren (NMT)", response.terrain.schema_version if response.terrain else None),
        ("Pokrycie terenu i lasy (BDOT10k)", response.land_cover.schema_version if response.land_cover else None),
        ("Droga i dostęp do drogi (BDOT10k)", response.road_context.schema_version if response.road_context else None),
        (
            "Zabudowa sąsiednia (BDOT10k)",
            response.neighbour_buildings.schema_version if response.neighbour_buildings else None,
        ),
        (
            "Linie energetyczne (BDOT10k)",
            response.power_lines.schema_version if response.power_lines else None,
        ),
        (
            "Osuwiska i ruchy masowe (SOPO10k)",
            response.landslides.schema_version if response.landslides else None,
        ),
        (
            "Zabytki i ochrona archeologiczna (NID)",
            response.heritage.schema_version if response.heritage else None,
        ),
        (
            "Geologia i wody podziemne (PIG-PIB)",
            response.geology.schema_version if response.geology else None,
        ),
        (
            "Gleby (Mapa glebowo-rolnicza GUGiK)",
            response.soils.schema_version if response.soils else None,
        ),
        (
            "Strefy ochronne i ograniczenia specjalne (CPK, cmentarze, uzdrowiska)",
            response.special_zones.schema_version if response.special_zones else None,
        ),
        (
            "Zagrożenia i uciążliwości (hałas, powietrze, azbest)",
            response.nuisances.schema_version if response.nuisances else None,
        ),
        (
            "Discovery MPZP (KIMPZP)",
            response.mpzp_discovery.schema_version if response.mpzp_discovery else None,
        ),
        (
            "Stan ustalenia MPZP i reguła pierwszeństwa aktów",
            f"{response.mpzp_status.schema_version}; {response.mpzp_status.precedence_rule_version}"
            if response.mpzp_status
            else None,
        ),
        (
            "Teren — raster",
            response.terrain.relief.schema_version if response.terrain and response.terrain.relief else None,
        ),
    ]
    map_context = None
    if maps is not None:
        map_context = {
            "from_snapshot": maps.from_snapshot,
            "config_version": maps.config_version,
            "pog_theme": maps.pog_theme,
            "pog_style_version": maps.pog_style_version,
            "semantic_sha256": maps.semantic_sha256,
            "stored_semantic_sha256": maps.stored_semantic_sha256,
            "integrity_ok": maps.integrity_ok,
            "environment": maps.environment,
            "basemap": maps.basemap,
            "basemap_fetched_at": _format_iso(maps.basemap["fetched_at"]) if maps.basemap.get("fetched_at") else None,
            "images": [{"title": item.title, "sha256": item.png_sha256, "status": item.status} for item in maps.maps],
        }
    return {
        "releases": releases,
        "contracts": [(label, value or NOT_SPECIFIED) for label, value in contracts],
        "cache_signature": record.cache_signature,
        "maps": map_context,
    }


def _field_mapping_context(response: AnalyzeResponse) -> list[dict[str, Any]]:
    rows = []
    for item in field_presence(response):
        mapping = item["mapping"]
        present, missing = item["present"], item["missing"]
        rows.append(
            {
                "pattern": mapping.pattern,
                "section": SECTION_BY_ID[mapping.section].number,
                "element": mapping.element if not mapping.omitted else "pominięte",
                "reason": mapping.omitted_reason,
                "kind": MAPPING_KIND_LABELS[mapping.kind],
                "presence": (
                    "brak obiektu w snapshocie"
                    if present == 0 and missing == 0
                    else f"{present} wart.; null/puste: {missing}"
                ),
            }
        )
    return rows


# --- 10. Ograniczenia --------------------------------------------------------------


def _build_limitations(response: AnalyzeResponse, maps: ReportMaps | None = None) -> list[str]:
    """Ograniczenia wynikające wprost z danych snapshotu i map (bez nowych statusów)."""
    limitations: list[str] = [
        "Raport nie zawiera syntetycznej oceny (scoringu) atrakcyjności inwestycyjnej ani "
        "uśrednionych parametrów różnych stref — każda strefa jest opisana osobno.",
    ]
    if maps is None:
        limitations.append("Nie udało się wygenerować map raportu. Pozostała część raportu jest kompletna.")
    else:
        limitations.extend(maps.warnings)
        if not maps.from_snapshot:
            limitations.append(
                "Analiza sprzed zamrażania map (BK-503): mapy odtworzono z danych snapshotu "
                "analizy przy bieżącej konfiguracji renderowania "
                f"{maps.config_version} — styl mapy może różnić się od widoku z chwili analizy."
            )
    if response.parcel is None:
        limitations.append("Nie ustalono geometrii działki — analiza jest niepełna.")
    else:
        limitations.append(
            "Wierzchołki obrysu (Tabela 1.3) pochodzą z geometrii źródła i są numerowane kolejno; nie są numerowanymi "
            "punktami granicznymi z rejestru EGiB i nie zastępują pomiaru geodezyjnego."
        )
    if response.area_composition is not None:
        limitations.append(
            "Analiza dotyczy sumy geometrii terenu; rozbicie stref na części (Tabela 1.4) jest obliczeniem na "
            "przecięciach w EPSG:2180 i nie zastępuje odrębnej analizy każdej działki."
            + (
                " Wielokąt narysowany przez użytkownika nie jest działką ewidencyjną."
                if response.area_composition.kind == "polygon"
                else ""
            )
        )
    if not response.mpzp_zones:
        state = response.mpzp_status
        limitations.append(
            "Brak stref MPZP w wyniku. "
            + (
                f"Stan ustalenia MPZP: {state.label}. {state.message}"
                if state is not None
                else MPZP_STATUS_MISSING_MESSAGE
            )
        )
    if response.manual_zone_required:
        limitations.append(
            "Gmina nie udostępnia wektorowych danych MPZP. Symbol strefy wymaga "
            "ręcznego odczytania z mapy rastrowej (fallback WMS)."
        )
    if response.pog is None:
        limitations.append(
            "Snapshot nie zawiera wyniku Planu Ogólnego Gminy (POG); brak wyniku nie oznacza braku planu."
        )
    else:
        if response.pog.legal_status != "binding":
            limitations.append(f"Status prawny POG: {LEGAL_STATUS_LABELS_PL[response.pog.legal_status]}.")
        if response.pog.manual_review_required:
            limitations.append("Wynik POG wymaga ręcznej weryfikacji.")

    if response.utilities_preview is None:
        limitations.append(
            "Snapshot nie zawiera wyniku sprawdzenia pokrycia KIUT; brak danych "
            "nie może być interpretowany jako brak sieci."
        )
    elif response.utilities_preview.coverage_status == "unknown":
        limitations.append("Nie udało się sprawdzić pokrycia KIUT. Pusty podgląd nie oznacza braku sieci.")
    elif response.utilities_preview.coverage_status == "not_covered":
        limitations.append(
            "KIUT nie potwierdził publikacji GESUT przez powiat. Nie jest to potwierdzenie braku sieci na działce."
        )
    limitations.append(
        "Transport i dostęp do drogi publicznej nie są analizowane (brak potwierdzonego "
        "kontraktu źródła, BK-305); bliskość geometryczna nie potwierdza prawnego dostępu."
    )

    if any(zone.assignment_method == "document_candidate" for zone in response.mpzp_zones):
        limitations.append(
            "Strefę MPZP przypisano bez wektora wydzieleń (punktowe discovery i "
            "dokument); przypisanie ma obniżoną pewność."
        )
    if any(parameter.value_kind == "conflict" for zone in response.mpzp_zones for parameter in zone.parameters):
        limitations.append(
            "Uchwała zawiera sprzeczne wartości parametrów MPZP; żadna nie została wybrana automatycznie."
        )
    if any(parameter.value_kind == "conditional" for zone in response.mpzp_zones for parameter in zone.parameters):
        limitations.append(
            "Część parametrów MPZP ma wartości zależne od warunków (np. rodzaj dachu, rodzaj zabudowy, "
            "podstrefa); płaskie pole strefy jest puste, gdy uchwała nie podaje jednej wartości dla całej "
            "strefy. Warunki i ich cytaty są w tabeli evidence."
        )
    if _has_model_reading(response):
        limitations.append(
            f"Wartości oznaczone jako {MODEL_READING_MARK} są kandydatami, nie ustaleniami. "
            f"{MODEL_READING_DISCLAIMER} Tabela evidence podaje model, wersję instrukcji i skrót odpowiedzi modelu."
        )
    if any(
        zone.assignment_method == "manual_user_input" or zone.source.source_name.casefold() == "manual_user_input"
        for zone in response.mpzp_zones
    ):
        limitations.append(
            "Symbol strefy podano ręcznie na podstawie podglądu rastrowego (WMS), "
            "bez wektorowej granicy strefy. Każdy parametr zależny od tego symbolu "
            "wymaga weryfikacji w materiale źródłowym, a wynik nie może być pełny."
        )
    if any(zone.intersection_pct is None and not zone.touches_boundary for zone in response.mpzp_zones):
        limitations.append(
            "Udział strefy MPZP w powierzchni działki jest nieustalony (brak "
            "wektorowej granicy strefy) — raport nie przyjmuje, że strefa obejmuje "
            "całą działkę."
        )
    if response.pog is not None and response.pog.compatibility_assessment is not None:
        limitations.append(
            "Ocena relacji MPZP–POG jest analizą informacyjną według jawnej tabeli "
            "reguł; nie stwierdza prawnej możliwości zabudowy."
        )
    if any(
        zone.source.manual_review_required
        and zone.assignment_method != "manual_user_input"
        and zone.source.source_name.casefold() != "manual_user_input"
        for zone in response.mpzp_zones
    ):
        limitations.append(
            "Część parametrów MPZP pochodzi z niepewnego parsera dokumentów i wymaga ręcznej weryfikacji."
        )
    if response.infrastructure:
        limitations.append(
            "Bufory sieci uzbrojenia są przybliżeniem technicznym (reguła konfiguracyjna); "
            "wymagają uzgodnienia z gestorem sieci."
        )
    if any(item.source.manual_review_required for item in response.infrastructure):
        limitations.append("Dane o uzbrojeniu terenu wymagają ręcznej weryfikacji u gestora sieci.")
    if any(item.source.manual_review_required for item in response.risks):
        limitations.append("Dane o ryzykach wymagają ręcznej weryfikacji.")
    if response.buildable_area_sqm is not None:
        limitations.append(
            "Szacowany obszar zabudowy jest przybliżeniem technicznym (odsunięcie od granic), a nie ustaleniem prawnym."
        )

    limitations.extend(_risk_section_limitations(response))
    limitations.extend(_terrain_limitations(response.terrain))
    limitations.extend(_bdot_limitations(response.road_context, response.neighbour_buildings, response.power_lines))
    limitations.extend(_landslides_limitations(response.landslides))
    limitations.extend(_geology_limitations(response.geology))
    limitations.extend(_soils_limitations(response.soils))
    limitations.extend(_special_zones_limitations(response.special_zones))
    limitations.extend(_nuisances_limitations(response.nuisances))
    limitations.extend(_heritage_limitations(response.heritage))
    return limitations


def _risk_section_limitations(response: AnalyzeResponse) -> list[str]:
    limitations: list[str] = []
    for section in _risk_sections(response):
        title = RISK_SECTION_TITLES[section.section]
        if section.status in {"unavailable", "error"}:
            limitations.append(
                f"{title}: sprawdzenie nie powiodło się ({reason_label_pl(section.reason_code) if section.reason_code else RISK_STATUS_LABELS.get(section.status, 'brak powodu')}) "
                "— brak obiektów nie oznacza braku ryzyka."
            )
        elif section.status == "unknown":
            limitations.append(f"{title}: zapisany wynik nie zawiera statusu sprawdzenia.")
    return limitations


def _terrain_limitations(terrain: TerrainResult | None) -> list[str]:
    terrain = terrain or terrain_from_snapshot(None)
    limitations: list[str] = []
    if terrain.status == "unknown":
        limitations.append("Zapisany wynik nie zawiera pomiaru NMT — rzeźba terenu jest nieznana.")
    elif terrain.status == "no_coverage":
        limitations.append("Brak pokrycia danymi NMT — deniwelacja nieznana; nie oznacza to płaskiego terenu.")
    elif terrain.status == "unavailable":
        limitations.append("Pomiar NMT był niedostępny — deniwelacja nieznana; nie oznacza to płaskiego terenu.")
    relief = terrain.relief
    if relief is not None and relief.status != "available":
        limitations.append(
            "Spadku, ekspozycji i profilu nie policzono "
            f"({reason_label_pl(relief.reason_code) if relief.reason_code else _TERRAIN_STATUS_LABELS[relief.status]}); "
            "brak statystyk nie oznacza płaskiego terenu."
        )
    elif relief is not None:
        limitations.append(
            "Spadek i ekspozycja pochodzą z rastra NMT metodą Horna "
            f"({relief.algorithm_version}); klasy nachylenia "
            f"({relief.slope_classes_version}) są konwencją systemu, nie normą "
            "prawną, a wynik nie zastępuje mapy do celów projektowych."
        )
    return limitations
