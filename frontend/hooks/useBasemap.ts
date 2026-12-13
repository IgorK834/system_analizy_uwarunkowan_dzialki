"use client";

import { useCallback, useSyncExternalStore } from "react";

import {
  type BasemapId,
  DEFAULT_BASEMAP,
  getBasemap,
  setBasemap,
  subscribeBasemap,
} from "@/lib/basemap";

/**
 * Aktywny podkład mapy i jego setter. Na serwerze (i podczas hydracji) zwraca OSM, po hydracji — zapamiętany wybór,
 * więc HTML z serwera zgadza się z pierwszym renderem klienta.
 */
export function useBasemap(): readonly [BasemapId, (next: BasemapId) => void] {
  const basemap = useSyncExternalStore(subscribeBasemap, getBasemap, () => DEFAULT_BASEMAP);
  const select = useCallback((next: BasemapId) => setBasemap(next), []);
  return [basemap, select] as const;
}
