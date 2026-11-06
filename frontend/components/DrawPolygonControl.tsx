"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type * as maplibregl from "maplibre-gl";

import { AREA_LIMITS, approximateAreaHa, polygonFromPoints, validateDraft, type LonLat } from "@/lib/area";
import type { AnalyzeRequest } from "@/lib/types";

export const DRAFT_SOURCE_ID = "draw-polygon-source";
export const DRAFT_FILL_LAYER_ID = "draw-polygon-fill";
export const DRAFT_LINE_LAYER_ID = "draw-polygon-line";
export const DRAFT_POINT_LAYER_ID = "draw-polygon-points";

type DrawPolygonControlProps = {
  map: maplibregl.Map | null;
  loading: boolean;
  onAnalyze: (payload: AnalyzeRequest) => void | Promise<void>;
  /** Informuje rodzica, że trwa rysowanie (kliknięcia mapy nie mogą wtedy otwierać inspektora POG). */
  onActiveChange?: (active: boolean) => void;
};

function draftGeojson(points: readonly LonLat[]): GeoJSON.FeatureCollection {
  const features: GeoJSON.Feature[] = points.map((coordinates) => ({
    type: "Feature",
    properties: {},
    geometry: { type: "Point", coordinates },
  }));
  if (points.length >= 3) {
    features.push({ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[...points, points[0]]] } });
  } else if (points.length === 2) {
    features.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: [...points] } });
  }
  return { type: "FeatureCollection", features };
}

/**
 * Rysowanie wielokąta na mapie (AU-211): kliknięcia dodają wierzchołki, „Cofnij punkt” usuwa ostatni, Esc anuluje.
 * Obrys jest sprawdzany lokalnie (liczba wierzchołków, samoprzecięcia, przybliżone pole), ale rozstrzyga backend
 * w EPSG:2180 — nieprawidłowy wielokąt kończy się komunikatem 422, nigdy cichą naprawą.
 */
