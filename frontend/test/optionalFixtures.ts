import type { AccessibilityResult, PermitsResult } from "@/lib/types";

export function buildAccessibilityResult(overrides: Partial<AccessibilityResult> = {}): AccessibilityResult {
  return {
    schema_version: "1.0",
    status: "available",
    reason_code: null,
    contract_status: "confirmed",
    research_report: "docs/data_sources/accessibility_research.md",
    engine_version: "graph-dijkstra/1.0",
    network_version: "control-net/1",
    profile_version: "profiles/1.0",
    poi_version: "poi-control/1",
    computed_at: "2026-11-04T12:00:00Z",
    origin_longitude: 19.94,
    origin_latitude: 50.06,
    thresholds_min: [5, 10, 15],
    modes: [
      {
        mode: "walk",
        label: "pieszo",
        snap: { node_id: "A", distance_m: 30, longitude: 19.94, latitude: 50.06 },
        isochrones: [
          { minutes: 5, area_sqm: 54000, reachable_nodes: 3, geometry_geojson: {} },
          { minutes: 10, area_sqm: 109000, reachable_nodes: 5, geometry_geojson: {} },
        ],
        poi_routes: [
          { poi_id: "P1", category: "school", name: "Szkoła Podstawowa nr 1", straight_line_m: 200, duration_s: 1650, distance_m: 2200, reachable: true, reason_code: null, geometry_geojson: null },
          { poi_id: "P9", category: "school", name: "Szkoła za wyspą", straight_line_m: 700, duration_s: null, distance_m: null, reachable: false, reason_code: "ACCESSIBILITY_NO_ROUTE", geometry_geojson: null },
        ],
        reason_code: null,
        assumptions: ["tryb pieszo: prędkość 4,8 km/h", "izochrona = obszar po sieci (nie okrąg)"],
      },
    ],
    source: null,
    interpretation_note: "Czas dojścia jest modelem trasy po sieci, a nie odległością w linii prostej.",
    warnings: [],
    ...overrides,
  };
}

export function buildPermitsResult(overrides: Partial<PermitsResult> = {}): PermitsResult {
  return {
    schema_version: "1.0",
    status: "unavailable",
    reason_code: "PERMITS_CONTRACT_NOT_CONFIRMED",
    contract_status: "research",
    research_report: "docs/data_sources/building_permits.md",
    official_url: "https://wyszukiwarka.gunb.gov.pl/",
    items: [],
    limitations: ["Źródło ma status research.", "Rejestr obejmuje wyłącznie rozstrzygnięcia I instancji."],
    source: null,
    interpretation_note: "Informacja o dokumentach nie jest informacją o prawie do zabudowy działki.",
    warnings: ["Pozwoleń nie ustalono. Niedostępność źródła nie oznacza braku pozwoleń."],
    ...overrides,
  };
}
