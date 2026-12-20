import type { StyleSpecification } from "maplibre-gl";

import {
  BASEMAP_LAYER_IDS,
  BASEMAP_SOURCE_IDS,
  type BasemapId,
  DEFAULT_BASEMAP,
  BASEMAP_CONFIG,
  OSM_MAX_ZOOM,
  ORTO_ATTRIBUTION,
  ORTO_MAX_ZOOM,
  ORTO_MIN_ZOOM,
} from "@/lib/basemap";

export const POLAND_CENTER: [number, number] = [19.5, 52.1];
export const POLAND_ZOOM = 6;

export const OSM_RASTER_STYLE: StyleSpecification = {
  version: 8,
  sources: {
    osm: {
      type: "raster",
      tiles: [BASEMAP_CONFIG.tilesUrl],
      tileSize: 256,
      // Proxy backendu obsługuje zoom 0–19: powyżej mapa powiększa kafle z19 zamiast prosić o nieistniejące. Tryb `direct`
      // (dev, E2E) zachowuje dotychczasowe zachowanie bez limitu źródła.
      ...(BASEMAP_CONFIG.mode === "proxy" ? { maxzoom: OSM_MAX_ZOOM } : {}),
      attribution: BASEMAP_CONFIG.attribution,
    },
  },
  layers: [
    {
      id: "osm",
      type: "raster",
      source: "osm",
    },
  ],
};

/** Ścieżka glifów serwowanych lokalnie z `public/map-fonts` (etykiety stref POG od z14). */
export const MAP_GLYPHS_PATH = "/map-fonts/{fontstack}/{range}.pbf";

export type MapStyleOptions = {
  /** Podkład widoczny na starcie (domyślnie OSM). Drugi podkład jest w stylu, ale ukryty. */
  basemap?: BasemapId;
  /** Adres kafli ortofotomapy z proxy backendu; `null`/brak — styl tylko z OSM. */
  ortoTilesUrl?: string | null;
};

/**
 * Styl z oboma podkładami jako warstwami rastrowymi: widoczna jest jedna, druga ma `visibility: none`. MapLibre nie
 * pobiera kafli źródła, którego żadna warstwa nie pokazuje, i pomija jego atrybucję — stąd brak żądań do ortofotomapy,
 * dopóki użytkownik jej nie wybierze. Przełączenie (`applyBasemap`) nie używa `setStyle`, więc warstwy dodane z kodu
 * przetrwają.
 */
export function basemapStyle(options: MapStyleOptions = {}): StyleSpecification {
  const { basemap = DEFAULT_BASEMAP, ortoTilesUrl = null } = options;
  const withOrto = Boolean(ortoTilesUrl);
  const active: BasemapId = basemap === "orto" && withOrto ? "orto" : "osm";
  const visibility = (id: BasemapId) => ({ visibility: id === active ? "visible" : "none" }) as const;

  return {
    version: 8,
    sources: {
      [BASEMAP_SOURCE_IDS.osm]: OSM_RASTER_STYLE.sources.osm,
      ...(withOrto && ortoTilesUrl
        ? {
            [BASEMAP_SOURCE_IDS.orto]: {
              type: "raster" as const,
              tiles: [ortoTilesUrl],
              tileSize: 256,
              minzoom: ORTO_MIN_ZOOM,
              // Powyżej zoomu 19 MapLibre powiększa kafle z19 (overzoom) zamiast prosić o nieistniejące z20.
              maxzoom: ORTO_MAX_ZOOM,
              attribution: ORTO_ATTRIBUTION,
            },
          }
        : {}),
    },
    layers: [
      {
        id: BASEMAP_LAYER_IDS.osm,
        type: "raster",
        source: BASEMAP_SOURCE_IDS.osm,
        layout: visibility("osm"),
      },
      ...(withOrto
        ? [
            {
              id: BASEMAP_LAYER_IDS.orto,
              type: "raster" as const,
              source: BASEMAP_SOURCE_IDS.orto,
              layout: visibility("orto"),
            },
          ]
        : []),
    ],
  };
}

/**
 * Styl bazowy z glifami hostowanymi przez własną aplikację. MapLibre pobiera glify w workerze, więc adres musi być
 * bezwzględny — budujemy go z origin strony; bez origin (SSR/testy) zwracany jest styl bez glifów.
 */
export function mapStyleWithGlyphs(
  origin: string | null | undefined,
  options?: MapStyleOptions,
): StyleSpecification {
  const base = options ? basemapStyle(options) : OSM_RASTER_STYLE;
  if (!origin) return base;
  return { ...base, glyphs: `${origin.replace(/\/$/, "")}${MAP_GLYPHS_PATH}` };
}
