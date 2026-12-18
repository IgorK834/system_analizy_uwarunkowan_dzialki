"use client";

import { useSyncExternalStore } from "react";

/** Układ mobilny (AU-307): poniżej 768 px; od 768 px obowiązuje układ pulpitowy. Zgodne z `@media (max-width: 767px)` w CSS. */
export const MOBILE_QUERY = "(max-width: 767px)";

/**
 * Subskrypcja zapytania mediów. Na serwerze i w środowisku bez `matchMedia` (jsdom) zwraca `false`, czyli układ
 * pulpitowy; po hydratacji wartość wynika z okna przeglądarki i śledzi zmiany (obrót ekranu, zmiana rozmiaru).
 */
export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (onChange) => {
      if (typeof window === "undefined" || typeof window.matchMedia !== "function") return () => undefined;
      const list = window.matchMedia(query);
      list.addEventListener("change", onChange);
      return () => list.removeEventListener("change", onChange);
    },
    () =>
      typeof window !== "undefined" && typeof window.matchMedia === "function"
        ? window.matchMedia(query).matches
        : false,
    () => false,
  );
}

export function useIsMobile(): boolean {
  return useMediaQuery(MOBILE_QUERY);
}
