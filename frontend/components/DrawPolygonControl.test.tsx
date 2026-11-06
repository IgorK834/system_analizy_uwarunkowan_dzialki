import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type * as maplibregl from "maplibre-gl";

import {
  DRAFT_FILL_LAYER_ID,
  DRAFT_LINE_LAYER_ID,
  DRAFT_POINT_LAYER_ID,
  DRAFT_SOURCE_ID,
  DrawPolygonControl,
} from "@/components/DrawPolygonControl";

type ClickHandler = (event: { lngLat: { lng: number; lat: number } }) => void;

function createMap() {
  const handlers = new Map<string, ClickHandler>();
  const sources = new Map<string, { setData: ReturnType<typeof vi.fn> }>();
  const layers = new Set<string>();
  const canvas = { style: { cursor: "" } };
  const doubleClickZoom = { enable: vi.fn(), disable: vi.fn() };
  const map = {
    on: vi.fn((name: string, handler: ClickHandler) => handlers.set(name, handler)),
    off: vi.fn((name: string) => handlers.delete(name)),
    getCanvas: () => canvas,
    doubleClickZoom,
    getSource: vi.fn((id: string) => sources.get(id)),
    addSource: vi.fn((id: string) => sources.set(id, { setData: vi.fn() })),
    removeSource: vi.fn((id: string) => sources.delete(id)),
    getLayer: vi.fn((id: string) => (layers.has(id) ? {} : undefined)),
    addLayer: vi.fn((layer: { id: string }) => layers.add(layer.id)),
    removeLayer: vi.fn((id: string) => layers.delete(id)),
  };
  const click = (lng: number, lat: number) => act(() => handlers.get("click")?.({ lngLat: { lng, lat } }));
  return { map: map as unknown as maplibregl.Map, raw: map, click, canvas, doubleClickZoom, sources, layers };
}

afterEach(cleanup);
let env: ReturnType<typeof createMap>;
beforeEach(() => {
  env = createMap();
});

const SQUARE: Array<[number, number]> = [
  [21.0, 52.2],
  [21.00146, 52.2],
  [21.00146, 52.2009],
  [21.0, 52.2009],
];

async function drawSquare() {
  await userEvent.click(screen.getByRole("button", { name: "Rysuj wielokąt" }));
  for (const [lng, lat] of SQUARE) env.click(lng, lat);
}

describe("DrawPolygonControl — flaga rysowania", () => {
  it("rodzic dostaje informację synchronicznie z kliknięciem (przed pierwszym kliknięciem w mapę)", async () => {
    const calls: boolean[] = [];
    render(<DrawPolygonControl map={env.map} loading={false} onAnalyze={vi.fn()} onActiveChange={(active) => calls.push(active)} />);
    await userEvent.click(screen.getByRole("button", { name: "Rysuj wielokąt" }));
    expect(calls).toEqual([true]);
    await userEvent.click(screen.getByRole("button", { name: "Anuluj" }));
    expect(calls).toEqual([true, false]);
  });
});

