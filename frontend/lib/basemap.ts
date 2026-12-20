/**
 * Podkład mapy: OpenStreetMap albo ortofotomapa Geoportalu (AU-305).
 *
 * Oba podkłady są rastrowymi warstwami początkowego stylu mapy (`lib/mapStyle.ts`); przełączenie zmienia wyłącznie
 * `layout.visibility` dwóch warstw. Dzięki temu nie ma `setStyle` (który gubi warstwy dodane z kodu: nakładki WMS, POG,
 * obrys działki), nie ma przeładowania strony, a MapLibre nie pobiera kafli ukrytego podkładu.
 *
 * Wybór jest pamiętany w `localStorage` (domyślnie OSM). Magazyn bywa niedostępny (tryb prywatny, polityka przeglądarki)
 * albo zawiera śmieci — wtedy obowiązuje OSM, a zapis jest po cichu pomijany; podkład działa dalej w pamięci strony.
 */
import type * as maplibregl from "maplibre-gl";

import { getApiResourceUrl } from "@/lib/config";

export type BasemapId = "osm" | "orto";

export const BASEMAP_IDS: readonly BasemapId[] = ["osm", "orto"];
export const DEFAULT_BASEMAP: BasemapId = "osm";
export const BASEMAP_STORAGE_KEY = "dzialki:basemap:v1";

/** Identyfikatory źródła i warstwy rastrowej podkładu na mapie (warstwa `osm` istniała przed AU-305). */
export const BASEMAP_SOURCE_IDS: Record<BasemapId, string> = { osm: "osm", orto: "orto" };
export const BASEMAP_LAYER_IDS: Record<BasemapId, string> = { osm: "osm", orto: "orto" };

export const BASEMAP_OPTIONS: ReadonlyArray<{ id: BasemapId; label: string; description: string }> = [
  { id: "osm", label: "Mapa", description: "Mapa OpenStreetMap" },
  { id: "orto", label: "Ortofoto", description: "Ortofotomapa Geoportalu (GUGiK)" },
];

export const BASEMAP_LEGEND = "Podkład mapy";
export const ORTO_UNAVAILABLE_MESSAGE = "Ortofotomapa niedostępna";
export const ORTO_FALLBACK_INFO =
  "Wyświetlana jest mapa OpenStreetMap. Zapamiętany wybór ortofotomapy nie został zmieniony.";
export const ORTO_RETRY_LABEL = "Spróbuj ponownie";

/** Adres kafli OSM używany wyłącznie w trybie deweloperskim (`direct`); polityka OSM zabrania takiego użycia produkcyjnie. */
export const OSM_DIRECT_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
export const OSM_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

/** Ścieżka kafli podkładu „Mapa” z proxy backendu z cache (#343, ADR-047); upstream konfiguruje backend (`BASEMAP_*`). */
export const OSM_PROXY_TILE_PATH = "/api/v1/map/tiles/osm/{z}/{x}/{y}.png";
export const OSM_MAX_ZOOM = 19;

/**
 * `proxy` — kafle z własnego backendu (profil produkcyjny: przeglądarka nigdy nie łączy się z dostawcą kafli);
 * `direct` — bezpośrednio z OSM (dev i E2E, z widoczną notatką).
 */
export type BasemapMode = "direct" | "proxy";

export type BasemapConfig = {
  mode: BasemapMode;
  tilesUrl: string;
  attribution: string;
  /** Pokaż notatkę, że kafle idą bezpośrednio z OSM (tylko tryb `direct`). */
  showDevNote: boolean;
};

export type BasemapEnv = {
  mode?: string | undefined;
  attribution?: string | undefined;
  devNote?: string | undefined;
};

export const OSM_DEV_NOTE =
  "Tryb deweloperski: kafle bezpośrednio z OpenStreetMap. Produkcja używa proxy z cache (NEXT_PUBLIC_BASEMAP_MODE=proxy).";

/**
 * Konfiguracja podkładu z zmiennych `NEXT_PUBLIC_BASEMAP_*` (wartości wbudowywane w czasie budowy obrazu). Tryb `proxy`
 * bez adresu API wraca do `direct` (inaczej mapa nie miałaby podkładu). Atrybucja jest zawsze niepusta: własny tekst
 * (np. dostawcy komercyjnego) zastępuje domyślny, a pusta wartość nie wyłącza atrybucji OSM.
 */
export function resolveBasemapConfig(env: BasemapEnv): BasemapConfig {
  const attribution = env.attribution?.trim() || OSM_ATTRIBUTION;
  if (env.mode?.trim() === "proxy") {
    try {
      return {
        mode: "proxy",
        tilesUrl: getApiResourceUrl(OSM_PROXY_TILE_PATH),
        attribution,
        showDevNote: false,
      };
    } catch {
      // Brak adresu API: poniżej tryb deweloperski.
    }
  }
  return {
    mode: "direct",
    tilesUrl: OSM_DIRECT_TILES,
    attribution,
    showDevNote: env.devNote?.trim() !== "false",
  };
}

export const BASEMAP_CONFIG: BasemapConfig = resolveBasemapConfig({
  mode: process.env.NEXT_PUBLIC_BASEMAP_MODE,
  attribution: process.env.NEXT_PUBLIC_BASEMAP_ATTRIBUTION,
  devNote: process.env.NEXT_PUBLIC_BASEMAP_DEV_NOTE,
});

export const OSM_TILES = BASEMAP_CONFIG.tilesUrl;

