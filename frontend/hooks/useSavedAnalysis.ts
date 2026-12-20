"use client";

import { useEffect, useState } from "react";

import { ApiError, getSavedAnalysis } from "@/lib/api";
import type { AnalyzeResponse } from "@/lib/types";

export type SavedAnalysisState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "ready"; snapshotHash: string | null }
  | { status: "error"; message: string };

/** Nazwa parametru z tokenem w adresie `/a/{id}?t=…`. */
export const SHARE_TOKEN_PARAM = "t";

/**
 * Otwiera zapisaną analizę z linku `/a/{id}?t=…` (#332): jeden odczyt ze snapshotu (`GET /analyze/{id}`), bez
 * ponownej analizy. Token jest czytany z adresu przeglądarki dopiero po zamontowaniu (nie trafia do renderu serwera).
 * Brak tokenu, nieprawidłowy identyfikator, wygaśnięcie i błąd sieci dają komunikat — nigdy wyjątek.
 */
export function useSavedAnalysis(
  analysisId: number | null,
  onLoaded: (result: AnalyzeResponse) => void,
): SavedAnalysisState {
  const [state, setState] = useState<SavedAnalysisState>(
    analysisId === null ? { status: "idle" } : { status: "loading" },
  );

  useEffect(() => {
    if (analysisId === null) return;
    const controller = new AbortController();
    const token = new URLSearchParams(window.location.search).get(SHARE_TOKEN_PARAM);
    if (!Number.isInteger(analysisId) || analysisId <= 0 || !token) {
      setState({
        status: "error",
        message: "Ten link jest nieprawidłowy albo niepełny. Poproś autora o nowy link.",
      });
      return;
    }
    setState({ status: "loading" });
    getSavedAnalysis(analysisId, token, { signal: controller.signal })
      .then(({ result, snapshotHash }) => {
        if (controller.signal.aborted) return;
        onLoaded(result);
        setState({ status: "ready", snapshotHash });
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        setState({
          status: "error",
          message:
            caught instanceof ApiError ? caught.message : "Nie udało się otworzyć zapisanej analizy.",
        });
      });
    return () => controller.abort();
    // `onLoaded` jest stabilnym setterem wyniku; jego zmiana nie powinna ponawiać odczytu.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysisId]);

  return state;
}
