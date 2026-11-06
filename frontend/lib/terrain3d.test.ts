import { beforeEach, describe, expect, it, vi } from "vitest";
import type * as maplibregl from "maplibre-gl";

import { POG_EXTRUSION_LAYER_ORDER } from "@/lib/pogLayers";
import {
  EXAGGERATION_MAX,
  PITCH_MAX,
  TERRAIN_SOURCE_ID,
  UNAVAILABLE_MESSAGES,
  canUseWebGl,
  clamp,
  demoRegionNames,
  disable3d,
  enable3d,
  fetchTerrain3dMetadata,
  insideDemoRegion,
  isDemTileFailure,
  isTerrain3dMetadata,
  resetView,
  terrainDemSource,
  updateExaggeration,
  updatePitch,
  verticalScaleLabel,
} from "@/lib/terrain3d";
import { buildPogState, createPogMapMock } from "@/test/pogFixtures";
import { buildTerrainMetadata } from "@/test/terrain3dFixtures";

function build3dMap() {
  const mock = createPogMapMock();
  const map = Object.assign(mock.map, {
    setTerrain: vi.fn(),
    easeTo: vi.fn(),
    setPitch: vi.fn(),
    getCenter: vi.fn(() => ({ lng: 19.94, lat: 50.06 })),
  });
  return { ...mock, map: map as unknown as maplibregl.Map & typeof map };
}