/**
 * Ortofotomapa: kafle wyłącznie z proxy backendu (`/api/v1/map/tiles/orto/…`) — przeglądarka nigdy nie łączy się z
 * Geoportalem. Zakres zoomu i atrybucja odpowiadają rejestrowi `backend/app/core/wms_preview_sources.json`
 * (usługa WMTS ma zoom 0–19; powyżej mapa powiększa kafle z19 po stronie klienta).
 */
export const ORTO_TILE_PATH = "/api/v1/map/tiles/orto/{z}/{x}/{y}.jpg";
export const ORTO_MIN_ZOOM = 0;
export const ORTO_MAX_ZOOM = 19;
export const ORTO_ATTRIBUTION =
  'Ortofotomapa: <a href="https://www.geoportal.gov.pl/">GUGiK, Geoportal.gov.pl</a>';

/** Adres kafli ortofotomapy; `null`, gdy brakuje konfiguracji adresu API (wtedy podkład ORTO jest niedostępny). */
export function ortoTilesUrl(): string | null {
  try {
    return getApiResourceUrl(ORTO_TILE_PATH);
  } catch {
    return null;
  }
}

export function parseBasemap(value: unknown): BasemapId | null {
  return typeof value === "string" && (BASEMAP_IDS as readonly string[]).includes(value)
    ? (value as BasemapId)
    : null;
}

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/** Zapamiętany podkład; brak magazynu, błąd odczytu i nieznana wartość dają OSM. */
export function readStoredBasemap(): BasemapId {
  try {
    return parseBasemap(storage()?.getItem(BASEMAP_STORAGE_KEY)) ?? DEFAULT_BASEMAP;
  } catch {
    return DEFAULT_BASEMAP;
  }
}

function writeStoredBasemap(id: BasemapId): void {
  try {
    storage()?.setItem(BASEMAP_STORAGE_KEY, id);
  } catch {
    // Magazyn pełny albo zablokowany: wybór działa do końca sesji strony.
  }
}

// --- magazyn stanu współdzielony przez przełącznik i mapę -------------------------------------------------------------

let current: BasemapId | null = null;
/** Awaria kafli ortofotomapy (D-06): stan tylko w pamięci strony — nigdy nie trafia do `localStorage`. */
let ortoFailed = false;
const listeners = new Set<() => void>();
let storageListening = false;

function notify(): void {
  listeners.forEach((listener) => listener());
}

function handleStorageEvent(event: StorageEvent): void {
  // `key === null` — wyczyszczenie całego magazynu w innej karcie.
  if (event.key !== null && event.key !== BASEMAP_STORAGE_KEY) return;
  const next = readStoredBasemap();
  if (next === current) return;
  current = next;
  notify();
}

/** Bieżący podkład (przy pierwszym odczycie wczytuje zapamiętany wybór). */
export function getBasemap(): BasemapId {
  if (current === null) current = readStoredBasemap();
  return current;
}

/**
 * Podkład faktycznie pokazywany na mapie: wybór użytkownika, a przy awarii kafli ortofotomapy — OSM. Zapamiętany wybór
 * (`getBasemap`) pozostaje bez zmian.
 */
export function getEffectiveBasemap(): BasemapId {
  return getBasemap() === "orto" && ortoFailed ? DEFAULT_BASEMAP : getBasemap();
}

/** Czy kafle ortofotomapy uznano za niedostępne (seria błędów); wtedy mapa pokazuje OSM. */
export function isOrtoUnavailable(): boolean {
  return ortoFailed;
}

/** Zgłasza awarię ortofotomapy: przełącza widok na OSM bez zapisu w `localStorage`. */
export function markOrtoUnavailable(): void {
  if (ortoFailed) return;
  ortoFailed = true;
  notify();
}

/** Ustawia podkład i zapisuje wybór; nieznana wartość jest ignorowana. Jawny wybór użytkownika zdejmuje stan awarii. */
export function setBasemap(next: BasemapId): void {
  const id = parseBasemap(next);
  if (id === null) return;
  const previous = getBasemap();
  const wasFailed = ortoFailed;
  ortoFailed = false;
  writeStoredBasemap(id);
  if (id === previous && !wasFailed) return;
  current = id;
  notify();
}

export function subscribeBasemap(listener: () => void): () => void {
  listeners.add(listener);
  if (!storageListening && typeof window !== "undefined") {
    window.addEventListener("storage", handleStorageEvent);
    storageListening = true;
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0 && storageListening && typeof window !== "undefined") {
      window.removeEventListener("storage", handleStorageEvent);
      storageListening = false;
    }
  };
}

/** Tylko testy: powrót do stanu sprzed pierwszego odczytu magazynu. */
export function resetBasemapStore(): void {
  current = null;
  ortoFailed = false;
  listeners.clear();
  if (storageListening && typeof window !== "undefined") {
    window.removeEventListener("storage", handleStorageEvent);
  }
  storageListening = false;
}

// --- mapa -------------------------------------------------------------------------------------------------------------

/**
 * Pokazuje wybrany podkład i ukrywa drugi. Brakująca warstwa (np. ORTO bez adresu API) jest pomijana, a przy braku
 * warstwy wybranego podkładu zostaje widoczny OSM — mapa nigdy nie zostaje bez tła.
 */
export function applyBasemap(map: maplibregl.Map, basemap: BasemapId): void {
  const active = map.getLayer(BASEMAP_LAYER_IDS[basemap]) ? basemap : DEFAULT_BASEMAP;
  for (const id of BASEMAP_IDS) {
    const layerId = BASEMAP_LAYER_IDS[id];
    if (map.getLayer(layerId)) {
      map.setLayoutProperty(layerId, "visibility", id === active ? "visible" : "none");
    }
  }
}
