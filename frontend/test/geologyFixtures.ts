import { GEOLOGY_DISCLAIMER } from "@/lib/geology";
import type { GeologyResult, SourceMetadata } from "@/lib/types";

const SOURCE = {
  source_name: "pig_geology_rest",
  source_url: "https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/geoinz/pmgip300k/MapServer",
  fetched_at: "2026-12-21T09:00:00Z",
  confidence: 0.5,
  manual_review_required: true,
  response_status: 200,
} as SourceMetadata;

const BASE: GeologyResult = {
  schema_version: "1.0",
  status: "available",
  reason_code: null,
  distance_reference: "parcel_polygon_to_point_object",
  radius_m: 200,
  candidate_limit: 100,
  conditions: null,
  objects: null,
  not_covered: ["smgp_surface_geology", "water_table_depth", "lithology_profile", "engineering_geology_large_scale"],
  interpretation_note: GEOLOGY_DISCLAIMER,
  source: SOURCE,
  warnings: [],
};

const CONDITIONS = {
  status: "available" as const,
  reason_code: null,
  scale: "1:300 000",
  covered_pct: 100,
  items: [
    {
      item_id: "61294",
      series: "18",
      area_description: "Obszar glin zwałowych o nachyleniu zboczy 0-3%",
      conditions: "Warunki budowlane dobre; pogarszają się w miarę wzrostu zawodnienia",
      study: "Przeglądowa mapa geologiczno-inżynierska Polski",
      scale: "1:300 000",
      sheet_number: "D4",
      sheet_name: "Radom",
      year: 1955,
      overlap_area_sqm: 1200.4,
      overlap_pct: 100,
      geometry_geojson: { type: "Feature", geometry: null, properties: {} },
    },
  ],
};

const OBJECTS = {
  status: "available" as const,
  reason_code: null,
  summary: {
    hydro_count: 1,
    borehole_count: 1,
    nearest_hydro_distance_m: 80.6,
    nearest_borehole_distance_m: 150.2,
    deepest_m: 92,
    liquidated_count: 0,
  },
  items: [
    {
      item_id: "9079",
      kind: "hydro_object" as const,
      name: "5970103-DOM STARCÓW 3",
      depth_m: 92,
      elevation_m: 119,
      purpose: "Eksploatacja",
      object_type: "Otwór",
      stratigraphy: "Trzeciorzęd",
      year: "1982",
      location_basis: "ORTOFOTOMAPA",
      location_verification: "Pełna",
      liquidated: false,
      distance_m: 80.6,
      geometry_geojson: { type: "Feature", geometry: null, properties: {} },
    },
    {
      item_id: "42789",
      kind: "borehole" as const,
      name: "GÓRA KALWARIA",
      depth_m: null,
      elevation_m: null,
      purpose: "hydrogeologiczny",
      object_type: null,
      stratigraphy: "czwartorzęd",
      year: "1949",
      location_basis: null,
      location_verification: null,
      liquidated: null,
      distance_m: 150.2,
      geometry_geojson: null,
    },
  ],
  items_truncated: false,
};

export const GEOLOGY_CASES = {
  available: { ...BASE, conditions: CONDITIONS, objects: OBJECTS } as GeologyResult,
  partial: {
    ...BASE,
    reason_code: "GEOLOGY_SERVICE_ERROR",
    conditions: CONDITIONS,
    objects: { status: "unavailable", reason_code: "GEOLOGY_SERVICE_ERROR", summary: null, items: [], items_truncated: false },
    warnings: ["Obiektów hydrogeologicznych i otworów w promieniu nie udało się sprawdzić — brak danych nie oznacza braku wody."],
  } as GeologyResult,
  noCoverage: {
    ...BASE,
    status: "no_coverage",
    reason_code: "GEOLOGY_CONDITIONS_NOT_MAPPED",
    conditions: { status: "no_coverage", reason_code: "GEOLOGY_CONDITIONS_NOT_MAPPED", scale: "1:300 000", covered_pct: 0, items: [] },
    objects: {
      status: "no_match",
      reason_code: null,
      summary: {
        hydro_count: 0,
        borehole_count: 0,
        nearest_hydro_distance_m: null,
        nearest_borehole_distance_m: null,
        deepest_m: null,
        liquidated_count: 0,
      },
      items: [],
      items_truncated: false,
    },
  } as GeologyResult,
  unavailable: {
    ...BASE,
    status: "unavailable",
    reason_code: "GEOLOGY_SERVICE_TIMEOUT",
    conditions: { status: "unavailable", reason_code: "GEOLOGY_SERVICE_TIMEOUT", scale: "1:300 000", covered_pct: null, items: [] },
    objects: { status: "unavailable", reason_code: "GEOLOGY_SERVICE_TIMEOUT", summary: null, items: [], items_truncated: false },
  } as GeologyResult,
};
