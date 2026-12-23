import { describe, expect, it } from "vitest";

import { riskLayerInfo, riskMapFeatures, riskMapLabel, riskSectionOf, riskTitle } from "@/lib/riskLayers";
import type { RiskResult, RiskSectionResult } from "@/lib/types";

const SOURCE = {
  source_name: "GDOŚ",
  source_url: null,
  fetched_at: null,
  response_status: null,
  confidence: 0.9,
  manual_review_required: false,
};

function feature(properties: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    type: "Feature",
    geometry: { type: "Polygon", coordinates: [[[19, 50], [19.001, 50], [19.001, 50.001], [19, 50]]] },
    properties,
  };
}

function risk(overrides: Partial<RiskResult>): RiskResult {
  return {
    risk_type: "flood_zone",
    description: "opis",
    geometry_geojson: feature({ layer_name: "zalewowe" }),
    source: SOURCE,
    ...overrides,
  };
}

function section(overrides: Partial<RiskSectionResult>): RiskSectionResult {
  return {
    schema_version: "1",
    section: "flood",
    status: "available",
    reason_code: null,
    relation: "none_within_radius",
    feature_count: 0,
    intersecting_feature_count: 0,
    boundary_feature_count: 0,
    near_feature_count: 0,
    union_intersection_area_sqm: null,
    union_intersection_pct: null,
    feature_ids: [],
    nearest_distance_m: null,
    proximities: [],
    preliminary_assessment: null,
    source: null,
    warnings: [],
    ...overrides,
  };
}

describe("etykiety i sekcje ryzyka na mapie", () => {
  it("klasyfikuje pozycję po polu section, a dla zapisów sprzed BK-303 po typie ryzyka", () => {
    expect(riskSectionOf(risk({ section: "nature", risk_type: "flood" }))).toBe("nature");
    expect(riskSectionOf(risk({ risk_type: "flood" }))).toBe("flood");
    expect(riskSectionOf(risk({ risk_type: "flood_zone" }))).toBe("flood");
    expect(riskSectionOf(risk({ risk_type: "natura_2000" }))).toBe("nature");
  });

  it("etykieta zawiera nazwę formy ze słownika i odległość albo „przecina działkę”", () => {
    const near = risk({
      risk_type: "natura_2000",
      section: "nature",
      name: "Dolina Dłubni",
      proximity_status: "near",
      distance_m: 128.4,
    });
    expect(riskTitle(near)).toBe("Obszar Natura 2000");
    expect(riskMapLabel(near)).toBe("Obszar Natura 2000: Dolina Dłubni · 128 m od działki");
    expect(riskMapLabel(risk({ section: "flood", proximity_status: "intersection", distance_m: 0 }))).toBe(
      "Strefa zagrożenia powodziowego · przecina działkę",
    );
    expect(riskMapLabel(risk({ distance_m: 4.25, proximity_status: "near" }))).toContain("4,3 m od działki");
    // Dodatnia odległość poniżej 5 cm nie jest drukowana jako „0 m”.
    expect(riskMapLabel(risk({ distance_m: 0.004, proximity_status: "near" }))).toContain("mniej niż 0,1 m od działki");
    // Brak pomiaru (null) nie jest 0 m: etykieta nie twierdzi, że obiekt przecina działkę.
    expect(riskMapLabel(risk({ distance_m: null, proximity_status: null }))).toBe("Strefa zagrożenia powodziowego");
  });

  it("nie pokazuje surowego kodu nieznanego typu", () => {
    expect(riskTitle(risk({ risk_type: "UNKNOWN_CODE_XYZ" }))).not.toContain("UNKNOWN_CODE_XYZ");
  });

  it("zwraca cechy tylko danej sekcji, z map_label, bez pozycji bez geometrii", () => {
    const items = [
      risk({ section: "flood" }),
      risk({ section: "flood", geometry_geojson: null }),
      risk({ section: "nature", risk_type: "pomnik_przyrody", name: "Dąb" }),
    ];
    const flood = riskMapFeatures(items, "flood");
    expect(flood).toHaveLength(1);
    expect((flood[0].properties as Record<string, unknown>).map_label).toContain("zagrożenia powodziowego");
    // Właściwości z API zostają, oryginał nie jest mutowany.
    expect((flood[0].properties as Record<string, unknown>).layer_name).toBe("zalewowe");
    expect((items[0].geometry_geojson!.properties as Record<string, unknown>).map_label).toBeUndefined();
    expect(riskMapFeatures(items, "nature")).toHaveLength(1);
    expect(riskMapFeatures([], "nature")).toEqual([]);
  });

  it("geometria inna niż Feature przechodzi bez zmian", () => {
    const collection = { type: "FeatureCollection", features: [] };
    expect(riskMapFeatures([risk({ geometry_geojson: collection })], "flood")).toEqual([collection]);
  });
});

describe("stan warstwy ryzyka: statusy rozłączne", () => {
  it("jest geometria — warstwa dostępna, bez noty", () => {
    expect(riskLayerInfo("flood", [risk({ section: "flood" })], [])).toEqual({
      hasGeometry: true,
      noteCode: null,
      state: null,
    });
  });

  it("sekcja niedostępna albo błędna to stan błędu, nigdy „brak obiektów”", () => {
    for (const status of ["unavailable", "error"] as const) {
      const info = riskLayerInfo("flood", [], [section({ status, relation: "unknown" })]);
      expect(info).toMatchObject({ hasGeometry: false, noteCode: "risk_unavailable", state: "error" });
    }
  });

  it("sekcja nieustalona to dane niepełne, nie brak obiektów", () => {
    const info = riskLayerInfo("nature", [], [section({ section: "nature", status: "unknown", relation: "unknown" })]);
    expect(info).toMatchObject({ noteCode: "risk_unknown", state: "partial" });
  });

  it("sekcja dostępna bez obiektów w promieniu to osobna przyczyna", () => {
    expect(riskLayerInfo("flood", [], [section({})])).toMatchObject({
      noteCode: "risk_none_within_radius",
      state: null,
    });
    expect(riskLayerInfo("flood", [], [section({ relation: "no_match" })]).noteCode).toBe("risk_none_within_radius");
  });

  it("obiekty bez geometrii to „brak geometrii”, a brak sekcji — „nie sprawdzono”", () => {
    const withoutGeometry = [risk({ section: "flood", geometry_geojson: null })];
    expect(riskLayerInfo("flood", withoutGeometry, []).noteCode).toBe("risk_no_geometry");
    expect(
      riskLayerInfo("flood", withoutGeometry, [section({ relation: "near", near_feature_count: 1 })]).noteCode,
    ).toBe("risk_no_geometry");
    expect(riskLayerInfo("flood", [], []).noteCode).toBe("risk_not_checked");
    // Obiekt tylko innej sekcji nie zaliczy geometrii tej.
    expect(riskLayerInfo("nature", [risk({ section: "flood" })], []).noteCode).toBe("risk_not_checked");
  });
});
