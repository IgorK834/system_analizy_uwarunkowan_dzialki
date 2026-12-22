import { SPECIAL_ZONES_DISCLAIMER } from "@/lib/specialZones";
import type { SourceMetadata, SpecialZonesResult } from "@/lib/types";

const CPK_SOURCE = {
  source_id: "cpk_wfs",
  source_name: "cpk_wfs",
  source_url: "https://mapy.geoportal.gov.pl/wss/ext/CPK/CentralnyPortKomunikacyjny",
  fetched_at: "2026-12-22T09:00:00Z",
  confidence: 0.5,
  manual_review_required: true,
  response_status: 200,
} as SourceMetadata;
const BDOT_SOURCE = {
  source_id: "bdot10k",
  source_name: "bdot10k",
  source_url: "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/26/0262_GML.zip",
  fetched_at: "2026-12-20T09:00:00Z",
  confidence: 0.9,
  manual_review_required: true,
  response_status: 200,
} as SourceMetadata;
const SPA_SOURCE = {
  source_id: "mz_spa_register",
  source_name: "mz_spa_register",
  source_url: "https://www.gov.pl/web/zdrowie/rejestr-uzdrowisk-i-obszarow-ochrony-uzdrowiskowej-wraz-z-kierunkami-leczniczymi",
  fetched_at: null,
  confidence: 0.7,
  manual_review_required: true,
  response_status: 200,
} as SourceMetadata;
const CLOSED_SOURCE = {
  source_id: "closed_areas_geoportal",
  source_name: "closed_areas_geoportal",
  source_url: null,
  fetched_at: null,
  confidence: 0,
  manual_review_required: true,
  response_status: null,
} as SourceMetadata;

const CLOSED = {
  status: "no_coverage" as const,
  reason_code: "SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE",
  source: CLOSED_SOURCE,
  warnings: [],
};

const BASE: SpecialZonesResult = {
  schema_version: "1.0",
  status: "available",
  reason_code: null,
  distance_reference: "parcel_polygon_to_zone_boundary",
  positional_tolerance_m: 10,
  distance_rounding_m: 10,
  cpk: null,
  cemeteries: null,
  spa: null,
  closed_areas: CLOSED,
  not_covered: [
    "closed_areas",
    "spa_zone_boundaries",
    "aviation_zones",
    "cemetery_sanitary_zones_from_plans",
    "water_intake_protection_zones",
  ],
  interpretation_note: SPECIAL_ZONES_DISCLAIMER,
  warnings: [],
};

const FEATURE = { type: "Feature", geometry: null, properties: {} };

const CPK_AVAILABLE = {
  status: "available" as const,
  reason_code: null,
  source: CPK_SOURCE,
  warnings: [],
  radius_m: 500,
  layers_failed: [],
  summary: {
    count: 2,
    counts_by_kind: { pre_emption: 1, investment_ban: 0, survey_right: 1, reservation_plan: 0 },
    within_or_near_count: 1,
    nearest_distance_m: null,
    pre_emption_within_or_near: true,
  },
  items: [
    {
      item_id: "Zakazy_inwestycyjne_sz:ab12cd34ef",
      kind: "pre_emption" as const,
      layer: "Zakazy_inwestycyjne_sz",
      title: "granice obszaru części gmin Teresin, Baranów i Błonie",
      legal_basis: "ART. 29 USTAWY Z DNIA 10 MAJA 2018 R. O CENTRALNYM PORCIE KOMUNIKACYJNYM",
      annex: "3, 4",
      relation: "within_or_near" as const,
      distance_m: null,
      geometry_geojson: FEATURE,
    },
    {
      item_id: "Prawo_wykonywania_badan.561357",
      kind: "survey_right" as const,
      layer: "Prawo_wykonywania_badan",
      title: "Obszar obowiązywania zasady z art. 29 ust. 1 pkt 4)",
      legal_basis: null,
      annex: null,
      relation: "outside" as const,
      distance_m: 120,
      geometry_geojson: FEATURE,
    },
  ],
  items_truncated: false,
};

const CEMETERIES_AVAILABLE = {
  status: "available" as const,
  reason_code: null,
  source: BDOT_SOURCE,
  warnings: [],
  radius_m: 300,
  search_area_within_coverage: true,
  summary: { count: 1, within_or_near_count: 0, nearest_distance_m: 40, near_state: "threshold_band" as const, presence_state: "within" as const },
  items: [
    {
      item_id: "cem-1",
      kind: "cmentarz wojenny",
      relation: "outside" as const,
      distance_m: 40,
      near_state: "threshold_band" as const,
      presence_state: "within" as const,
      geometry_geojson: FEATURE,
    },
  ],
  items_truncated: false,
};

