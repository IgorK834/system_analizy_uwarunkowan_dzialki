import type { AdditionalCategory, AdditionalConstraintsResult } from "@/lib/types";

const BASE = {
  source_description: "źródło",
  unit: "m²",
  scale_time: "dni charakterystyczne",
  contract: "potwierdzony",
  license: "brak warunków",
  computable: "tak",
  limitations: "nie jest decyzją",
  verified_on: "2026-11-04",
  source: null,
  hydrogeology: [],
  noise: [],
  geology: [],
  air_quality: null,
  forest: null,
  sunlight: null,
  layers_checked: [],
  layers_failed: [],
  incomplete: false,
  warnings: [],
  source_id: null,
};

function research(key: string, label: string): AdditionalCategory {
  return {
    ...BASE,
    key,
    label,
    enablement: "research",
    value_kind: "none",
    status: "research",
    reason_code: "ADDITIONAL_CATEGORY_RESEARCH_ONLY",
  };
}

export function buildAdditionalResult(overrides: Partial<AdditionalConstraintsResult> = {}): AdditionalConstraintsResult {
  return {
    schema_version: "1.0",
    matrix_version: "additional-matrix/1.0",
    categories: [
      research("noise", "Hałas"),
      research("air_quality", "Jakość powietrza"),
      research("geology", "Geologia"),
      {
        ...BASE,
        key: "hydrogeology",
        label: "Hydrogeologia (GZWP)",
        enablement: "enabled",
        value_kind: "vector_intersection",
        status: "available",
        reason_code: null,
        source_id: "gzwp_wfs",
        hydrogeology: [
          {
            layer: "GZWP_udokumentowane",
            layer_label: "GZWP udokumentowany",
            number: "216",
            name: "Sandr Kurpie",
            rank: "główny",
            documentation_state: "udokumentowany",
            documentation_year: 1998,
            depth_from_m: 2,
            depth_to_m: 10,
            medium_type: "porowy",
            overlap_sqm: 3600,
            overlap_share_pct: 100,
          },
        ],
        layers_checked: ["GZWP_udokumentowane", "GZWP_nieudokumentowane", "LZWP"],
      },
      research("soils", "Gleby"),
      {
        ...BASE,
        key: "forests",
        label: "Lasy",
        enablement: "enabled",
        value_kind: "reference_section",
        status: "available",
        reason_code: null,
        forest: {
          forest_on_parcel_sqm: 400,
          forest_on_parcel_share_pct: 40,
          nearest_forest_distance_m: 120,
          search_radius_m: 5000,
          forest_context_status: "available",
          forest_context_reason: null,
        },
      },
      {
        ...BASE,
        key: "sunlight",
        label: "Nasłonecznienie (model)",
        enablement: "enabled",
        value_kind: "model",
        status: "available",
        reason_code: null,
        sunlight: {
          model_version: "sunlight-clear-sky-direct/1.0",
          latitude_deg: 52.23,
          year: 2026,
          slope_deg: 4,
          aspect_deg: 200,
          days: [
            { label: "przesilenie letnie", date: "2026-06-21", day_length_h: 16.783, solar_noon_altitude_deg: 61.2, declination_deg: 23.4, tilt_ratio: 0.97, polar: null },
            { label: "przesilenie zimowe", date: "2026-12-21", day_length_h: 7.7, solar_noon_altitude_deg: 14.4, declination_deg: -23.4, tilt_ratio: null, polar: null },
          ],
          assumptions: ["bezchmurne niebo", "brak zacienienia przez otoczenie"],
        },
      },
      research("landslides", "Osuwiska"),
    ],
    interpretation_note: "Dodatkowe uwarunkowania są informacją pomocniczą.",
    warnings: [],
    ...overrides,
  };
}
