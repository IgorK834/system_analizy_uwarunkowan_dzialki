import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type * as maplibregl from "maplibre-gl";

import { useTerrain3d } from "@/hooks/useTerrain3d";
import { POG_EXTRUSION_LAYER_ORDER, addPogLayers } from "@/lib/pogLayers";
import { TERRAIN_SOURCE_ID } from "@/lib/terrain3d";
import { buildPogState, createPogMapMock } from "@/test/pogFixtures";
import { buildTerrainMetadata } from "@/test/terrain3dFixtures";

const webgl = vi.hoisted(() => ({ value: true }));
vi.mock("@/lib/terrain3d", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/terrain3d")>()),
  canUseWebGl: () => webgl.value,
}));

type Handler = (event?: unknown) => void;

function buildMap(center = { lng: 19.94, lat: 50.06 }) {
  const mock = createPogMapMock();
  const handlers = new Map<string, Set<Handler>>();
  const map = Object.assign(mock.map, {
    setTerrain: vi.fn(),
    easeTo: vi.fn(),
    setPitch: vi.fn(),
    getCenter: vi.fn(() => center),
    getPitch: vi.fn(() => 48.4),
    on: vi.fn((name: string, handler: Handler) => {
      handlers.set(name, (handlers.get(name) ?? new Set()).add(handler));
    }),
    off: vi.fn((name: string, handler: Handler) => handlers.get(name)?.delete(handler)),
  });
  const emit = (name: string, event?: unknown) => handlers.get(name)?.forEach((handler) => handler(event));
  return { ...mock, map: map as unknown as maplibregl.Map & typeof map, emit };
}

function stubMetadata(metadata: unknown = buildTerrainMetadata(), ok = true) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => (ok ? new Response(JSON.stringify(metadata), { status: 200 }) : new Response("", { status: 503 }))),
  );
}

const baseParams = (map: maplibregl.Map | null) => ({
  map,
  pogState: buildPogState(),
  theme: "height" as const,
  statusFilter: "all" as const,
});

