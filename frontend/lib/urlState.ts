/**
 * Stan widoku w adresie URL (#332): `/?parcel=…&layer=…&theme=…&view=lon,lat,z`.
 *
 * - `parcel` — identyfikator działki wyniku (tylko analiza pojedynczej działki; teren złożony i wielokąt nie mają
 *   identyfikatora, który odtworzy wynik, więc ich udostępnia się linkiem do zapisanej analizy `/a/{id}`);
 * - `layer` — podkład mapy (`osm` | `orto`); wartość domyślna nie trafia do adresu;
 * - `theme` — tryb tematyczny mapy POG; wartość domyślna nie trafia do adresu;
 * - `view` — środek i zoom mapy.
 *
 * Funkcje są czyste. Obce parametry (np. token `t` linku do zapisanej analizy) są zachowywane bez zmian.
 */
import { DEFAULT_BASEMAP, parseBasemap, type BasemapId } from "@/lib/basemap";
import { DEFAULT_POG_THEME, isPogThemeId, type PogThemeId } from "@/lib/pogThemes";

export type MapView = { lon: number; lat: number; zoom: number };

export type UrlState = {
  parcel: string | null;
  layer: BasemapId | null;
  theme: PogThemeId | null;
  view: MapView | null;
};

export const EMPTY_URL_STATE: UrlState = { parcel: null, layer: null, theme: null, view: null };

const MAX_PARCEL_LENGTH = 80;
const PARCEL_PATTERN = /^[A-Za-z0-9._/-]+$/;

export function parseView(value: string | null): MapView | null {
  if (!value) return null;
  const parts = value.split(",");
  if (parts.length !== 3) return null;
  const [lon, lat, zoom] = parts.map((part) => (part.trim() === "" ? NaN : Number(part)));
  if (![lon, lat, zoom].every(Number.isFinite)) return null;
  if (lon < -180 || lon > 180 || lat < -90 || lat > 90 || zoom < 0 || zoom > 24) return null;
  return { lon, lat, zoom };
}

export function formatView(view: MapView): string {
  return `${view.lon.toFixed(5)},${view.lat.toFixed(5)},${view.zoom.toFixed(2)}`;
}

/** Odczytuje stan z query-stringu; każda nieprawidłowa wartość jest ignorowana (nigdy wyjątek). */
export function parseUrlState(search: string): UrlState {
  const params = new URLSearchParams(search);
  const parcel = params.get("parcel")?.trim() ?? "";
  const theme = params.get("theme");
  return {
    parcel: parcel && parcel.length <= MAX_PARCEL_LENGTH && PARCEL_PATTERN.test(parcel) ? parcel : null,
    layer: parseBasemap(params.get("layer")),
    theme: isPogThemeId(theme) ? theme : null,
    view: parseView(params.get("view")),
  };
}

/**
 * Nowy query-string: nadpisuje wyłącznie klucze zarządzane (`parcel`, `layer`, `theme`, `view`); wartości domyślne
 * i `null` usuwa. Zwraca string z wiodącym `?` albo pusty.
 */
export function applyUrlState(search: string, state: UrlState): string {
  const params = new URLSearchParams(search);
  const set = (key: string, value: string | null) => {
    if (value === null) params.delete(key);
    else params.set(key, value);
  };
  set("parcel", state.parcel);
  set("layer", state.layer && state.layer !== DEFAULT_BASEMAP ? state.layer : null);
  set("theme", state.theme && state.theme !== DEFAULT_POG_THEME ? state.theme : null);
  set("view", state.view ? formatView(state.view) : null);
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** Czy dwa stany nawigacyjne (bez widoku mapy) są takie same — sam ruch mapy nie tworzy wpisów w historii. */
export function sameNavigation(a: UrlState, b: UrlState): boolean {
  return (
    a.parcel === b.parcel &&
    (a.layer ?? DEFAULT_BASEMAP) === (b.layer ?? DEFAULT_BASEMAP) &&
    (a.theme ?? DEFAULT_POG_THEME) === (b.theme ?? DEFAULT_POG_THEME)
  );
}
