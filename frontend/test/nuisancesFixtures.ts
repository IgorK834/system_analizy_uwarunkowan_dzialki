import { NUISANCES_DISCLAIMER } from "@/lib/nuisances";
import type { NuisancesResult, SourceMetadata } from "@/lib/types";

const ASBESTOS_SOURCE = {
  source_id: "bazaazbestowa_wfs",
  source_name: "bazaazbestowa_wfs",
  source_url: "https://esip.bazaazbestowa.gov.pl/geoserver/wfs/ows",
  fetched_at: "2026-12-22T09:00:00Z",
  confidence: 0.6,
  manual_review_required: true,
  response_status: 200,
} as SourceMetadata;
const NOISE_SOURCE = {
  source_id: "ekoportal_noise_wfs",
  source_name: "ekoportal_noise_wfs",
  source_url: "https://iip.ekoportal.gov.pl/geoserver/ows",
  fetched_at: "2026-12-22T09:00:00Z",
  confidence: 0.5,
  manual_review_required: true,
  response_status: 200,
} as SourceMetadata;
const CONTRACT_SOURCE = {
  source_id: "egms_subsidence",
  source_name: "egms_subsidence",
  source_url: null,
  fetched_at: null,
  confidence: 0,
  manual_review_required: true,
  response_status: null,
} as SourceMetadata;

const REQUIRED = (reason: string) => ({
  status: "no_coverage" as const,
  reason_code: reason,
  source: CONTRACT_SOURCE,
  warnings: [],
});

const FEATURE = { type: "Feature", geometry: null, properties: {} };

const BASE: NuisancesResult = {
  schema_version: "1.0",
  status: "available",
  reason_code: null,
  distance_reference: "parcel_polygon_to_record_polygon",
  distance_rounding_m: 1,
  noise: null,
  air_quality: null,
  asbestos: null,
  nuisance_objects: REQUIRED("NUISANCES_OBJECTS_CONTRACT_REQUIRED"),
  subsidence: REQUIRED("NUISANCES_SUBSIDENCE_CONTRACT_REQUIRED"),
  water_stagnation: REQUIRED("NUISANCES_WATER_STAGNATION_CONTRACT_REQUIRED"),
  not_covered: ["pipes", "annual_air_model", "noise_local_sources"],
  interpretation_note: NUISANCES_DISCLAIMER,
  warnings: [],
};

const ASBESTOS_AVAILABLE = {
  status: "available" as const,
  reason_code: null,
  source: ASBESTOS_SOURCE,
  warnings: [],
  radius_m: 100,
  commune_teryt6: "240406",
  commune_records: 1413,
  layers_failed: [],
  summary: { count: 2, counts_by_kind: { parcel_location: 1, building: 1 }, on_parcel_count: 1, nearest_distance_m: null, most_urgent_degree: 1 },
  items: [
    {
      item_id: "wyroby_dzialki.1",
      kind: "parcel_location" as const,
      layer: "wyroby_dzialki",
      parcel_id: "240406_5.0011.1439",
      urgency_degree: 1,
      urgency_label: "wymagane pilne usunięcie lub zabezpieczenie",
      planned_removal_year: 2032,
      removal_year: null,
      relation: "on_parcel" as const,
      distance_m: null,
      overlap_sqm: 120.5,
      geometry_geojson: FEATURE,
    },
    {
      item_id: "budynki_z_azbestem.2",
      kind: "building" as const,
      layer: "budynki_z_azbestem",
      parcel_id: null,
      urgency_degree: null,
      urgency_label: null,
      planned_removal_year: null,
      removal_year: null,
      relation: "nearby" as const,
      distance_m: 37,
      overlap_sqm: null,
      geometry_geojson: FEATURE,
    },
  ],
  items_truncated: false,
};

export const NUISANCES_CASES: Record<"available" | "partial" | "noMatch" | "unavailable" | "unknown", NuisancesResult> = {
  available: {
    ...BASE,
    noise: {
      status: "available",
      reason_code: null,
      source: NOISE_SOURCE,
      warnings: [],
      strongest_lden_class: "65–69 dB",
      strongest_lnight_class: "55–59 dB",
      entries_count: 2,
      map_year: 2017,
    },
    air_quality: {
      status: "available",
      reason_code: null,
      source: null,
      warnings: [],
      nearest_station: "Piastów",
      nearest_station_distance_km: 3.2,
      index_category: "Dobry",
      stations_in_radius: 1,
      annual_model_available: false,
    },
    asbestos: ASBESTOS_AVAILABLE,
  },
  // jedna warstwa WFS bez odpowiedzi, hałas niedostępny: reszta zostaje, nic nie jest „brakiem zagrożenia”
  partial: {
    ...BASE,
    noise: { status: "unavailable", reason_code: "NUISANCES_SOURCE_NOT_RUNNABLE", source: null, warnings: [], strongest_lden_class: null, strongest_lnight_class: null, entries_count: null, map_year: null },
    asbestos: { ...ASBESTOS_AVAILABLE, reason_code: "NUISANCES_ASBESTOS_PARTIAL", layers_failed: ["budynki_z_azbestem"] },
  },
  noMatch: {
    ...BASE,
    status: "no_match",
    reason_code: "NUISANCES_ASBESTOS_NO_RECORDS_IN_RADIUS",
    asbestos: {
      ...ASBESTOS_AVAILABLE,
      status: "no_match",
      reason_code: "NUISANCES_ASBESTOS_NO_RECORDS_IN_RADIUS",
      summary: { count: 0, counts_by_kind: { parcel_location: 0, building: 0 }, on_parcel_count: 0, nearest_distance_m: null, most_urgent_degree: null },
      items: [],
    },
  },
  unavailable: {
    ...BASE,
    status: "unavailable",
    reason_code: "NUISANCES_ASBESTOS_SERVICE_TIMEOUT",
    asbestos: {
      ...ASBESTOS_AVAILABLE,
      status: "unavailable",
      reason_code: "NUISANCES_ASBESTOS_SERVICE_TIMEOUT",
      layers_failed: ["wyroby_dzialki", "budynki_z_azbestem"],
      commune_records: null,
      summary: null,
      items: [],
    },
  },
  unknown: {
    ...BASE,
    status: "unknown",
    reason_code: "SECTION_NOT_RECORDED",
    nuisance_objects: null,
    subsidence: null,
    water_stagnation: null,
    warnings: ["Zapis sprzed sekcji zagrożeń i uciążliwości (#319) — brak informacji o azbeście i uciążliwościach; nie oznacza to braku zagrożeń."],
  },
};