export function DrawPolygonControl({ map, loading, onAnalyze, onActiveChange }: DrawPolygonControlProps) {
  const [drawing, setDrawing] = useState(false);
  const [points, setPoints] = useState<LonLat[]>([]);
  const [label, setLabel] = useState("");
  const onActiveChangeRef = useRef(onActiveChange);

  useEffect(() => {
    onActiveChangeRef.current = onActiveChange;
  }, [onActiveChange]);

  // Zmiana flagi idzie do rodzica synchronicznie z kliknięciem (patrz ``setDrawingActive``), żeby inspektor POG nie
  // zdążył zareagować na pierwszy klik w mapę; ten efekt sprząta tylko przy odmontowaniu.
  useEffect(() => () => onActiveChangeRef.current?.(false), []);

  const setDrawingActive = useCallback((active: boolean) => {
    setDrawing(active);
    onActiveChangeRef.current?.(active);
  }, []);

  // Klik w mapę dodaje wierzchołek tylko w trybie rysowania; kursor i podwójne kliknięcie są przywracane przy wyjściu.
  useEffect(() => {
    if (!map || !drawing) return;
    const handleClick = (event: maplibregl.MapMouseEvent) => {
      setPoints((current) =>
        current.length >= AREA_LIMITS.maxVertices ? current : [...current, [event.lngLat.lng, event.lngLat.lat]],
      );
    };
    const canvas = map.getCanvas?.();
    if (canvas) canvas.style.cursor = "crosshair";
    map.doubleClickZoom?.disable();
    map.on("click", handleClick);
    return () => {
      map.off("click", handleClick);
      if (canvas) canvas.style.cursor = "";
      map.doubleClickZoom?.enable();
    };
  }, [map, drawing]);

  // Szkic obrysu na mapie (źródło GeoJSON z warstwami wypełnienia, krawędzi i wierzchołków).
  useEffect(() => {
    if (!map || !drawing) return;
    const data = draftGeojson(points);
    const source = map.getSource(DRAFT_SOURCE_ID) as { setData: (value: unknown) => void } | undefined;
    if (source) {
      source.setData(data);
      return;
    }
    map.addSource(DRAFT_SOURCE_ID, { type: "geojson", data });
    map.addLayer({
      id: DRAFT_FILL_LAYER_ID,
      type: "fill",
      source: DRAFT_SOURCE_ID,
      filter: ["==", "$type", "Polygon"],
      paint: { "fill-color": "#7c3aed", "fill-opacity": 0.18 },
    });
    map.addLayer({
      id: DRAFT_LINE_LAYER_ID,
      type: "line",
      source: DRAFT_SOURCE_ID,
      filter: ["!=", "$type", "Point"],
      paint: { "line-color": "#6d28d9", "line-width": 2, "line-dasharray": [2, 1] },
    });
    map.addLayer({
      id: DRAFT_POINT_LAYER_ID,
      type: "circle",
      source: DRAFT_SOURCE_ID,
      filter: ["==", "$type", "Point"],
      paint: { "circle-color": "#ffffff", "circle-radius": 4, "circle-stroke-color": "#6d28d9", "circle-stroke-width": 2 },
    });
  }, [map, drawing, points]);

  // Szkic znika przy wyjściu z trybu rysowania i przy odmontowaniu.
  useEffect(() => {
    if (!map || drawing) return;
    removeDraft(map);
  }, [map, drawing]);
  useEffect(() => () => {
    if (map) removeDraft(map);
  }, [map]);

  const cancel = useCallback(() => {
    setDrawingActive(false);
    setPoints([]);
  }, [setDrawingActive]);

  useEffect(() => {
    if (!drawing) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") cancel();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [drawing, cancel]);

  // Kontrola obrysu jest O(n²) (samoprzecięcia), więc liczona tylko przy zmianie punktów, nie przy każdym renderze.
  const problem = useMemo(() => (points.length > 0 ? validateDraft(points) : null), [points]);
  const area = useMemo(() => approximateAreaHa(points), [points]);
  const canSubmit = drawing && points.length >= 3 && problem === null && !loading;

  function submit() {
    if (!canSubmit) return;
    void onAnalyze({ method: "polygon", geometry: polygonFromPoints(points), label: label.trim() || null });
    setDrawingActive(false);
    setPoints([]);
  }

  return (
    <div id="search-polygon" className="panel-content" data-testid="draw-polygon">
      {!drawing ? (
        <>
          <p className="instruction">
            Narysuj na mapie obszar do analizy (do {AREA_LIMITS.maxVertices} wierzchołków i {AREA_LIMITS.maxAreaHa} ha).
            Obszar nie jest działką ewidencyjną — jego granice nie są urzędowe.
          </p>
          <button
            type="button"
            className="primary-button"
            disabled={!map || loading}
            onClick={() => setDrawingActive(true)}
          >
            Rysuj wielokąt
          </button>
          {!map && <p className="inline-status">Mapa nie jest jeszcze gotowa.</p>}
        </>
      ) : (
        <>
          <p className="instruction" role="status">
            Klikaj na mapie, aby dodać wierzchołki ({points.length}/{AREA_LIMITS.maxVertices}
            {points.length >= 3 ? `, około ${area.toLocaleString("pl-PL", { maximumFractionDigits: 2 })} ha` : ""}).
            Esc anuluje rysowanie.
          </p>
          <label htmlFor="draw-label">Nazwa obszaru (opcjonalnie)</label>
          <input
            id="draw-label"
            value={label}
            maxLength={120}
            placeholder="Np. Teren pod inwestycję"
            onChange={(event) => setLabel(event.target.value)}
          />
          {problem && (
            <p className="field-error" role="alert">
              {problem}
            </p>
          )}
          <div className="export-buttons">
            <button type="button" className="secondary-button" disabled={points.length === 0} onClick={() => setPoints((p) => p.slice(0, -1))}>
              Cofnij punkt
            </button>
            <button type="button" className="secondary-button" disabled={points.length === 0} onClick={() => setPoints([])}>
              Wyczyść
            </button>
            <button type="button" className="secondary-button" onClick={cancel}>
              Anuluj
            </button>
          </div>
          <button type="button" className="primary-button" disabled={!canSubmit} onClick={submit}>
            {loading ? "Analizuję…" : "Zakończ i analizuj obszar"}
          </button>
        </>
      )}
    </div>
  );
}

function removeDraft(map: maplibregl.Map): void {
  for (const id of [DRAFT_POINT_LAYER_ID, DRAFT_LINE_LAYER_ID, DRAFT_FILL_LAYER_ID]) {
    if (map.getLayer?.(id)) map.removeLayer(id);
  }
  if (map.getSource?.(DRAFT_SOURCE_ID)) map.removeSource(DRAFT_SOURCE_ID);
}
