import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  BASEMAP_LAYER_IDS,
  BASEMAP_STORAGE_KEY,
  DEFAULT_BASEMAP,
  ORTO_ATTRIBUTION,
  ORTO_MAX_ZOOM,
  OSM_ATTRIBUTION,
  OSM_DIRECT_TILES,
  OSM_PROXY_TILE_PATH,
  resolveBasemapConfig,
  applyBasemap,
  getBasemap,
  getEffectiveBasemap,
  isOrtoUnavailable,
  markOrtoUnavailable,
  ortoTilesUrl,
  parseBasemap,
  readStoredBasemap,
  resetBasemapStore,
  setBasemap,
  subscribeBasemap,
} from "@/lib/basemap";

function fakeMap(layerIds: string[]) {
  const setLayoutProperty = vi.fn();
  return {
    map: {
      getLayer: vi.fn((id: string) => (layerIds.includes(id) ? { id } : undefined)),
      setLayoutProperty,
    } as unknown as Parameters<typeof applyBasemap>[0],
    setLayoutProperty,
  };
}

describe("podkład mapy — stan i zapis wyboru", () => {
  beforeEach(() => {
    resetBasemapStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    resetBasemapStore();
  });

  it("domyślnie OSM, a nieznane wartości są odrzucane", () => {
    expect(DEFAULT_BASEMAP).toBe("osm");
    expect(parseBasemap("orto")).toBe("orto");
    expect(parseBasemap("osm")).toBe("osm");
    for (const value of ["ORTO", "satellite", "", null, undefined, 3, {}]) {
      expect(parseBasemap(value)).toBeNull();
    }
    expect(readStoredBasemap()).toBe("osm");
    expect(getBasemap()).toBe("osm");
  });

  it("odczytuje zapamiętany wybór i zapisuje zmianę", () => {
    window.localStorage.setItem(BASEMAP_STORAGE_KEY, "orto");
    expect(readStoredBasemap()).toBe("orto");
    expect(getBasemap()).toBe("orto");

    setBasemap("osm");
    expect(window.localStorage.getItem(BASEMAP_STORAGE_KEY)).toBe("osm");
    expect(getBasemap()).toBe("osm");
  });

  it("uszkodzona wartość w magazynie daje OSM", () => {
    for (const corrupt of ["{\"basemap\":\"orto\"}", "orto ", "null", "\u0000", "x".repeat(10_000)]) {
      window.localStorage.setItem(BASEMAP_STORAGE_KEY, corrupt);
      expect(readStoredBasemap()).toBe("osm");
    }
  });

  it("niedostępny magazyn (wyjątek przy odczycie, zapisie i dostępie) nie psuje przełączania", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    expect(readStoredBasemap()).toBe("osm");
    vi.restoreAllMocks();

    const localStorageSpy = vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    resetBasemapStore();
    expect(getBasemap()).toBe("osm");
    const listener = vi.fn();
    subscribeBasemap(listener);
    setBasemap("orto");
    expect(getBasemap()).toBe("orto");
    expect(listener).toHaveBeenCalledOnce();
    localStorageSpy.mockRestore();
  });

  it("pełny magazyn (QuotaExceededError przy zapisie) zostawia wybór w pamięci strony", () => {
    const setItem = vi.fn(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    const original = window.localStorage;
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      value: { ...original, getItem: () => null, setItem },
    });
    try {
      resetBasemapStore();
      setBasemap("orto");
      expect(setItem).toHaveBeenCalled();
      expect(getBasemap()).toBe("orto");
    } finally {
      Object.defineProperty(window, "localStorage", { configurable: true, value: original });
    }
  });

  it("powiadamia subskrybentów tylko o realnej zmianie i ignoruje nieznaną wartość", () => {
    const listener = vi.fn();
    const unsubscribe = subscribeBasemap(listener);

    setBasemap("osm");
    expect(listener).not.toHaveBeenCalled();
    setBasemap("orto");
    expect(listener).toHaveBeenCalledTimes(1);
    setBasemap("satellite" as never);
    expect(getBasemap()).toBe("orto");
    expect(listener).toHaveBeenCalledTimes(1);

    unsubscribe();
    setBasemap("osm");
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("awaria ortofotomapy zmienia tylko widok, nie zapisany wybór; jawny wybór zdejmuje awarię", () => {
    const listener = vi.fn();
    subscribeBasemap(listener);
    setBasemap("orto");
    listener.mockClear();

    markOrtoUnavailable();
    markOrtoUnavailable();
    expect(listener).toHaveBeenCalledTimes(1);
    expect(isOrtoUnavailable()).toBe(true);
    expect(getEffectiveBasemap()).toBe("osm");
    expect(getBasemap()).toBe("orto");
    expect(window.localStorage.getItem(BASEMAP_STORAGE_KEY)).toBe("orto");

    setBasemap("orto");
    expect(isOrtoUnavailable()).toBe(false);
    expect(getEffectiveBasemap()).toBe("orto");
    expect(listener).toHaveBeenCalledTimes(2);

    markOrtoUnavailable();
    setBasemap("osm");
    expect(isOrtoUnavailable()).toBe(false);
    expect(getEffectiveBasemap()).toBe("osm");
  });

  it("synchronizuje wybór z innej karty przez zdarzenie storage", () => {
    const listener = vi.fn();
    const unsubscribe = subscribeBasemap(listener);
    expect(getBasemap()).toBe("osm");

    window.localStorage.setItem(BASEMAP_STORAGE_KEY, "orto");
    window.dispatchEvent(new StorageEvent("storage", { key: BASEMAP_STORAGE_KEY }));
    expect(getBasemap()).toBe("orto");
    expect(listener).toHaveBeenCalledTimes(1);

    // Inny klucz i brak zmiany nie powiadamiają.
    window.dispatchEvent(new StorageEvent("storage", { key: "inny" }));
    window.dispatchEvent(new StorageEvent("storage", { key: BASEMAP_STORAGE_KEY }));
    expect(listener).toHaveBeenCalledTimes(1);

    // Wyczyszczenie magazynu w innej karcie wraca do OSM.
    window.localStorage.clear();
    window.dispatchEvent(new StorageEvent("storage", { key: null }));
    expect(getBasemap()).toBe("osm");
    unsubscribe();
  });

  it("applyBasemap przełącza wyłącznie widoczność warstw podkładu", () => {
    const { map, setLayoutProperty } = fakeMap(["osm", "orto", "mpzp-wms"]);

    applyBasemap(map, "orto");
    expect(setLayoutProperty).toHaveBeenCalledWith("orto", "visibility", "visible");
    expect(setLayoutProperty).toHaveBeenCalledWith("osm", "visibility", "none");
    expect(setLayoutProperty).toHaveBeenCalledTimes(2);

    setLayoutProperty.mockClear();
    applyBasemap(map, "osm");
    expect(setLayoutProperty).toHaveBeenCalledWith("osm", "visibility", "visible");
    expect(setLayoutProperty).toHaveBeenCalledWith("orto", "visibility", "none");
  });

  it("bez warstwy ORTO (brak adresu API) zostaje widoczny OSM", () => {
    const { map, setLayoutProperty } = fakeMap(["osm"]);

    applyBasemap(map, "orto");

    expect(setLayoutProperty).toHaveBeenCalledExactlyOnceWith("osm", "visibility", "visible");
    expect(BASEMAP_LAYER_IDS).toEqual({ osm: "osm", orto: "orto" });
  });

  it("adres kafli ortofotomapy wskazuje proxy backendu, nigdy Geoportal", () => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test/");
    expect(ortoTilesUrl()).toBe("https://api.example.test/api/v1/map/tiles/orto/{z}/{x}/{y}.jpg");
    expect(ortoTilesUrl()).not.toContain("geoportal.gov.pl/wss");

    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "");
    expect(ortoTilesUrl()).toBeNull();
  });

  it("atrybucja ortofotomapy wskazuje GUGiK / Geoportal, a zoom odpowiada usłudze", () => {
    expect(ORTO_ATTRIBUTION).toContain("GUGiK");
    expect(ORTO_ATTRIBUTION).toContain("https://www.geoportal.gov.pl/");
    expect(ORTO_MAX_ZOOM).toBe(19);
  });

  describe("konfiguracja podkładu BASEMAP_* (#343)", () => {
    it("tryb proxy kieruje kafle do backendu i nigdy do tile.openstreetmap.org", () => {
      vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://dzialki.example.pl/");
      const config = resolveBasemapConfig({ mode: "proxy" });
      expect(config).toMatchObject({
        mode: "proxy",
        tilesUrl: "https://dzialki.example.pl/api/v1/map/tiles/osm/{z}/{x}/{y}.png",
        showDevNote: false,
      });
      expect(config.tilesUrl).not.toContain("openstreetmap.org");
      expect(OSM_PROXY_TILE_PATH).toBe("/api/v1/map/tiles/osm/{z}/{x}/{y}.png");
    });

    it("domyślnie (dev) kafle idą bezpośrednio z OSM z widoczną notatką; notatkę można wyłączyć", () => {
      expect(resolveBasemapConfig({})).toMatchObject({ mode: "direct", tilesUrl: OSM_DIRECT_TILES, showDevNote: true });
      expect(resolveBasemapConfig({ mode: "direct", devNote: "false" }).showDevNote).toBe(false);
      expect(resolveBasemapConfig({ mode: "cokolwiek" }).mode).toBe("direct");
    });

    it("tryb proxy bez adresu API wraca do direct (mapa nie zostaje bez podkładu)", () => {
      vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "");
      expect(resolveBasemapConfig({ mode: "proxy" })).toMatchObject({ mode: "direct", tilesUrl: OSM_DIRECT_TILES });
    });

    it("atrybucja jest zawsze niepusta: własny tekst dostawcy zastępuje domyślny, pusty nie wyłącza atrybucji", () => {
      expect(resolveBasemapConfig({}).attribution).toBe(OSM_ATTRIBUTION);
      expect(resolveBasemapConfig({ attribution: "   " }).attribution).toBe(OSM_ATTRIBUTION);
      expect(resolveBasemapConfig({ attribution: "© MapTiler © OpenStreetMap contributors" }).attribution).toContain(
        "MapTiler",
      );
      expect(OSM_ATTRIBUTION).toContain("OpenStreetMap");
    });
  });
});
