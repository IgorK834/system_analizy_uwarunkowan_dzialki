/**
 * Widok 3D (BK-801): ekstruzja stref POG wg `max_building_height_m` nad terenem NMT (raster-dem, kodowanie Terrarium).
 *
 * Rozróżnienie wysokości (kontrakt BK-801, ADR-032):
 * - **wysokość terenu** — z kafli NMT (m n.p.m. wg usługi); skala pionowa „przewyższenie” mnoży wyłącznie ją;
 * - **wysokość względna ekstruzji** — `max_building_height_m` strefy, odkładana od powierzchni terenu w skali 1:1.
 * Brak `max_building_height_m` w planie nie jest wysokością 0 m — strefa nie jest wyciągana i ma przerywany obrys.
 *
 * Widok 3D nie jest bryłą inwestycji ani wysokością dopuszczalną na działce; etykieta to stale pokazuje.
 */
import type * as maplibregl from "maplibre-gl";

import { getApiResourceUrl } from "@/lib/config";
import {
  type PogStatusFilter,
  addPogExtrusionLayers,
  removePogExtrusionLayers,
} from "@/lib/pogLayers";
import type { PogThemeId } from "@/lib/pogThemes";
import type { PogTileState } from "@/lib/types";

export const TERRAIN_SOURCE_ID = "terrain-dem-source";
export const TERRAIN_METADATA_PATH = "/api/v1/map/terrain/metadata";
export const PITCH_MIN = 0;
export const PITCH_DEFAULT = 60;
export const PITCH_MAX = 75;
export const EXAGGERATION_MIN = 1;
export const EXAGGERATION_DEFAULT = 1;
export const EXAGGERATION_MAX = 3;

export type Terrain3dMode = "2d" | "3d";

/**
 * - `off` — widok 2D;
 * - `loading` — pobieranie metadanych NMT;
 * - `ready` — teren i ekstruzja włączone;
 * - `dem_unavailable` — ekstruzja działa, ale kafle NMT nie wczytały się (teren płaski, wysokości względne bez zmian);
 * - `unavailable` — 3D niedostępne (brak WebGL, obszar poza korpusem, błąd metadanych) i widok pozostaje 2D.
 */
export type Terrain3dStatus = "off" | "loading" | "ready" | "dem_unavailable" | "unavailable";

export type Terrain3dUnavailableReason =
  | "no_webgl"
  | "outside_demo_region"
  | "metadata_failed"
  | "disabled"
  | "render_failed";

export type TerrainDemoCommune = {
  teryt: string;
  name: string;
  bbox_wgs84: [number, number, number, number];
};

export type TerrainSourceInfo = {
  source_id: string;
  name: string;
  data_provider: string;
  license: string;
  attribution: string;
  access: string;
  release: string;
  sampling: string;
};

/** Odpowiedź `GET /api/v1/map/terrain/metadata` — jedyne źródło kontraktu kafli i opisów wysokości. */
export type Terrain3dMetadata = {
  schema_version: string;
  enabled: boolean;
  encoding: "terrarium";
  tile_url_template: string;
  tile_size: number;
  min_zoom: number;
  max_zoom: number;
  vertical_unit: "m";
  vertical_datum: string | null;
  sample_grid_side: number;
  exaggeration_default: number;
  exaggeration_min: number;
  exaggeration_max: number;
  pitch_default: number;
  pitch_max: number;
  label: string;
  heights: { terrain: string; extrusion: string; null_policy: string };
  source: TerrainSourceInfo;
  demo_communes: TerrainDemoCommune[];
  demo_region_note: string;
};

export const UNAVAILABLE_MESSAGES: Record<Terrain3dUnavailableReason, string> = {
  no_webgl: "Ta przeglądarka nie obsługuje WebGL — widok 3D jest niedostępny, mapa pozostaje w 2D.",
  outside_demo_region:
    "Widok 3D jest ograniczony do gmin korpusu referencyjnego. Poza nimi mapa pozostaje w 2D (to nie znaczy, że plan nie ma wysokości).",
  metadata_failed: "Nie udało się pobrać opisu danych NMT — mapa pozostaje w 2D. Spróbuj ponownie później.",
  disabled: "Kafle wysokościowe są wyłączone na tym serwerze — mapa pozostaje w 2D.",
  render_failed: "Nie udało się włączyć widoku 3D — przywrócono 2D. Wybrana działka, edycja i tryb mapy nie zostały zmienione.",
};

export function clamp(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, value));
}

/** Wykrywa WebGL bez tworzenia mapy; wyjątek lub brak kontekstu to „brak WebGL”. */
export function canUseWebGl(doc: Pick<Document, "createElement"> | undefined = globalThis.document): boolean {
  if (!doc) return false;
  try {
    const canvas = doc.createElement("canvas");
    return Boolean(canvas.getContext("webgl2") ?? canvas.getContext("webgl"));
  } catch {
    return false;
  }
}

/** Czy punkt (długość, szerokość) leży w obwiedni którejś gminy obszaru demonstracyjnego. */
export function insideDemoRegion(
  lon: number,
  lat: number,
  communes: ReadonlyArray<Pick<TerrainDemoCommune, "bbox_wgs84">>,
): boolean {
  return communes.some(({ bbox_wgs84: [west, south, east, north] }) => lon >= west && lon <= east && lat >= south && lat <= north);
}

export function demoRegionNames(communes: ReadonlyArray<Pick<TerrainDemoCommune, "name">>): string {
  return communes.map((item) => item.name).join(", ");
}

