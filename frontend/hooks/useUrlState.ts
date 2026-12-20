"use client";

import { useEffect, useRef, useState } from "react";
import type * as maplibregl from "maplibre-gl";

import {
  applyUrlState,
  parseUrlState,
  sameNavigation,
  type MapView,
  type UrlState,
} from "@/lib/urlState";
import type { BasemapId } from "@/lib/basemap";
import type { PogThemeId } from "@/lib/pogThemes";

/** Opóźnienie zapisu widoku mapy w adresie (ruch mapy nie może zalewać historii ani adresu). */
export const VIEW_WRITE_DELAY_MS = 500;
/** Po tylu ms od pojawienia się wyniku widok z adresu jest stosowany także bez zdarzenia `moveend` (dopasowania kadru). */
export const VIEW_FALLBACK_MS = 2500;

type Options = {
  /** `false` na stronie zapisanej analizy: adres niesie tam token, więc nie jest przepisywany. */
  enabled: boolean;
  map: maplibregl.Map | null;
  /**
   * Identyfikator działki wyniku: `string`, `null` (brak wyniku z jedną działką) albo `undefined` — trwa
   * analiza lub błąd, więc parametr `parcel` w adresie zostaje bez zmian.
   */
  parcel: string | null | undefined;
  basemap: BasemapId;
  theme: PogThemeId;
  /**
   * Stosuje stan z adresu. `absentMeansDefault` = nawigacja wstecz/dalej: brak klucza oznacza wartość domyślną;
   * przy otwarciu strony brak klucza zostawia zapamiętane preferencje użytkownika.
   */
  onRestore: (state: UrlState, absentMeansDefault: boolean) => void;
};

function currentLocation(search: string): string {
  return `${window.location.pathname}${search}${window.location.hash}`;
}

/**
 * Stan widoku w URL (#332): zapis (parcela, podkład, motyw → `pushState`; widok mapy → `replaceState`) i odczyt
 * (otwarcie strony oraz zdarzenie `popstate` przy nawigacji wstecz/dalej).
 */
export function useUrlState({ enabled, map, parcel, basemap, theme, onRestore }: Options): void {
  const [ready, setReady] = useState(false);
  const restoreRef = useRef(onRestore);
  const settledRef = useRef(false);
  // Parcela z adresu czeka na wynik: pierwszy wynik zastępuje wpis historii zamiast dokładać nowy.
  const restoringParcelRef = useRef(false);
  const pendingViewRef = useRef<MapView | null>(null);
  const [navTick, setNavTick] = useState(0);

  useEffect(() => {
    restoreRef.current = onRestore;
  });

  // Otwarcie strony: odczyt adresu. Zapis zaczyna się dopiero po tym, jak preferencje (podkład, motyw) się ustalą.
  useEffect(() => {
    if (!enabled) return;
    const initial = parseUrlState(window.location.search);
    pendingViewRef.current = initial.view;
    restoringParcelRef.current = initial.parcel !== null;
    restoreRef.current(initial, false);
    const timer = window.setTimeout(() => {
      settledRef.current = true;
      setReady(true);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [enabled]);

  // Nawigacja wstecz/dalej.
  useEffect(() => {
    if (!enabled) return;
    const onPopState = () => {
      const state = parseUrlState(window.location.search);
      restoringParcelRef.current = state.parcel !== null;
      pendingViewRef.current = state.view;
      restoreRef.current(state, true);
      setNavTick((tick) => tick + 1);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [enabled]);

  // Zapis nawigacji: parcela, podkład, motyw.
  useEffect(() => {
    if (!enabled || !ready) return;
    const current = parseUrlState(window.location.search);
    const desired: UrlState = {
      parcel: parcel === undefined ? current.parcel : parcel,
      layer: basemap,
      theme,
      view: current.view,
    };
    if (sameNavigation(current, desired)) {
      if (parcel !== undefined) restoringParcelRef.current = false;
      return;
    }
    const url = currentLocation(applyUrlState(window.location.search, desired));
    if (restoringParcelRef.current && parcel !== undefined) {
      restoringParcelRef.current = false;
      window.history.replaceState(window.history.state, "", url);
    } else {
      window.history.pushState(window.history.state, "", url);
    }
  }, [enabled, ready, parcel, basemap, theme]);

  const hasParcelResult = typeof parcel === "string";

  // Widok mapy z adresu: bez parcely od razu; z parcelą po dopasowaniu kadru do wyniku (które inaczej by go nadpisało).
  useEffect(() => {
    const view = pendingViewRef.current;
    if (!enabled || !ready || !map || !view) return;
    const initialParcel = parseUrlState(window.location.search).parcel;
    let applied = false;
    const apply = () => {
      if (applied) return;
      applied = true;
      pendingViewRef.current = null;
      map.jumpTo({ center: [view.lon, view.lat], zoom: view.zoom });
    };
    if (initialParcel === null) {
      apply();
      return;
    }
    if (!hasParcelResult) return;
    map.once("moveend", apply);
    const timer = window.setTimeout(apply, VIEW_FALLBACK_MS);
    return () => {
      window.clearTimeout(timer);
      map.off("moveend", apply);
    };
  }, [enabled, ready, map, hasParcelResult, parcel, navTick]);

  // Zapis widoku mapy (`replaceState`, z opóźnieniem).
  useEffect(() => {
    if (!enabled || !ready || !map) return;
    let timer: number | undefined;
    const write = () => {
      if (pendingViewRef.current) return;
      const center = map.getCenter();
      const current = parseUrlState(window.location.search);
      const view: MapView = { lon: center.lng, lat: center.lat, zoom: map.getZoom() };
      const url = currentLocation(applyUrlState(window.location.search, { ...current, view }));
      if (url !== currentLocation(window.location.search)) {
        window.history.replaceState(window.history.state, "", url);
      }
    };
    const onMoveEnd = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(write, VIEW_WRITE_DELAY_MS);
    };
    map.on("moveend", onMoveEnd);
    return () => {
      window.clearTimeout(timer);
      map.off("moveend", onMoveEnd);
    };
  }, [enabled, ready, map]);
}
