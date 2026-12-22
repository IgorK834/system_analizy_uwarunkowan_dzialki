"use client";

import { useEffect, useRef, useState } from "react";

import { createWatch, findStoredWatch, INTERVAL_OPTIONS, saveStoredWatch, WATCH_PATH } from "@/lib/watch";

type WatchState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "done"; stored: boolean; token: string; intervalDays: number }
  | { status: "error"; message: string };

/**
 * „Obserwuj działkę” (#347): zakłada obserwację na podstawie zapisanej analizy. Serwer okresowo analizuje działkę ponownie
 * i zapisuje listę zmian (bez poczty). Klucz obserwacji jest zapisywany w tej przeglądarce; gdy zapis się nie uda,
 * pokazujemy go do ręcznego zachowania — serwer nie potrafi go odtworzyć.
 */
export function WatchButton({
  analysisId,
  accessToken,
  parcelIdentifier,
}: {
  analysisId: number;
  accessToken: string;
  parcelIdentifier: string | null;
}) {
  const [intervalDays, setIntervalDays] = useState(INTERVAL_OPTIONS[0].days);
  const [state, setState] = useState<WatchState>({ status: "idle" });
  const [already, setAlready] = useState(false);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setAlready(parcelIdentifier ? findStoredWatch(parcelIdentifier) !== undefined : false);
    setState({ status: "idle" });
  }, [parcelIdentifier, analysisId]);
  useEffect(() => () => controllerRef.current?.abort(), []);

  async function start() {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    setState({ status: "loading" });
    try {
      const created = await createWatch(analysisId, accessToken, { intervalDays, signal: controller.signal });
      if (controller.signal.aborted) return;
      const stored = saveStoredWatch(created);
      setAlready(true);
      setState({ status: "done", stored, token: created.watch_token, intervalDays: created.interval_days });
    } catch (error) {
      if (controller.signal.aborted) return;
      setState({ status: "error", message: error instanceof Error ? error.message : "Nie udało się założyć obserwacji." });
    }
  }

  return (
    <div className="watch-control" data-testid="watch-control">
      <label className="watch-interval">
        <span>Sprawdzaj</span>
        <select
          value={intervalDays}
          onChange={(event) => setIntervalDays(Number(event.target.value))}
          disabled={state.status === "loading"}
          aria-label="Częstość sprawdzania obserwowanej działki"
        >
          {INTERVAL_OPTIONS.map((option) => (
            <option key={option.days} value={option.days}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
      <button type="button" className="secondary-button" onClick={start} disabled={state.status === "loading"}>
        {state.status === "loading" ? "Zakładanie…" : already ? "Obserwuj ponownie" : "Obserwuj działkę"}
      </button>
      {already && state.status !== "done" && (
        <p className="share-note">
          Ta działka jest już obserwowana w tej przeglądarce. <a href={WATCH_PATH}>Zobacz obserwowane</a>
        </p>
      )}
      {state.status === "done" && (
        <p className="share-note" role="status">
          Obserwacja założona (co {state.intervalDays} dni). Zmiany zobaczysz na stronie <a href={WATCH_PATH}>Obserwowane działki</a>.{" "}
          {state.stored ? (
            "Klucz obserwacji zapisano w tej przeglądarce."
          ) : (
            <>
              Przeglądarka nie zapisała klucza — zachowaj go teraz, nie da się go odczytać ponownie:{" "}
              <code data-testid="watch-token">{state.token}</code>
            </>
          )}
        </p>
      )}
      {state.status === "error" && (
        <p className="share-error" role="alert">
          {state.message}
        </p>
      )}
    </div>
  );
}