/** Podpis skali pionowej: przewyższenie dotyczy terenu, ekstruzja strefy pozostaje w skali 1:1. */
export function verticalScaleLabel(exaggeration: number): string {
  const factor = Number.isInteger(exaggeration) ? String(exaggeration) : exaggeration.toFixed(1).replace(".", ",");
  return `Skala pionowa terenu: ×${factor}. Wysokość względna ekstruzji stref: 1:1 (metry od powierzchni terenu).`;
}

export function isTerrain3dMetadata(value: unknown): value is Terrain3dMetadata {
  if (!value || typeof value !== "object") return false;
  const item = value as Partial<Terrain3dMetadata>;
  return (
    item.encoding === "terrarium" &&
    typeof item.tile_url_template === "string" &&
    item.tile_url_template.startsWith("/") &&
    typeof item.min_zoom === "number" &&
    typeof item.max_zoom === "number" &&
    typeof item.label === "string" &&
    Array.isArray(item.demo_communes) &&
    typeof item.source === "object" &&
    item.source !== null &&
    typeof item.heights === "object" &&
    item.heights !== null
  );
}

/** Pobiera i waliduje metadane kafli; brak/zła odpowiedź to wyjątek (UI zostaje w 2D, nie zgaduje parametrów). */
export async function fetchTerrain3dMetadata(
  options: { signal?: AbortSignal; fetchImpl?: typeof fetch } = {},
): Promise<Terrain3dMetadata> {
  const fetcher = options.fetchImpl ?? fetch;
  const response = await fetcher(getApiResourceUrl(TERRAIN_METADATA_PATH), { signal: options.signal });
  if (!response.ok) throw new Error(`Terrain metadata HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isTerrain3dMetadata(body)) throw new Error("Niepoprawny kontrakt metadanych NMT.");
  return body;
}

/** Źródło `raster-dem` z kafli NMT; adres jest bezwzględny, bo MapLibre pobiera kafle w workerze. */
export function terrainDemSource(metadata: Terrain3dMetadata): maplibregl.RasterDEMSourceSpecification {
  return {
    type: "raster-dem",
    tiles: [getApiResourceUrl(metadata.tile_url_template)],
    tileSize: metadata.tile_size,
    encoding: metadata.encoding,
    minzoom: metadata.min_zoom,
    maxzoom: metadata.max_zoom,
    attribution: metadata.source.attribution,
  };
}

export type Apply3dOptions = {
  metadata: Terrain3dMetadata;
  pogState: PogTileState | null;
  theme: PogThemeId;
  statusFilter: PogStatusFilter;
  pitch: number;
  exaggeration: number;
};

/** Włącza teren NMT i ekstruzję stref (idempotentnie); stan mapy 2D (warstwy POG, motyw, filtr) nie jest zmieniany. */
export function enable3d(map: maplibregl.Map, options: Apply3dOptions): void {
  if (!map.getSource(TERRAIN_SOURCE_ID)) map.addSource(TERRAIN_SOURCE_ID, terrainDemSource(options.metadata));
  map.setTerrain({
    source: TERRAIN_SOURCE_ID,
    exaggeration: clamp(options.exaggeration, EXAGGERATION_MIN, options.metadata.exaggeration_max),
  });
  if (options.pogState) addPogExtrusionLayers(map, options.pogState, options.theme, options.statusFilter);
  map.easeTo({ pitch: clamp(options.pitch, PITCH_MIN, options.metadata.pitch_max), duration: 400 });
}

/** Wyłącza 3D: usuwa teren, ekstruzję i źródło DEM, wraca do widoku z góry (2D). Warstwy 2D pozostają. */
export function disable3d(map: maplibregl.Map): void {
  removePogExtrusionLayers(map);
  try {
    map.setTerrain(null);
  } catch {
    // Brak terenu do zdjęcia nie jest błędem.
  }
  if (map.getSource(TERRAIN_SOURCE_ID)) map.removeSource(TERRAIN_SOURCE_ID);
  map.easeTo({ pitch: 0, bearing: 0, duration: 400 });
}

export function updateExaggeration(map: maplibregl.Map, exaggeration: number, max = EXAGGERATION_MAX): void {
  if (map.getSource(TERRAIN_SOURCE_ID)) {
    map.setTerrain({ source: TERRAIN_SOURCE_ID, exaggeration: clamp(exaggeration, EXAGGERATION_MIN, max) });
  }
}

/**
 * Pochylenie z suwaka zmienia się natychmiast (`setPitch`), bez animacji: przy szybkiej serii zmian animacje `easeTo`
 * przerywały się nawzajem, a `pitchend` przerwanej animacji cofał suwak do wartości pośredniej (zaobserwowane w przeglądarce).
 */
export function updatePitch(map: maplibregl.Map, pitch: number, max = PITCH_MAX): void {
  map.setPitch(clamp(pitch, PITCH_MIN, max));
}

/** Wartości użytkownika po „Resetuj widok”: domyślne pochylenie i przewyższenie, północ u góry. */
export function resetView(map: maplibregl.Map, metadata: Pick<Terrain3dMetadata, "pitch_default" | "exaggeration_default">): void {
  updateExaggeration(map, metadata.exaggeration_default);
  map.easeTo({ pitch: metadata.pitch_default, bearing: 0, duration: 400 });
}

/** Czy zdarzenie błędu MapLibre dotyczy kafli DEM (poza brakiem kafla 404 poza korpusem). */
export function isDemTileFailure(event: { sourceId?: string; error?: { status?: number } | null }): boolean {
  if (event.sourceId !== TERRAIN_SOURCE_ID) return false;
  const status = event.error?.status;
  return status !== 404;
}
