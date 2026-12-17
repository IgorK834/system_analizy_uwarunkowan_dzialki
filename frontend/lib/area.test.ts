import { describe, expect, it } from "vitest";

import { fallbackLabel } from "@/lib/labels";
import {
  AREA_LIMITS,
  approximateAreaHa,
  hasSelfIntersection,
  partLayerText,
  polygonFromPoints,
  validateDraft,
  validateNewParcel,
  type LonLat,
} from "@/lib/area";
import type { AreaPartLayer } from "@/lib/types";

// Kwadrat ~100 m × ~100 m w okolicach Warszawy (ok. 1 ha).
const SQUARE: LonLat[] = [
  [21.0, 52.2],
  [21.00146, 52.2],
  [21.00146, 52.20090],
  [21.0, 52.20090],
];
const BOWTIE: LonLat[] = [
  [21.0, 52.2],
  [21.001, 52.201],
  [21.001, 52.2],
  [21.0, 52.201],
];

describe("validateNewParcel", () => {
  it("przyjmuje poprawny identyfikator i odrzuca zły format, duplikat oraz nadmiar", () => {
    expect(validateNewParcel(" 141801_4.0701.23/7 ", [])).toBeNull();
    expect(validateNewParcel("ab", [])).toMatch(/co najmniej 5 znaków/);
    expect(validateNewParcel("141801 4.0701", [])).toMatch(/Dozwolone/);
    expect(validateNewParcel("141801_4.0701.23/7", ["141801_4.0701.23/7"])).toBe("Ta działka jest już na liście.");
    const full = Array.from({ length: AREA_LIMITS.maxParcels }, (_, i) => `141801_4.0701.${i + 1}`);
    expect(validateNewParcel("141801_4.0701.99", full)).toMatch(/najwyżej 20/);
  });
});

describe("rysowanie wielokąta", () => {
  it("zamyka pierścień przy budowie GeoJSON", () => {
    const polygon = polygonFromPoints(SQUARE);
    expect(polygon.type).toBe("Polygon");
    expect(polygon.coordinates[0]).toHaveLength(5);
    expect(polygon.coordinates[0][0]).toEqual(polygon.coordinates[0][4]);
  });

  it("szacuje pole w hektarach", () => {
    expect(approximateAreaHa(SQUARE)).toBeCloseTo(1, 1);
    expect(approximateAreaHa(SQUARE.slice(0, 2))).toBe(0);
  });

  it("wykrywa samoprzecięcie (motylek), ale nie zwykły obrys ani styk sąsiednich krawędzi", () => {
    expect(hasSelfIntersection(BOWTIE)).toBe(true);
    expect(hasSelfIntersection(SQUARE)).toBe(false);
    // Trójkąt: krawędzie sąsiednie stykają się we wspólnym wierzchołku i nie są samoprzecięciem.
    expect(hasSelfIntersection([[21, 52], [21.001, 52], [21.0005, 52.001]])).toBe(false);
    // Wierzchołek leżący na innej krawędzi (kolinearność) to przecięcie.
    expect(hasSelfIntersection([[21, 52], [21.002, 52], [21.001, 52.001], [21.001, 52], [21, 52.002]])).toBe(true);
  });

  it("zwraca powód, dla którego obrys nie nadaje się do analizy", () => {
    expect(validateDraft([[21, 52], [21.1, 52]])).toBe("Narysuj co najmniej 3 wierzchołki.");
    expect(validateDraft(SQUARE)).toBeNull();
    expect(validateDraft(BOWTIE)).toMatch(/przecina sam siebie/);
    const huge: LonLat[] = [[21, 52], [21.02, 52], [21.02, 52.02], [21, 52.02]];
    expect(validateDraft(huge)).toMatch(/limit to 100 ha/);
    expect(validateDraft(huge)).toMatch(/około \d[\d\s\u00a0]*,\d ha/); // liczba w formacie pl-PL (przecinek dziesiętny)
    const many = Array.from({ length: AREA_LIMITS.maxVertices + 1 }, (_, i): LonLat => [
      21 + Math.cos((i / 501) * 2 * Math.PI) * 1e-3,
      52 + Math.sin((i / 501) * 2 * Math.PI) * 1e-3,
    ]);
    expect(validateDraft(many)).toMatch(/limit to 500/);
  });
});

describe("partLayerText", () => {
  const layer = (patch: Partial<AreaPartLayer>): AreaPartLayer => ({ status: "unknown", reason_code: null, zones: [], ...patch });

  it("pokazuje udziały stref, a brak rozbicia nigdy jako zero", () => {
    expect(
      partLayerText(layer({ status: "available", zones: [{ symbol: "SJ", label: null, area_sqm: 10, share_pct: 100 }, { symbol: null, label: null, area_sqm: 1, share_pct: 12.345 }] })),
    ).toBe("SJ 100%; bez symbolu 12,35%");
    expect(partLayerText(layer({ status: "no_match" }))).toBe("żadna ustalona strefa nie obejmuje części");
    expect(partLayerText(layer({ reason_code: "ZONES_NOT_ESTABLISHED" }))).toBe("nie ustalono — stref nie ustalono");
    expect(partLayerText(layer({ reason_code: "ZONES_WITHOUT_GEOMETRY" }))).toMatch(/bez geometrii wektorowej/);
    expect(partLayerText(layer({ reason_code: "COS_NOWEGO" }))).toBe(`nie ustalono — ${fallbackLabel("reason")}`);
    expect(partLayerText(layer({ reason_code: null }))).toBe("nie ustalono — brak powodu");
  });
});
