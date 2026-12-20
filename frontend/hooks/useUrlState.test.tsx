import { act, renderHook } from "@testing-library/react";
import type * as maplibregl from "maplibre-gl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useUrlState, VIEW_FALLBACK_MS, VIEW_WRITE_DELAY_MS } from "@/hooks/useUrlState";
import type { BasemapId } from "@/lib/basemap";
import type { PogThemeId } from "@/lib/pogThemes";
import type { UrlState } from "@/lib/urlState";

class FakeMap {
  private handlers = new Map<string, Set<() => void>>();
  center = { lng: 20, lat: 52 };
  zoom = 6;
  jumpTo = vi.fn((options: { center: [number, number]; zoom: number }) => {
    this.center = { lng: options.center[0], lat: options.center[1] };
    this.zoom = options.zoom;
  });
  getCenter = () => this.center;
  getZoom = () => this.zoom;
  on(event: string, handler: () => void) {
    this.handlers.set(event, (this.handlers.get(event) ?? new Set()).add(handler));
  }
  once(event: string, handler: () => void) {
    const wrapper = () => {
      this.off(event, wrapper);
      handler();
    };
    this.on(event, wrapper);
  }
  off(event: string, handler: () => void) {
    this.handlers.get(event)?.delete(handler);
  }
  emit(event: string) {
    [...(this.handlers.get(event) ?? [])].forEach((handler) => handler());
  }
}

type Props = {
  enabled?: boolean;
  parcel: string | null | undefined;
  basemap: BasemapId;
  theme: PogThemeId;
};

function setup(initialUrl: string, initial: Props, withMap = true) {
  window.history.replaceState(null, "", initialUrl);
  const onRestore = vi.fn<(state: UrlState, absentMeansDefault: boolean) => void>();
  const map = new FakeMap();
  const hook = renderHook(
    (props: Props) =>
      useUrlState({
        enabled: props.enabled ?? true,
        map: withMap ? (map as unknown as maplibregl.Map) : null,
        parcel: props.parcel,
        basemap: props.basemap,
        theme: props.theme,
        onRestore,
      }),
    { initialProps: initial },
  );
  return { ...hook, map, onRestore };
}

const base: Props = { parcel: null, basemap: "osm", theme: "zones" };

describe("useUrlState (#332)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
    window.history.replaceState(null, "", "/");
  });

  async function settle() {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
  }

  it("przy otwarciu odczytuje adres i przekazuje go do odtworzenia (brak klucza nie nadpisuje preferencji)", async () => {
    const { onRestore } = setup("/?parcel=P.1&layer=orto", { ...base, parcel: undefined });
    await settle();
    expect(onRestore).toHaveBeenCalledWith(
      { parcel: "P.1", layer: "orto", theme: null, view: null },
      false,
    );
    // Zapis nie zdążył skasować parametrów z adresu przed odtworzeniem.
    expect(window.location.search).toContain("parcel=P.1");
  });

  it("wynik nowej analizy dopisuje wpis w historii, a zmiana podkładu i motywu kolejne", async () => {
    const { rerender } = setup("/", base);
    await settle();
    const pushSpy = vi.spyOn(window.history, "pushState");

    rerender({ ...base, parcel: "A.1" });
    expect(window.location.search).toBe("?parcel=A.1");
    rerender({ parcel: "A.1", basemap: "orto", theme: "zones" });
    expect(window.location.search).toBe("?parcel=A.1&layer=orto");
    rerender({ parcel: "A.1", basemap: "orto", theme: "ouz" as PogThemeId });
    expect(window.location.search).toContain("theme=ouz");
    expect(pushSpy).toHaveBeenCalledTimes(3);

    rerender({ parcel: null, basemap: "osm", theme: "zones" });
    expect(window.location.search).toBe("");
  });

  it("trwająca analiza (parcel undefined) nie kasuje parametru z adresu", async () => {
    const { rerender } = setup("/?parcel=P.1", { ...base, parcel: undefined });
    await settle();
    expect(window.location.search).toBe("?parcel=P.1");
    // Wynik odtworzony z adresu zastępuje wpis historii (replaceState), nie dokłada nowego.
    const pushSpy = vi.spyOn(window.history, "pushState");
    const replaceSpy = vi.spyOn(window.history, "replaceState");
    rerender({ ...base, parcel: "P.1/2" });
    expect(pushSpy).not.toHaveBeenCalled();
    expect(replaceSpy).toHaveBeenCalled();
    expect(window.location.search).toBe("?parcel=P.1%2F2");
  });

  it("popstate odtwarza stan z adresu, a brak klucza oznacza wartość domyślną", async () => {
    const { onRestore } = setup("/?parcel=A.1", { ...base, parcel: "A.1" });
    await settle();
    onRestore.mockClear();

    window.history.replaceState(null, "", "/");
    act(() => {
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(onRestore).toHaveBeenCalledWith({ parcel: null, layer: null, theme: null, view: null }, true);
  });

  it("widok z adresu bez parcely jest stosowany od razu, a ruch mapy zapisuje go z opóźnieniem", async () => {
    const { map } = setup("/?view=19.9,50.1,14", base);
    await settle();
    expect(map.jumpTo).toHaveBeenCalledWith({ center: [19.9, 50.1], zoom: 14 });

    map.center = { lng: 21, lat: 51 };
    map.zoom = 10.5;
    act(() => map.emit("moveend"));
    expect(window.location.search).toBe("?view=19.9,50.1,14");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(VIEW_WRITE_DELAY_MS);
    });
    expect(window.location.search).toBe("?view=21.00000%2C51.00000%2C10.50");
  });

  it("widok z parcelą czeka na dopasowanie kadru do wyniku (moveend) albo upływ czasu", async () => {
    const { map, rerender } = setup("/?parcel=A.1&view=19.9,50.1,14", { ...base, parcel: undefined });
    await settle();
    expect(map.jumpTo).not.toHaveBeenCalled();

    rerender({ ...base, parcel: "A.1" });
    expect(map.jumpTo).not.toHaveBeenCalled();
    act(() => map.emit("moveend"));
    expect(map.jumpTo).toHaveBeenCalledTimes(1);

    const second = setup("/?parcel=B.1&view=19.9,50.1,14", { ...base, parcel: "B.1" });
    await settle();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(VIEW_FALLBACK_MS);
    });
    expect(second.map.jumpTo).toHaveBeenCalledTimes(1);
  });

  it("na stronie zapisanej analizy (enabled=false) nie czyta ani nie przepisuje adresu z tokenem", async () => {
    const { rerender, onRestore, map } = setup("/a/5?t=sekret", { ...base, enabled: false });
    await settle();
    rerender({ ...base, enabled: false, parcel: "A.1", basemap: "orto" });
    map.emit("moveend");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(VIEW_WRITE_DELAY_MS);
    });
    expect(onRestore).not.toHaveBeenCalled();
    expect(window.location.pathname + window.location.search).toBe("/a/5?t=sekret");
  });
});
