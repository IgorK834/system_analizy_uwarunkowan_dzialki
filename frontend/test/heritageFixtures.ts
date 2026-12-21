import type { HeritageResult, SourceMetadata } from "@/lib/types";

const SOURCE: SourceMetadata = {
  source_name: "nid_heritage_wfs",
  source_url: "https://usluga.zabytek.gov.pl/INSPIRE_WFS_MHD/service.svc/get",
  fetched_at: "2026-12-21T09:00:00Z",
  confidence: 0.9,
  manual_review_required: false,
  response_status: 200,
} as SourceMetadata;

const PROBE_SOURCE: SourceMetadata = {
  ...SOURCE,
  source_name: "nid_heritage_wms",
  source_url: "https://usluga.zabytek.gov.pl/INSPIRE_IMD/service.svc/get",
} as SourceMetadata;

const NOTE =
  "Brak wyniku nie dowodzi braku ochrony. Gminna Ewidencja Zabytków i strefy ochrony konserwatorskiej wymagają weryfikacji u właściwego konserwatora.";
const PROBE_NOTE = "Rejestry nieruchomych i archeologicznych sprawdzono tylko w wybranych punktach działki.";

const BASE: HeritageResult = {
  schema_version: "1.0",
  status: "available",
  reason_code: null,
  distance_reference: "parcel_polygon_to_heritage_geometry",
  radius_m: 500,
  summary: null,
  objects: [],
  objects_truncated: false,
  registers: [
    { register_id: "monuments_of_history", method: "wfs_geometry", status: "checked", reason_code: null, objects_in_source: 70, points_probed: null },
    { register_id: "world_heritage", method: "wfs_geometry", status: "checked", reason_code: null, objects_in_source: 16, points_probed: null },
    { register_id: "immovable_register", method: "wms_point_probe", status: "checked", reason_code: null, objects_in_source: null, points_probed: 9 },
    { register_id: "archaeological_register", method: "wms_point_probe", status: "checked", reason_code: null, objects_in_source: null, points_probed: 9 },
  ],
  interpretation_note: NOTE,
  probe_note: PROBE_NOTE,
  source: SOURCE,
  probe_source: PROBE_SOURCE,
  warnings: [],
};

const FEATURE = {
  type: "Feature",
  properties: {},
  geometry: {
    type: "Polygon",
    coordinates: [[[19.93, 50.06], [19.94, 50.06], [19.94, 50.07], [19.93, 50.06]]],
  },
};

export const HERITAGE_CASES: Record<"available" | "no_match" | "unavailable" | "partial", HeritageResult> = {
  available: {
    ...BASE,
    summary: {
      count: 3,
      in_contact_count: 3,
      monuments_of_history_count: 1,
      world_heritage_count: 1,
      immovable_register_count: 0,
      archaeological_register_count: 1,
      nearest_distance_m: 0,
    },
    objects: [
      {
        register_id: "monuments_of_history",
        feature_id: "PL.1.9.ZIPOZ.NID_N_12_PH.8444",
        name: "Kraków - historyczny zespół miasta",
        protection_class: "cultural",
        record_kind: "settlement",
        legal_foundation_date: "1994-09-08",
        legal_foundation_document: null,
        percentage_under_designation: 100,
        relation: "intersects",
        distance_m: 0,
        overlap_share: 1,
        method: "wfs_geometry",
        geometry_geojson: FEATURE,
      },
      {
        register_id: "world_heritage",
        feature_id: "PL.1.9.ZIPOZ.NID_W_1",
        name: "Historyczne centrum Krakowa",
        protection_class: "cultural",
        record_kind: null,
        legal_foundation_date: null,
        legal_foundation_document: null,
        percentage_under_designation: 100,
        relation: "intersects",
        distance_m: 0,
        overlap_share: 1,
        method: "wfs_geometry",
        geometry_geojson: FEATURE,
      },
      {
        register_id: "archaeological_register",
        feature_id: "PL.1.9.ZIPOZ.NID_A_12_AZ.1",
        name: "Kraków-Stare Miasto, st. 2",
        protection_class: "archaeological",
        record_kind: null,
        legal_foundation_date: null,
        legal_foundation_document: null,
        percentage_under_designation: null,
        relation: "point_probe",
        distance_m: null,
        overlap_share: null,
        method: "wms_point_probe",
        geometry_geojson: null,
      },
    ],
  },
  no_match: {
    ...BASE,
    status: "no_match",
    reason_code: "REGISTER_WMS_POINT_PROBE_ONLY",
    summary: {
      count: 0,
      in_contact_count: 0,
      monuments_of_history_count: 0,
      world_heritage_count: 0,
      immovable_register_count: 0,
      archaeological_register_count: 0,
      nearest_distance_m: null,
    },
  },
  unavailable: {
    ...BASE,
    status: "unavailable",
    reason_code: "SERVICE_TIMEOUT",
    registers: BASE.registers.map((check) => ({ ...check, status: "unavailable", reason_code: "SERVICE_TIMEOUT" })),
  },
  partial: {
    ...BASE,
    summary: {
      count: 1,
      in_contact_count: 1,
      monuments_of_history_count: 1,
      world_heritage_count: 0,
      immovable_register_count: 0,
      archaeological_register_count: 0,
      nearest_distance_m: 0,
    },
    objects: [
      {
        register_id: "monuments_of_history",
        feature_id: "PL.1.9.ZIPOZ.NID_N_12_PH.8444",
        name: "Kraków - historyczny zespół miasta",
        protection_class: "cultural",
        record_kind: null,
        legal_foundation_date: null,
        legal_foundation_document: null,
        percentage_under_designation: 100,
        relation: "intersects",
        distance_m: 0,
        overlap_share: 0.0625,
        method: "wfs_geometry",
        geometry_geojson: FEATURE,
      },
    ],
    reason_code: "SERVICE_HTTP_ERROR",
    registers: BASE.registers.map((check) =>
      check.method === "wms_point_probe" ? { ...check, status: "unavailable", reason_code: "SERVICE_HTTP_ERROR" } : check,
    ),
  },
};
