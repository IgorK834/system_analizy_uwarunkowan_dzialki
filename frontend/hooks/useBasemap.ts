"use client";

import { useCallback, useSyncExternalStore } from "react";

import {
  type BasemapId,
  DEFAULT_BASEMAP,
  getEffectiveBasemap,
  isOrtoUnavailable,
  setBasemap,
  subscribeBasemap,
} from "@/lib/basemap";

/**
 * Pokazywany podkład mapy i setter wyboru użytkownika. Na serwerze (i podczas hydracji) zwraca OSM, po hydracji —
 * zapamiętany wybór (albo OSM, gdy kafle ortofotomapy zawiodły), więc HTML z serwera zgadza się z pierwszym renderem.
 */
export function useBasemap(): readonly [BasemapId, (next: BasemapId) => void] {
  const basemap = useSyncExternalStore(subscribeBasemap, getEffectiveBasemap, () => DEFAULT_BASEMAP);
  const select = useCallback((next: BasemapId) => setBasemap(next), []);
  return [basemap, select] as const;
}

/** Czy ortofotomapa jest niedostępna (awaria kafli) — powód komunikatu przy przełączniku. */
export function useOrtoUnavailable(): boolean {
  return useSyncExternalStore(subscribeBasemap, isOrtoUnavailable, () => false);
}