const SPA_AVAILABLE = {
  status: "available" as const,
  reason_code: "SPECIAL_ZONES_SPA_ZONES_NOT_LOCATED",
  source: SPA_SOURCE,
  warnings: ["Rejestr wskazuje gminę, a nie granice stref A, B i C — nie ustalono, czy działka leży w strefie uzdrowiskowej."],
  commune_teryt6: "121011",
  register_version: "17.0",
  zones_located: false as const,
  items: [
    {
      kind: "spa" as const,
      name: "Muszyna",
      commune_name: "Muszyna",
      county: "nowosądecki",
      voivodeship: "małopolskie",
      legal_basis: "Zarządzenie MZiOS z dnia 25 lipca 1967 r.",
      zone_a_ha: 152.64,
      zone_b_ha: 539.28,
      zone_c_ha: null,
      total_ha: 3539.12,
    },
  ],
};

export const SPECIAL_ZONES_CASES: Record<"available" | "partial" | "noMatch" | "unavailable" | "unknown", SpecialZonesResult> = {
  available: { ...BASE, cpk: CPK_AVAILABLE, cemeteries: CEMETERIES_AVAILABLE, spa: SPA_AVAILABLE },
  // awaria jednej warstwy CPK i brak pokrycia cmentarzy: reszta zostaje, nic nie jest „brakiem ograniczeń”
  partial: {
    ...BASE,
    cpk: { ...CPK_AVAILABLE, reason_code: "SPECIAL_ZONES_CPK_PARTIAL", layers_failed: ["Plany_Rezerwacji_Terenu"] },
    cemeteries: {
      status: "no_coverage",
      reason_code: "SPECIAL_ZONES_CEMETERIES_OUTSIDE_COVERAGE",
      source: BDOT_SOURCE,
      warnings: ["Działka leży poza zasięgiem zaimportowanych powiatów BDOT10k — cmentarzy nie sprawdzono. Nie oznacza to braku cmentarza."],
      radius_m: 300,
      search_area_within_coverage: null,
      summary: null,
      items: [],
      items_truncated: false,
    },
    spa: {
      status: "unknown",
      reason_code: "SPECIAL_ZONES_SPA_COMMUNE_UNKNOWN",
      source: SPA_SOURCE,
      warnings: [],
      commune_teryt6: null,
      register_version: null,
      zones_located: false,
      items: [],
    },
  },
  noMatch: {
    ...BASE,
    status: "no_match",
    reason_code: "SPECIAL_ZONES_NO_FEATURES_IN_RADIUS",
    cpk: { ...CPK_AVAILABLE, status: "no_match", reason_code: "SPECIAL_ZONES_NO_FEATURES_IN_RADIUS", summary: null, items: [] },
    cemeteries: {
      ...CEMETERIES_AVAILABLE,
      status: "no_match",
      reason_code: "SPECIAL_ZONES_NO_FEATURES_IN_RADIUS",
      summary: null,
      items: [],
    },
    spa: { ...SPA_AVAILABLE, status: "no_match", reason_code: null, warnings: [], items: [] },
  },
  unavailable: {
    ...BASE,
    status: "unavailable",
    reason_code: "SPECIAL_ZONES_CPK_SERVICE_TIMEOUT",
    cpk: {
      ...CPK_AVAILABLE,
      status: "unavailable",
      reason_code: "SPECIAL_ZONES_CPK_SERVICE_TIMEOUT",
      layers_failed: ["Zakazy_inwestycyjne_sz", "Zakazy_inwestycyjne", "Prawo_wykonywania_badan", "Plany_Rezerwacji_Terenu"],
      summary: null,
      items: [],
    },
    cemeteries: {
      ...CEMETERIES_AVAILABLE,
      status: "unavailable",
      reason_code: "SPECIAL_ZONES_CEMETERIES_UNAVAILABLE",
      summary: null,
      items: [],
    },
    spa: { ...SPA_AVAILABLE, status: "no_match", reason_code: null, warnings: [], items: [] },
  },
  unknown: { ...BASE, status: "unknown", reason_code: "SECTION_NOT_RECORDED", closed_areas: null },
};
