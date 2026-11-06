import type { Terrain3dMetadata } from "@/lib/terrain3d";

export function buildTerrainMetadata(overrides: Partial<Terrain3dMetadata> = {}): Terrain3dMetadata {
  return {
    schema_version: "1.0",
    enabled: true,
    encoding: "terrarium",
    tile_url_template: "/api/v1/map/terrain/{z}/{x}/{y}.png",
    tile_size: 256,
    min_zoom: 9,
    max_zoom: 13,
    vertical_unit: "m",
    vertical_datum: null,
    sample_grid_side: 21,
    exaggeration_default: 1,
    exaggeration_min: 1,
    exaggeration_max: 3,
    pitch_default: 60,
    pitch_max: 75,
    label: "Wizualizacja parametrów planu na modelu terenu NMT. To nie jest bryła inwestycji.",
    heights: { terrain: "teren z NMT", extrusion: "max_building_height_m od terenu", null_policy: "brak ≠ 0 m" },
    source: {
      source_id: "nmt",
      name: "Numeryczny Model Terenu (NMT)",
      data_provider: "GUGiK",
      license: "dane otwarte",
      attribution: "Źródło: NMT, GUGiK.",
      access: "REST GetHByPointList",
      release: "gugik-nmt-rest-2026-11",
      sampling: "siatka 21×21",
    },
    demo_communes: [
      { teryt: "1261011", name: "Kraków", bbox_wgs84: [19.78, 49.95, 20.22, 50.13] },
      { teryt: "2816033", name: "Pisz", bbox_wgs84: [21.43, 53.44, 21.98, 53.82] },
    ],
    demo_region_note: "Demonstracja ograniczona do gmin korpusu.",
    ...overrides,
  };
}
