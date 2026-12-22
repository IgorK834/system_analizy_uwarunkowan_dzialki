import { describe, expect, it } from "vitest";

import { label } from "@/lib/labels";
import {
  FLOOD_LINE_COLOR,
  LAYER_LEGEND,
  MAP_LABEL_HALO_COLOR,
  MAP_LABEL_TEXT_COLOR,
  NATURE_LINE_COLOR,
  RESULT_LAYER_IDS,
  RESULT_MAP_LAYER_IDS,
  layerNote,
  type LayerId,
} from "@/lib/layerStyles";
import { contrastRatio, resolveColor } from "@/test/contrast";

const PANEL_BACKGROUND = resolveColor("var(--surface)");

describe("legenda warstw wyniku (jedno źródło stylu)", () => {
  it("każda warstwa wyniku ma wpis legendy z etykietą ze wspólnego słownika i identyfikatory warstw mapy", () => {
    for (const id of RESULT_LAYER_IDS) {
      expect(LAYER_LEGEND[id].label).toBe(label("map_layer", id));
      expect(LAYER_LEGEND[id].label).not.toMatch(/bez opisu w słowniku/);
      expect(RESULT_MAP_LAYER_IDS[id].length).toBeGreaterThan(0);
    }
    // Nakładki WMS mają wpis legendy, ale zarządza nimi PreviewOverlays.
    for (const id of ["mpzp_wms", "pog_wms", "kiut_wms"] as LayerId[]) {
      expect(LAYER_LEGEND[id].label).toBe(label("map_layer", id));
    }
  });

  it("wszystkie warstwy wyniku mają unikalne kolory i identyfikatory warstw mapy", () => {
    const colors = RESULT_LAYER_IDS.map((id) => LAYER_LEGEND[id].color.toLowerCase());
    expect(new Set(colors).size).toBe(colors.length);
    const mapIds = RESULT_LAYER_IDS.flatMap((id) => RESULT_MAP_LAYER_IDS[id]);
    expect(new Set(mapIds).size).toBe(mapIds.length);
  });

  it("warstwa zabytków ma własny kolor i wyłącznie własne warstwy MapLibre", () => {
    expect(LAYER_LEGEND.heritage.label).toMatch(/Zabytki/);
    expect(RESULT_MAP_LAYER_IDS.heritage).toEqual(["heritage-fill-layer", "heritage-line-layer"]);
    for (const other of RESULT_LAYER_IDS.filter((id) => id !== "heritage")) {
      expect(LAYER_LEGEND[other].color).not.toBe(LAYER_LEGEND.heritage.color);
    }
  });

  it("warstwa obiektów geologicznych (CBDH, CBDG) ma własny kolor i warstwy punktowe", () => {
    expect(LAYER_LEGEND.geology_objects.label).toMatch(/CBDH/);
    expect(RESULT_MAP_LAYER_IDS.geology_objects).toEqual(["geology-unused-line", "geology-point-layer"]);
    for (const other of RESULT_LAYER_IDS.filter((id) => id !== "geology_objects")) {
      expect(LAYER_LEGEND[other].color).not.toBe(LAYER_LEGEND.geology_objects.color);
    }
  });

  it("zawiera strefy zalewowe z odległością, formy ochrony z nazwami, drogę i budynki w 50 m", () => {
    expect(LAYER_LEGEND.risk_flood.label).toMatch(/zalewowe.*odległości/);
    expect(LAYER_LEGEND.risk_nature.label).toMatch(/ochrony przyrody.*nazwami/);
    expect(LAYER_LEGEND.road_context.label).toMatch(/Najbliższa droga/);
    expect(LAYER_LEGEND.neighbour_buildings.label).toMatch(/50 m/);
    expect(LAYER_LEGEND.power_lines.label).toMatch(/Linie energetyczne/);
  });

  it("warstwa linii energetycznych ma własny kolor i wyłącznie własne warstwy MapLibre", () => {
    expect(RESULT_LAYER_IDS).toContain("power_lines");
    expect(RESULT_MAP_LAYER_IDS.power_lines).toEqual(["power-lines-line-layer"]);
    for (const other of RESULT_LAYER_IDS.filter((id) => id !== "power_lines")) {
      expect(LAYER_LEGEND[other].color).not.toBe(LAYER_LEGEND.power_lines.color);
    }
  });

  it("kolory znaczników legendy mają kontrast >= 3:1 względem tła panelu (WCAG 1.4.11)", () => {
    for (const entry of Object.values(LAYER_LEGEND)) {
      expect(contrastRatio(entry.color, PANEL_BACKGROUND), `${entry.id} ${entry.color}`).toBeGreaterThanOrEqual(3);
    }
  });

  it("linie stref i tekst etykiet na mapie są czytelne na jasnym podkładzie", () => {
    expect(contrastRatio(FLOOD_LINE_COLOR, "#ffffff")).toBeGreaterThanOrEqual(3);
    expect(contrastRatio(NATURE_LINE_COLOR, "#ffffff")).toBeGreaterThanOrEqual(3);
    // Etykieta: ciemny tekst z jasnym obrysem (halo) — kontrast tekstu do halo >= 4,5:1.
    expect(contrastRatio(MAP_LABEL_TEXT_COLOR, MAP_LABEL_HALO_COLOR)).toBeGreaterThanOrEqual(4.5);
  });

  it("noty „brak geometrii” pochodzą ze słownika i nie mają przyczyny zastępczej", () => {
    for (const code of [
      "parcel",
      "road_context",
      "neighbour_buildings",
      "power_lines",
      "heritage",
      "geology_objects",
      "special_zones_cpk",
      "special_zones_cemeteries",
      "nuisances_asbestos",
      "risk_unavailable",
      "risk_unknown",
      "risk_none_within_radius",
      "risk_no_geometry",
      "risk_not_checked",
    ]) {
      expect(layerNote(code)).not.toMatch(/bez opisu w słowniku/);
    }
    // Niedostępność nie jest brakiem ograniczeń.
    expect(layerNote("risk_unavailable")).toMatch(/nie oznacza braku ograniczeń/);
    expect(layerNote("risk_unknown")).toMatch(/nie oznacza braku ograniczeń/);
  });
});