describe("terrain3d", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.example.test/");
  });

  it("clamp ogranicza zakres i traktuje wartości nieskończone jako minimum", () => {
    expect(clamp(5, 0, 3)).toBe(3);
    expect(clamp(-1, 0, 3)).toBe(0);
    expect(clamp(Number.NaN, 1, 3)).toBe(1);
    expect(clamp(2, 1, 3)).toBe(2);
  });

  it("canUseWebGl: kontekst webgl2/webgl albo brak i wyjątek", () => {
    const doc = (getContext: (kind: string) => unknown) =>
      ({ createElement: () => ({ getContext }) }) as unknown as Document;
    expect(canUseWebGl(doc(() => ({})))).toBe(true);
    expect(canUseWebGl(doc((kind) => (kind === "webgl" ? {} : null)))).toBe(true);
    expect(canUseWebGl(doc(() => null))).toBe(false);
    expect(canUseWebGl(doc(() => { throw new Error("blocked"); }))).toBe(false);
  });

  it("insideDemoRegion sprawdza obwiednie gmin korpusu", () => {
    const { demo_communes } = buildTerrainMetadata();
    expect(insideDemoRegion(19.94, 50.06, demo_communes)).toBe(true);
    expect(insideDemoRegion(18.65, 54.35, demo_communes)).toBe(false);
    expect(demoRegionNames(demo_communes)).toBe("Kraków, Pisz");
  });

  it("podpis skali pionowej rozdziela teren (×) od ekstruzji (1:1)", () => {
    expect(verticalScaleLabel(1)).toContain("×1");
    expect(verticalScaleLabel(1.5)).toContain("×1,5");
    expect(verticalScaleLabel(2)).toContain("1:1");
  });

  it("walidacja kontraktu metadanych odrzuca niepełne odpowiedzi", () => {
    expect(isTerrain3dMetadata(buildTerrainMetadata())).toBe(true);
    expect(isTerrain3dMetadata(null)).toBe(false);
    expect(isTerrain3dMetadata({ ...buildTerrainMetadata(), encoding: "mapbox" })).toBe(false);
    expect(isTerrain3dMetadata({ ...buildTerrainMetadata(), tile_url_template: "http://evil/{z}" })).toBe(false);
    expect(isTerrain3dMetadata({ ...buildTerrainMetadata(), heights: null })).toBe(false);
  });

  it("fetchTerrain3dMetadata: poprawna odpowiedź, błąd HTTP i zły kontrakt", async () => {
    const ok = vi.fn(async () => new Response(JSON.stringify(buildTerrainMetadata()), { status: 200 }));
    await expect(fetchTerrain3dMetadata({ fetchImpl: ok as never })).resolves.toMatchObject({ encoding: "terrarium" });
    expect(ok).toHaveBeenCalledWith("http://api.example.test/api/v1/map/terrain/metadata", expect.anything());
    await expect(
      fetchTerrain3dMetadata({ fetchImpl: (async () => new Response("", { status: 503 })) as never }),
    ).rejects.toThrow("HTTP 503");
    await expect(
      fetchTerrain3dMetadata({ fetchImpl: (async () => new Response("{}", { status: 200 })) as never }),
    ).rejects.toThrow("kontrakt");
  });

  it("źródło raster-dem ma bezwzględny adres kafli, kodowanie Terrarium i zakres powiększeń z API", () => {
    expect(terrainDemSource(buildTerrainMetadata())).toEqual({
      type: "raster-dem",
      tiles: ["http://api.example.test/api/v1/map/terrain/{z}/{x}/{y}.png"],
      tileSize: 256,
      encoding: "terrarium",
      minzoom: 9,
      maxzoom: 13,
      attribution: "Źródło: NMT, GUGiK.",
    });
  });

  it("enable3d dodaje DEM, ustawia teren z przewyższeniem, dodaje ekstruzję i pochyla kamerę — bez ruszania warstw 2D", async () => {
    const { map, layers, sources } = build3dMap();
    const { addPogLayers } = await import("@/lib/pogLayers");
    const state = buildPogState();
    addPogLayers(map, state, "height", "all");
    const before2d = layers.size;

    enable3d(map, { metadata: buildTerrainMetadata(), pogState: state, theme: "height", statusFilter: "all", pitch: 60, exaggeration: 1.5 });
    expect(sources.get(TERRAIN_SOURCE_ID)).toMatchObject({ type: "raster-dem" });
    expect(map.setTerrain).toHaveBeenCalledWith({ source: TERRAIN_SOURCE_ID, exaggeration: 1.5 });
    expect(map.easeTo).toHaveBeenCalledWith(expect.objectContaining({ pitch: 60 }));
    expect(layers.size).toBe(before2d + POG_EXTRUSION_LAYER_ORDER.length);

    // ponowne włączenie jest idempotentne
    enable3d(map, { metadata: buildTerrainMetadata(), pogState: state, theme: "height", statusFilter: "all", pitch: 60, exaggeration: 1 });
    expect(layers.size).toBe(before2d + POG_EXTRUSION_LAYER_ORDER.length);
  });

  it("enable3d ogranicza przewyższenie i pochylenie do zakresu z metadanych i działa bez stanu POG", () => {
    const { map, layers } = build3dMap();
    enable3d(map, { metadata: buildTerrainMetadata(), pogState: null, theme: "zones", statusFilter: "all", pitch: 999, exaggeration: 99 });
    expect(map.setTerrain).toHaveBeenCalledWith({ source: TERRAIN_SOURCE_ID, exaggeration: EXAGGERATION_MAX });
    expect(map.easeTo).toHaveBeenCalledWith(expect.objectContaining({ pitch: PITCH_MAX }));
    expect(layers.size).toBe(0);
  });

  it("disable3d usuwa teren, ekstruzję i DEM, a kamerę wraca do widoku z góry; warstwy 2D zostają", async () => {
    const { map, layers, sources } = build3dMap();
    const { addPogLayers } = await import("@/lib/pogLayers");
    const state = buildPogState();
    addPogLayers(map, state, "zones", "all");
    const before2d = layers.size;
    enable3d(map, { metadata: buildTerrainMetadata(), pogState: state, theme: "zones", statusFilter: "all", pitch: 60, exaggeration: 1 });
    disable3d(map);
    expect(map.setTerrain).toHaveBeenLastCalledWith(null);
    expect(sources.has(TERRAIN_SOURCE_ID)).toBe(false);
    expect(layers.size).toBe(before2d);
    expect(map.easeTo).toHaveBeenLastCalledWith(expect.objectContaining({ pitch: 0, bearing: 0 }));
  });

  it("disable3d toleruje brak terenu do zdjęcia", () => {
    const { map } = build3dMap();
    map.setTerrain.mockImplementation(() => {
      throw new Error("brak terenu");
    });
    expect(() => disable3d(map)).not.toThrow();
  });

  it("updateExaggeration/updatePitch/resetView ograniczają wartości i resetują do domyślnych", () => {
    const { map, sources } = build3dMap();
    updateExaggeration(map, 2); // bez źródła DEM nic nie robi
    expect(map.setTerrain).not.toHaveBeenCalled();
    sources.set(TERRAIN_SOURCE_ID, {});
    updateExaggeration(map, 9);
    expect(map.setTerrain).toHaveBeenCalledWith({ source: TERRAIN_SOURCE_ID, exaggeration: EXAGGERATION_MAX });
    updatePitch(map, 200);
    expect(map.setPitch).toHaveBeenCalledWith(PITCH_MAX); // natychmiast, bez animacji przerywanej kolejnymi zmianami
    updatePitch(map, -5);
    expect(map.setPitch).toHaveBeenLastCalledWith(0);
    resetView(map, { pitch_default: 60, exaggeration_default: 1 });
    expect(map.setTerrain).toHaveBeenLastCalledWith({ source: TERRAIN_SOURCE_ID, exaggeration: 1 });
    expect(map.easeTo).toHaveBeenLastCalledWith(expect.objectContaining({ pitch: 60, bearing: 0 }));
  });

  it("isDemTileFailure ignoruje brak kafla poza korpusem (404) i błędy innych źródeł", () => {
    expect(isDemTileFailure({ sourceId: TERRAIN_SOURCE_ID, error: { status: 404 } })).toBe(false);
    expect(isDemTileFailure({ sourceId: TERRAIN_SOURCE_ID, error: { status: 503 } })).toBe(true);
    expect(isDemTileFailure({ sourceId: TERRAIN_SOURCE_ID, error: null })).toBe(true);
    expect(isDemTileFailure({ sourceId: "inne", error: { status: 503 } })).toBe(false);
  });

  it("komunikaty niedostępności istnieją dla każdego powodu i nie sugerują braku wysokości w planie", () => {
    for (const message of Object.values(UNAVAILABLE_MESSAGES)) expect(message.length).toBeGreaterThan(20);
    expect(UNAVAILABLE_MESSAGES.outside_demo_region).toContain("nie znaczy");
  });
});
