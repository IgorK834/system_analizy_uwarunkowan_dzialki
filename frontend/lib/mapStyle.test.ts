import { describe, expect, it } from "vitest";

import {
  MAP_GLYPHS_PATH,
  OSM_RASTER_STYLE,
  POLAND_CENTER,
  POLAND_ZOOM,
  basemapStyle,
  mapStyleWithGlyphs,
} from "@/lib/mapStyle";

describe("styl mapy", () => {
  it("używa kafli OSM z atrybucją i startuje nad Polską", () => {
    expect(POLAND_CENTER).toEqual([19.5, 52.1]);
    expect(POLAND_ZOOM).toBe(6);
    expect(OSM_RASTER_STYLE.sources.osm).toMatchObject({
      type: "raster",
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256,
      attribution: expect.stringContaining("OpenStreetMap"),
    });
    expect(OSM_RASTER_STYLE.layers[0]).toMatchObject({
      id: "osm",
      type: "raster",
      source: "osm",
    });
  });

  it("dodaje glify z własnej aplikacji (bezwzględny adres) albo zwraca styl bazowy bez origin", () => {
    expect(MAP_GLYPHS_PATH).toBe("/map-fonts/{fontstack}/{range}.pbf");
    expect(mapStyleWithGlyphs("https://app.example.pl/").glyphs).toBe(
      "https://app.example.pl/map-fonts/{fontstack}/{range}.pbf",
    );
    expect(mapStyleWithGlyphs(null)).toBe(OSM_RASTER_STYLE);
    expect(OSM_RASTER_STYLE.glyphs).toBeUndefined();
  });

  it("styl z podkładami ma obie warstwy rastrowe, a widoczna jest tylko wybrana (AU-305)", () => {
    const url = "https://api.example.test/api/v1/map/tiles/orto/{z}/{x}/{y}.jpg";

    const osm = basemapStyle({ basemap: "osm", ortoTilesUrl: url });
    expect(osm.layers.map((layer) => [layer.id, layer.layout?.visibility])).toEqual([
      ["osm", "visible"],
      ["orto", "none"],
    ]);

    const orto = basemapStyle({ basemap: "orto", ortoTilesUrl: url });
    expect(orto.layers.map((layer) => [layer.id, layer.layout?.visibility])).toEqual([
      ["osm", "none"],
      ["orto", "visible"],
    ]);
    expect(orto.sources.orto).toMatchObject({
      type: "raster",
      tiles: [url],
      tileSize: 256,
      minzoom: 0,
      maxzoom: 19,
      attribution: expect.stringContaining("GUGiK"),
    });
    // OSM zostaje dokładnie takim źródłem jak dotąd (atrybucja OpenStreetMap).
    expect(orto.sources.osm).toEqual(OSM_RASTER_STYLE.sources.osm);
  });

  it("bez adresu API styl ma wyłącznie OSM, także gdy zapamiętano ortofotomapę", () => {
    const style = basemapStyle({ basemap: "orto", ortoTilesUrl: null });
    expect(Object.keys(style.sources)).toEqual(["osm"]);
    expect(style.layers.map((layer) => [layer.id, layer.layout?.visibility])).toEqual([["osm", "visible"]]);
    expect(basemapStyle().layers).toHaveLength(1);
  });

  it("mapStyleWithGlyphs przenosi opcje podkładu i glify", () => {
    const style = mapStyleWithGlyphs("https://app.example.pl", {
      basemap: "orto",
      ortoTilesUrl: "https://api.example.test/t/{z}/{x}/{y}.jpg",
    });
    expect(style.glyphs).toBe("https://app.example.pl/map-fonts/{fontstack}/{range}.pbf");
    expect(style.layers.find((layer) => layer.id === "orto")?.layout?.visibility).toBe("visible");
    expect(
      mapStyleWithGlyphs(null, { basemap: "osm", ortoTilesUrl: "https://api.example.test/t/{z}/{x}/{y}.jpg" }).glyphs,
    ).toBeUndefined();
  });
});