describe("useTerrain3d", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.example.test/");
    webgl.value = true;
    stubMetadata();
  });

  it("włącza 3D w gminie korpusu i wraca do 2D, zostawiając warstwy 2D, motyw i filtr bez zmian", async () => {
    const { map, layers } = buildMap();
    addPogLayers(map, buildPogState(), "height", "all");
    const before2d = layers.size;
    const { result } = renderHook(() => useTerrain3d(baseParams(map)));
    await waitFor(() => expect(result.current.metadata).not.toBeNull());
    expect(result.current.insideRegion).toBe(true);
    expect(result.current.mode).toBe("2d");

    act(() => result.current.setMode("3d"));
    expect(result.current.mode).toBe("3d");
    expect(result.current.status).toBe("ready");
    expect(layers.size).toBe(before2d + POG_EXTRUSION_LAYER_ORDER.length);

    act(() => result.current.setMode("2d"));
    expect(result.current.mode).toBe("2d");
    expect(result.current.status).toBe("off");
    expect(layers.size).toBe(before2d);
    expect(map.getSource(TERRAIN_SOURCE_ID)).toBeUndefined();
  });

  it("poza gminami korpusu zostaje 2D z powodem outside_demo_region", async () => {
    const { map } = buildMap({ lng: 18.65, lat: 54.35 });
    const { result } = renderHook(() => useTerrain3d(baseParams(map)));
    await waitFor(() => expect(result.current.metadata).not.toBeNull());
    expect(result.current.insideRegion).toBe(false);
    act(() => result.current.setMode("3d"));
    expect(result.current.mode).toBe("2d");
    expect(result.current.status).toBe("unavailable");
    expect(result.current.unavailableReason).toBe("outside_demo_region");
    expect(map.setTerrain).not.toHaveBeenCalledWith(expect.objectContaining({ source: TERRAIN_SOURCE_ID }));
  });

  it("bez WebGL 3D jest niedostępne, a mapa 2D nie jest ruszana", async () => {
    webgl.value = false;
    const { map } = buildMap();
    const { result } = renderHook(() => useTerrain3d(baseParams(map)));
    await waitFor(() => expect(result.current.metadataLoading).toBe(false));
    act(() => result.current.setMode("3d"));
    expect(result.current.webgl).toBe(false);
    expect(result.current.mode).toBe("2d");
    expect(result.current.unavailableReason).toBe("no_webgl");
  });

  it("błąd metadanych (brak NMT) daje widok 2D i powód metadata_failed", async () => {
    stubMetadata(null, false);
    const { map } = buildMap();
    const { result } = renderHook(() => useTerrain3d(baseParams(map)));
    await waitFor(() => expect(result.current.metadataLoading).toBe(false));
    expect(result.current.metadata).toBeNull();
    expect(result.current.insideRegion).toBeNull();
    act(() => result.current.setMode("3d"));
    expect(result.current.mode).toBe("2d");
    expect(result.current.unavailableReason).toBe("metadata_failed");
  });

  it("wyłączone kafle po stronie serwera dają powód disabled", async () => {
    stubMetadata(buildTerrainMetadata({ enabled: false }));
    const { map } = buildMap();
    const { result } = renderHook(() => useTerrain3d(baseParams(map)));
    await waitFor(() => expect(result.current.metadata).not.toBeNull());
    act(() => result.current.setMode("3d"));
    expect(result.current.unavailableReason).toBe("disabled");
  });

  it("awaria renderu przy włączaniu cofa do 2D (render_failed)", async () => {
    const { map } = buildMap();
    map.setTerrain.mockImplementationOnce(() => {
      throw new Error("WebGL context lost");
    });
    const { result } = renderHook(() => useTerrain3d(baseParams(map)));
    await waitFor(() => expect(result.current.metadata).not.toBeNull());
    act(() => result.current.setMode("3d"));
    expect(result.current.mode).toBe("2d");
    expect(result.current.unavailableReason).toBe("render_failed");
  });

  it("suwaki ograniczają wartości do zakresu, reset przywraca domyślne, a mapa dostaje zmiany", async () => {
    const { map } = buildMap();
    const { result } = renderHook(() => useTerrain3d(baseParams(map)));
    await waitFor(() => expect(result.current.metadata).not.toBeNull());
    act(() => result.current.setMode("3d"));
    act(() => result.current.setPitch(500));
    expect(result.current.pitch).toBe(75);
    expect(map.setPitch).toHaveBeenLastCalledWith(75);
    act(() => result.current.setExaggeration(2.5));
    expect(result.current.exaggeration).toBe(2.5);
    expect(map.setTerrain).toHaveBeenLastCalledWith({ source: TERRAIN_SOURCE_ID, exaggeration: 2.5 });
    act(() => result.current.reset());
    expect(result.current.pitch).toBe(60);
    expect(result.current.exaggeration).toBe(1);
  });

  it("brak kafli DEM (503) przełącza status na dem_unavailable, a 404 poza korpusem jest ignorowany", async () => {
    const { map, emit } = buildMap();
    const { result } = renderHook(() => useTerrain3d(baseParams(map)));
    await waitFor(() => expect(result.current.metadata).not.toBeNull());
    act(() => result.current.setMode("3d"));
    act(() => emit("error", { sourceId: TERRAIN_SOURCE_ID, error: { status: 404 } }));
    expect(result.current.status).toBe("ready");
    act(() => emit("error", { sourceId: TERRAIN_SOURCE_ID, error: { status: 503 } }));
    expect(result.current.status).toBe("dem_unavailable");
    expect(result.current.mode).toBe("3d");
  });

  it("pochylenie zmienione myszą synchronizuje suwak, a ruch mapy odświeża informację o obszarze", async () => {
    const { map, emit } = buildMap();
    const { result } = renderHook(() => useTerrain3d(baseParams(map)));
    await waitFor(() => expect(result.current.metadata).not.toBeNull());
    act(() => result.current.setMode("3d"));
    act(() => emit("pitchend"));
    expect(result.current.pitch).toBe(48);
    map.getCenter.mockReturnValue({ lng: 18.65, lat: 54.35 });
    act(() => emit("moveend"));
    expect(result.current.insideRegion).toBe(false);
  });

  it("odtwarza ekstruzję po zmianie stanu krajowego POG, gdy 3D jest włączone", async () => {
    const { map, layers } = buildMap();
    let state = buildPogState();
    const { result, rerender } = renderHook(() => useTerrain3d({ ...baseParams(map), pogState: state }));
    await waitFor(() => expect(result.current.metadata).not.toBeNull());
    addPogLayers(map, state, "height", "all");
    act(() => result.current.setMode("3d"));
    for (const id of POG_EXTRUSION_LAYER_ORDER) layers.delete(id); // MapView odtworzył warstwy POG bez ekstruzji
    state = buildPogState({ state_id: 43 });
    rerender();
    expect([...layers.keys()].filter((id) => POG_EXTRUSION_LAYER_ORDER.includes(id))).toHaveLength(POG_EXTRUSION_LAYER_ORDER.length);
  });

  it("bez mapy przełączenie na 3D kończy się widokiem 2D i nie rzuca wyjątku", async () => {
    const { result } = renderHook(() => useTerrain3d(baseParams(null)));
    await waitFor(() => expect(result.current.metadataLoading).toBe(false));
    act(() => result.current.setMode("3d"));
    expect(result.current.mode).toBe("2d");
    expect(result.current.unavailableReason).toBe("metadata_failed");
  });
});
