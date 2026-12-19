import type * as maplibregl from "maplibre-gl";

/**
 * Pomocnicze funkcje zarządzające warstwami GeoJSON wyniku na wspólnej instancji mapy (wydzielone z ResultPanel).
 * Nigdy nie tworzą drugiej instancji MapLibre — pracują na mapie przekazanej z page.tsx.
 */

export function toFeatureCollection(
  items: Array<Record<string, unknown> | null>,
): Record<string, unknown> | null {
  const features = items.flatMap((item) => {
    if (!item) return [];
    if (item.type === "FeatureCollection" && Array.isArray(item.features)) {
      return item.features.filter(
        (feature): feature is Record<string, unknown> =>
          Boolean(feature) && typeof feature === "object",
      );
    }
    return [item];
  });
  return features.length > 0
    ? { type: "FeatureCollection", features }
    : null;
}

export function geojsonBounds(
  geojson: Record<string, unknown>,
): [[number, number], [number, number]] | null {
  let minLng = Number.POSITIVE_INFINITY;
  let minLat = Number.POSITIVE_INFINITY;
  let maxLng = Number.NEGATIVE_INFINITY;
  let maxLat = Number.NEGATIVE_INFINITY;

  const includeCoordinates = (value: unknown): void => {
    if (!Array.isArray(value)) return;
    if (
      value.length >= 2 &&
      typeof value[0] === "number" &&
      typeof value[1] === "number" &&
      Number.isFinite(value[0]) &&
      Number.isFinite(value[1])
    ) {
      minLng = Math.min(minLng, value[0]);
      minLat = Math.min(minLat, value[1]);
      maxLng = Math.max(maxLng, value[0]);
      maxLat = Math.max(maxLat, value[1]);
      return;
    }
    for (const item of value) includeCoordinates(item);
  };

  const visit = (value: unknown): void => {
    if (!value || typeof value !== "object" || Array.isArray(value)) return;
    const item = value as Record<string, unknown>;
    if (item.type === "Feature") {
      visit(item.geometry);
      return;
    }
    if (item.type === "FeatureCollection") {
      if (Array.isArray(item.features)) item.features.forEach(visit);
      return;
    }
    if (item.type === "GeometryCollection") {
      if (Array.isArray(item.geometries)) item.geometries.forEach(visit);
      return;
    }
    includeCoordinates(item.coordinates);
  };

  visit(geojson);
  return Number.isFinite(minLng)
    ? [
        [minLng, minLat],
        [maxLng, maxLat],
      ]
    : null;
}

export type GeojsonLayerConfig = {
  sourceId: string;
  fillLayerId: string;
  lineLayerId: string;
  geojson: Record<string, unknown> | null;
  fillColor?: string | maplibregl.ExpressionSpecification;
  fillOpacity?: number;
  lineColor: string;
  lineWidth: number;
  lineDasharray?: [number, number];
  circleLayerId?: string;
  circleColor?: string;
  circleRadius?: number;
  /** Etykiety cech (warstwa `symbol`): tekst z właściwości `labelField`, np. nazwa formy ochrony i odległość. */
  labelLayerId?: string;
  labelField?: string;
  labelFont?: string;
  labelColor?: string;
  labelHaloColor?: string;
};

export function addOrUpdateGeojsonLayer(map: maplibregl.Map, config: GeojsonLayerConfig): void {
  const { sourceId, fillLayerId, lineLayerId, circleLayerId, labelLayerId, geojson } = config;

  if (!geojson) {
    removeGeojsonLayer(map, { sourceId, fillLayerId, lineLayerId, circleLayerId, labelLayerId });
    return;
  }

  const existingSource = map.getSource(sourceId) as
    | { setData: (data: unknown) => void }
    | undefined;

  if (existingSource) {
    existingSource.setData(geojson);
    return;
  }

  map.addSource(sourceId, {
    type: "geojson",
    data: geojson as unknown as GeoJSON.GeoJSON,
  });

  if (config.fillColor !== undefined) {
    map.addLayer({
      id: fillLayerId,
      type: "fill",
      source: sourceId,
      paint: {
        "fill-color": config.fillColor,
        "fill-opacity": config.fillOpacity ?? 0.15,
      },
    });
  }

  map.addLayer({
    id: lineLayerId,
    type: "line",
    source: sourceId,
    paint: {
      "line-color": config.lineColor,
      "line-width": config.lineWidth,
      ...(config.lineDasharray ? { "line-dasharray": config.lineDasharray } : {}),
    },
  });

  if (circleLayerId) {
    map.addLayer({
      id: circleLayerId,
      type: "circle",
      source: sourceId,
      paint: {
        "circle-color": config.circleColor ?? config.lineColor,
        "circle-radius": config.circleRadius ?? 5,
        "circle-stroke-color": config.lineColor,
        "circle-stroke-width": 1.5,
      },
    });
  }

  if (labelLayerId && config.labelField) {
    map.addLayer({
      id: labelLayerId,
      type: "symbol",
      source: sourceId,
      layout: {
        "text-field": ["get", config.labelField],
        "text-font": [config.labelFont ?? "Open Sans Semibold"],
        "text-size": 12,
        "text-max-width": 10,
        "text-anchor": "center",
        "text-allow-overlap": false,
      },
      paint: {
        "text-color": config.labelColor ?? "#1b1b1b",
        "text-halo-color": config.labelHaloColor ?? "#ffffff",
        "text-halo-width": 1.6,
      },
    });
  }
}

export function removeGeojsonLayer(
  map: maplibregl.Map,
  config: {
    sourceId: string;
    fillLayerId: string;
    lineLayerId: string;
    circleLayerId?: string;
    labelLayerId?: string;
  },
): void {
  if (config.labelLayerId && map.getLayer(config.labelLayerId)) {
    map.removeLayer(config.labelLayerId);
  }
  if (config.circleLayerId && map.getLayer(config.circleLayerId)) {
    map.removeLayer(config.circleLayerId);
  }
  if (map.getLayer(config.lineLayerId)) map.removeLayer(config.lineLayerId);
  if (map.getLayer(config.fillLayerId)) map.removeLayer(config.fillLayerId);
  if (map.getSource(config.sourceId)) map.removeSource(config.sourceId);
}

export function setLayerVisibility(
  map: maplibregl.Map,
  layerIds: string[],
  visible: boolean,
): void {
  for (const layerId of layerIds) {
    if (map.getLayer(layerId)) {
      map.setLayoutProperty(layerId, "visibility", visible ? "visible" : "none");
    }
  }
}