describe("DrawPolygonControl", () => {
  it("bez mapy nie pozwala zacząć", () => {
    render(<DrawPolygonControl map={null} loading={false} onAnalyze={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Rysuj wielokąt" })).toBeDisabled();
    expect(screen.getByText("Mapa nie jest jeszcze gotowa.")).toBeInTheDocument();
  });

  it("rysuje szkic na mapie, informuje rodzica i wysyła zamknięty wielokąt z nazwą", async () => {
    const onAnalyze = vi.fn();
    const onActiveChange = vi.fn();
    render(<DrawPolygonControl map={env.map} loading={false} onAnalyze={onAnalyze} onActiveChange={onActiveChange} />);
    await drawSquare();

    expect(onActiveChange).toHaveBeenLastCalledWith(true);
    expect(env.canvas.style.cursor).toBe("crosshair");
    expect(env.doubleClickZoom.disable).toHaveBeenCalled();
    expect([...env.layers].sort()).toEqual([DRAFT_FILL_LAYER_ID, DRAFT_LINE_LAYER_ID, DRAFT_POINT_LAYER_ID].sort());
    expect(env.sources.get(DRAFT_SOURCE_ID)?.setData).toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent("4/500");
    expect(screen.getByRole("status")).toHaveTextContent("ha");

    await userEvent.type(screen.getByLabelText(/Nazwa obszaru/), "  Mój plac ");
    await userEvent.click(screen.getByRole("button", { name: "Zakończ i analizuj obszar" }));

    expect(onAnalyze).toHaveBeenCalledTimes(1);
    const payload = onAnalyze.mock.calls[0][0];
    expect(payload.method).toBe("polygon");
    expect(payload.label).toBe("Mój plac");
    expect(payload.geometry.coordinates[0]).toHaveLength(5);
    expect(payload.geometry.coordinates[0][0]).toEqual(payload.geometry.coordinates[0][4]);
    // Po wysłaniu tryb rysowania się kończy, szkic znika, kursor wraca.
    expect(onActiveChange).toHaveBeenLastCalledWith(false);
    expect(env.layers.size).toBe(0);
    expect(env.canvas.style.cursor).toBe("");
    expect(env.doubleClickZoom.enable).toHaveBeenCalled();
  });

  it("cofa punkt, czyści szkic i anuluje klawiszem Esc", async () => {
    render(<DrawPolygonControl map={env.map} loading={false} onAnalyze={vi.fn()} />);
    await drawSquare();
    await userEvent.click(screen.getByRole("button", { name: "Cofnij punkt" }));
    expect(screen.getByRole("status")).toHaveTextContent("3/500");
    await userEvent.click(screen.getByRole("button", { name: "Wyczyść" }));
    expect(screen.getByRole("status")).toHaveTextContent("0/500");
    expect(screen.getByRole("button", { name: "Zakończ i analizuj obszar" })).toBeDisabled();
    await userEvent.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "Rysuj wielokąt" })).toBeInTheDocument();
  });

  it("blokuje wysłanie obrysu przecinającego sam siebie i podaje powód", async () => {
    render(<DrawPolygonControl map={env.map} loading={false} onAnalyze={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Rysuj wielokąt" }));
    for (const [lng, lat] of [[21.0, 52.2], [21.001, 52.201], [21.001, 52.2], [21.0, 52.201]]) env.click(lng, lat);
    expect(await screen.findByRole("alert")).toHaveTextContent("przecina sam siebie");
    expect(screen.getByRole("button", { name: "Zakończ i analizuj obszar" })).toBeDisabled();
  });

  // 503 kliknięć z kontrolą obrysu O(n²) po każdym: pod obciążeniem (równoległe testy) trwa dłużej niż domyślne 5 s.
  it("nie przyjmuje więcej wierzchołków niż limit", { timeout: 60_000 }, async () => {
    render(<DrawPolygonControl map={env.map} loading={false} onAnalyze={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Rysuj wielokąt" }));
    for (let i = 0; i < 503; i += 1) {
      const angle = (i / 503) * 2 * Math.PI;
      env.click(21 + Math.cos(angle) * 1e-3, 52 + Math.sin(angle) * 1e-3);
    }
    expect(screen.getByRole("status")).toHaveTextContent("500/500");
  });

  it("w trakcie analizy nie pozwala wysłać obrysu", async () => {
    const { rerender } = render(<DrawPolygonControl map={env.map} loading={false} onAnalyze={vi.fn()} />);
    await drawSquare();
    rerender(<DrawPolygonControl map={env.map} loading onAnalyze={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Analizuję…" })).toBeDisabled();
  });

  it("sprząta szkic i nasłuch po odmontowaniu", async () => {
    const { unmount } = render(<DrawPolygonControl map={env.map} loading={false} onAnalyze={vi.fn()} />);
    await drawSquare();
    unmount();
    expect(env.layers.size).toBe(0);
    expect(env.raw.off).toHaveBeenCalledWith("click", expect.any(Function));
  });
});
