/**
 * Wykrywanie awarii kafli ortofotomapy (D-06): seria błędów źródła `orto` w krótkim oknie czasu. Pojedynczy błąd kafla
 * (np. chwilowy timeout) nie przełącza podkładu; po progu mapa wraca do OSM, a wybór użytkownika zostaje nietknięty.
 * Bez osobnego limitu zapytań — po przełączeniu MapLibre nie prosi już o kafle ukrytego źródła.
 */
import { BASEMAP_SOURCE_IDS } from "@/lib/basemap";

export const ORTO_ERROR_THRESHOLD = 4;
export const ORTO_ERROR_WINDOW_MS = 15_000;

export type ErrorTracker = {
  /** Zapisuje błąd; `true`, gdy w oknie czasu jest ich co najmniej `threshold`. */
  record: () => boolean;
  reset: () => void;
};

export function createErrorTracker(
  threshold: number = ORTO_ERROR_THRESHOLD,
  windowMs: number = ORTO_ERROR_WINDOW_MS,
  now: () => number = Date.now,
): ErrorTracker {
  let stamps: number[] = [];
  return {
    record() {
      const t = now();
      stamps = stamps.filter((stamp) => t - stamp < windowMs);
      stamps.push(t);
      return stamps.length >= threshold;
    },
    reset() {
      stamps = [];
    },
  };
}

/** Zdarzenie `error` mapy dotyczy źródła ortofotomapy (błąd kafla, nie np. warstwy POG). */
export function isOrtoSourceError(event: object): boolean {
  return (event as { sourceId?: unknown }).sourceId === BASEMAP_SOURCE_IDS.orto;
}
