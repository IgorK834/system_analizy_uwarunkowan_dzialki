import { SOILS_DISCLAIMER } from "@/lib/soils";
import type { SoilsResult, SourceMetadata } from "@/lib/types";

const SOURCE = {
  source_name: "geoportal_soil_agri_wms",
  source_url: "https://mapy.geoportal.gov.pl/wss/service/pub/guest/MapaGlebowoRolnicza/MapServer/WMSServer",
  fetched_at: "2026-12-22T09:00:00Z",
  confidence: 0.4,
  manual_review_required: true,
  response_status: 200,
} as SourceMetadata;

const BASE: SoilsResult = {
  schema_version: "1.0",
  status: "available",
  reason_code: null,
  points_total: 9,
  points_checked: 9,
  probe_method: "wms_point_probe",
  contours: [],
  not_covered: ["fertility_assessment", "egib_soil_classes", "soil_profile", "complex_dictionary", "climate"],
  interpretation_note: SOILS_DISCLAIMER,
  source: SOURCE,
  warnings: [],
};

const CONTOUR = {
  item_id: "8060292c-4d5f-4bcc-9fed-46ec7e3bddf2",
  complex_code: "6",
  type_subtype: "Bk",
  substrate: ["ps"],
  skeleton: [],
  organic_soil: [],
  source_study: "Mgr5000",
  currency_date: "01.01.1966",
  version_date: "2025-11-24",
  flooded_area: false,
  remarks: null,
  points_hit: 9,
};

export const SOILS_CASES = {
  available: { ...BASE, contours: [CONTOUR] } as SoilsResult,
  partial: {
    ...BASE,
    reason_code: "SOILS_PROBE_PARTIAL",
    points_checked: 8,
    contours: [{ ...CONTOUR, currency_date: null, flooded_area: null, points_hit: 8 }],
    warnings: ["Nie sprawdzono 1 z 9 punktów próbkowania (usługa niedostępna) — wynik jest niepełny."],
  } as SoilsResult,
  noMatch: { ...BASE, status: "no_match", reason_code: "SOILS_NO_CONTOUR_UNDER_POINTS" } as SoilsResult,
  noCoverage: { ...BASE, status: "no_coverage", reason_code: "SOILS_POINTS_OUTSIDE_COVERAGE" } as SoilsResult,
  unavailable: {
    ...BASE,
    status: "unavailable",
    reason_code: "SOILS_SERVICE_TIMEOUT",
    points_checked: 0,
    warnings: ["Nie sprawdzono 9 z 9 punktów próbkowania (usługa niedostępna) — wynik jest niepełny."],
  } as SoilsResult,
};
