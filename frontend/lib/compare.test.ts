import { describe, expect, it } from "vitest";

import { buildComparison, parcelHeading, parseShareLink, type CompareModel } from "@/lib/compare";
import type { AnalyzeResponse } from "@/lib/types";
import { fullResult, partialResult, NO_COVERAGE_TERRAIN, ROAD_CASES } from "@/test/summaryFixtures";
import { HERITAGE_CASES } from "@/test/heritageFixtures";
import { buildAnalyzeResponse } from "@/test/fixtures";

function row(model: CompareModel, id: string) {
  const found = model.rows.find((item) => item.id === id);
  if (!found) throw new Error(`brak wiersza ${id}`);
  return found;
}

/** Druga działka korpusu: te same źródła, inne liczby (policzone ręcznie w asercjach). */
function other(): AnalyzeResponse {
  const base = fullResult();
  return {
    ...base,
    analysis_id: 43,
    parcel: base.parcel
      ? {
          ...base.parcel,
          parcel_identifier: "126101_1.0001.9999/1",
          metrics: { ...base.parcel.metrics, area_sqm: 3000, perimeter_m: 220 },
        }
      : null,
    terrain: base.terrain ? { ...base.terrain, height_difference_m: 4.1 } : base.terrain,
  };
}

describe("buildComparison", () => {
  it("liczy różnice liczbowe tylko między wartościami ze źródeł (powierzchnia, teren)", () => {
    const model = buildComparison([fullResult(), other()]);
    expect(model.headings).toEqual(["126101_1.0001.2417/5", "126101_1.0001.9999/1"]);
    const area = row(model, "parcel-area");
    expect(area.cells.map((c) => c.num)).toEqual([2400, 3000]);
    expect(area.verdict).toBe("different");
    expect(area.deltas[1]).toBe("+600 m²");
    const terrain = row(model, "terrain-difference");
    expect(terrain.cells.map((c) => c.num)).toEqual([1.6, 4.1]);
    expect(terrain.deltas[1]).toBe("+2,5 m");
  });

  it("identyczne wartości dają „bez różnic”, a zero ze źródła jest wartością", () => {
    const a = fullResult();
    const model = buildComparison([a, { ...a, analysis_id: 44 }]);
    const area = row(model, "parcel-area");
    expect(area.verdict).toBe("same");
    expect(area.deltas[1]).toBe("bez różnicy");
    // Odległość w obrębie przecięcia jest zmierzonym zerem, nie brakiem danych.
    expect(row(model, "flood-distance").cells[0]).toMatchObject({ state: "value", num: 0 });
  });

  it("wartość kontra brak wartości to „brak danych”, nie liczba (null ≠ 0)", () => {
    const withTerrain = fullResult();
    const noTerrain = { ...fullResult(), analysis_id: 45, terrain: NO_COVERAGE_TERRAIN };
    const model = buildComparison([withTerrain, noTerrain]);
    const diff = row(model, "terrain-difference");
    expect(diff.cells[1].state).toBe("missing");
    expect(diff.cells[1].num).toBeNull();
    expect(diff.cells[1].text).toContain("to nie oznacza terenu płaskiego");
    expect(diff.verdict).toBe("incomplete");
    expect(diff.deltas[1]).toBe("brak danych");
    // Pozostałe sekcje tej samej pary pozostają porównywalne.
    expect(row(model, "parcel-area").verdict).toBe("same");
  });

  it("oba brak danych: no_data, bez różnicy liczbowej", () => {
    const a = { ...fullResult(), terrain: NO_COVERAGE_TERRAIN };
    const model = buildComparison([a, { ...a, analysis_id: 46 }]);
    const diff = row(model, "terrain-difference");
    expect(diff.verdict).toBe("no_data");
    expect(diff.deltas[1]).toBe("brak danych");
  });

  it("niedostępne źródło ryzyka nie jest „brak ograniczeń”", () => {
    const model = buildComparison([fullResult(), partialResult()]);
    const flood = row(model, "flood-share");
    expect(flood.cells[0]).toMatchObject({ state: "value", num: 12.5 });
    expect(flood.cells[1].state).toBe("missing");
    expect(flood.cells[1].text).toContain("brak wyniku nie oznacza braku ograniczeń");
    expect(flood.verdict).toBe("incomplete");
    // Status nagłówkowy „partial_pog” ma pierwszeństwo: POG nie jest ustalony mimo stref w odpowiedzi.
    expect(row(model, "pog-summary").cells[1].state).toBe("missing");
    const road = row(model, "road-distance");
    expect(road.cells[1].state).toBe("missing");
    expect(road.deltas[1]).toBe("brak danych");
  });

  it("parametry MPZP strefy dominującej: null jest brakiem danych, nie 0", () => {
    const model = buildComparison([fullResult(), fullResult()]);
    expect(row(model, "mpzp-zone").cells[0].text).toBe("MN.1");
    expect(row(model, "mpzp-height").cells[0]).toMatchObject({ state: "value", num: 9 });
    expect(row(model, "mpzp-zone-count").cells[0].num).toBe(2);
    expect(row(model, "mpzp-zone-share").cells[0].num).toBe(62.5);
    const floors = row(model, "mpzp-floors");
    expect(floors.cells[0]).toMatchObject({ state: "missing", num: null });
    expect(floors.cells[0].text).toContain("null, nie 0");
    expect(floors.verdict).toBe("no_data");
  });

  it("kilka stref bez ustalonego udziału: nie zgadujemy strefy dominującej", () => {
    const base = fullResult();
    const zones = base.mpzp_zones.map((zone) => ({ ...zone, is_dominant: false, intersection_pct: null }));
    const model = buildComparison([{ ...base, mpzp_zones: zones }, base]);
    const zone = row(model, "mpzp-zone");
    expect(zone.cells[0].state).toBe("missing");
    expect(zone.cells[0].text).toContain("strefa dominująca nieustalona");
    expect(zone.verdict).toBe("incomplete");
  });

  it("brak stref i brak MPZP: powód z karty podsumowania, nie parametry", () => {
    const empty = buildAnalyzeResponse({ analysis_id: 50 });
    const model = buildComparison([fullResult(), empty]);
    expect(row(model, "mpzp-height").cells[1].state).toBe("missing");
    expect(row(model, "mpzp-zone").cells[1].state).toBe("missing");
    expect(row(model, "mpzp-zone-count").cells[1].state).toBe("missing");
    expect(parcelHeading(empty, 1)).toBe("Działka B (identyfikator nieustalony)");
    expect(row(model, "parcel-area").cells[1].text).toContain("brak geometrii");
    expect(row(model, "parcel-completeness").cells[1].state).toBe("missing");
    expect(row(model, "parcel-completeness").verdict).toBe("info");
  });

  it("sekcje BDOT/NID: liczby tylko dla available, no_match to wynik, reszta to brak danych", () => {
    const withHeritage = { ...fullResult(), heritage: HERITAGE_CASES.available };
    const noMatch = { ...fullResult(), heritage: HERITAGE_CASES.no_match };
    const unavailable = { ...fullResult(), heritage: HERITAGE_CASES.unavailable };
    const model = buildComparison([withHeritage, noMatch, unavailable]);
    const count = row(model, "heritage-count");
    expect(count.cells[0].state).toBe("value");
    expect(count.cells[1].state).toBe("none");
    expect(count.cells[2].state).toBe("missing");
    expect(count.cells[2].text).toContain("brak wyniku nie oznacza braku obiektów");
    expect(count.deltas).toEqual([null, null, "brak danych"]);
    expect(count.verdict).toBe("incomplete");
    // Brak sekcji w zapisie (zapis sprzed sekcji) to też brak danych.
    expect(row(model, "power-count").cells.every((c) => c.state === "missing")).toBe(true);
    expect(row(model, "landslides-count").cells[0].state).toBe("missing");
  });

  it("droga: najbliższa droga jako odległość i nazwa, no_match jako wynik", () => {
    const withRoad = { ...fullResult(), road_context: ROAD_CASES.available };
    const model = buildComparison([withRoad, withRoad]);
    expect(row(model, "road-distance").cells[0].state).toBe("value");
    expect(row(model, "road-name").cells[0].state).toBeDefined();
    const noRoad = { ...withRoad, road_context: { ...ROAD_CASES.available, status: "no_match" as const, nearest: null, reason_code: null } };
    const model2 = buildComparison([withRoad, noRoad]);
    expect(row(model2, "road-distance").cells[1].state).toBe("none");
    expect(row(model2, "road-distance").deltas[1]).toBeNull();
    expect(row(model2, "road-name").cells[1].state).toBe("none");
  });

  it("liczba różnic nie jest oceną: obejmuje różnice i braki danych, bez wierszy opisowych", () => {
    const model = buildComparison([fullResult(), other()]);
    const expected = model.rows.filter((r) => r.verdict === "different" || r.verdict === "incomplete").length;
    expect(model.differenceCount).toBe(expected);
    expect(model.differenceCount).toBeGreaterThan(0);
    expect(JSON.stringify(model)).not.toMatch(/ocena punktowa|ranking|lepsza/i);
  });

  it("obsługuje trzy działki i pokazuje różnicę względem pierwszej", () => {
    const model = buildComparison([fullResult(), other(), { ...other(), analysis_id: 47 }]);
    expect(model.headings).toHaveLength(3);
    expect(row(model, "parcel-area").deltas).toEqual([null, "+600 m²", "+600 m²"]);
  });
});

describe("parseShareLink", () => {
  it("rozpoznaje link udostępnienia z tokenem", () => {
    expect(parseShareLink("http://frontend:3000/a/123?t=v2.1.default.abc")).toEqual({ analysisId: 123, token: "v2.1.default.abc" });
    expect(parseShareLink("  /a/7/?t=tok ")).toEqual({ analysisId: 7, token: "tok" });
  });

  it("odrzuca link bez tokenu, z innej ścieżki i śmieci", () => {
    expect(parseShareLink("http://x/a/123")).toBeNull();
    expect(parseShareLink("http://x/a/0?t=z")).toBeNull();
    expect(parseShareLink("http://x/b/123?t=z")).toBeNull();
    expect(parseShareLink("http://x/a/12ab?t=z")).toBeNull();
    expect(parseShareLink("")).toBeNull();
    expect(parseShareLink("http://[")).toBeNull();
  });
});
