"use client";

import { useEffect, useRef, useState } from "react";

import { ApiError, locateParcel } from "@/lib/api";
import type { AnalyzeRequest, LocateParcelResponse } from "@/lib/types";

type LocateParcelControlProps = {
  loading: boolean;
  onAnalyze: (payload: AnalyzeRequest) => void | Promise<void>;
};

const GEOLOCATION_TIMEOUT_MS = 15_000;

/** Komunikat dla błędu Geolocation API; kody 1–3 pochodzą ze specyfikacji (`GeolocationPositionError`). */
export function geolocationErrorMessage(code: number | null): string {
  if (code === 1) {
    return "Przeglądarka nie ma zgody na ustalenie położenia. Zezwól na lokalizację dla tej strony albo użyj adresu lub identyfikatora.";
  }
  if (code === 3) {
    return "Ustalenie położenia trwało zbyt długo. Spróbuj ponownie na zewnątrz albo użyj adresu lub identyfikatora.";
  }
  return "Nie udało się ustalić położenia urządzenia. Użyj adresu lub identyfikatora działki.";
}

type Phase = "idle" | "locating" | "resolving";

/**
 * „Działka w moim położeniu” (#330, AU-304). Położenie jest pobierane dopiero po kliknięciu (zgoda przeglądarki),
 * wysyłane w ciele POST do ULDK i nie jest zapamiętywane: w stanie komponentu zostaje tylko wynik (identyfikator,
 * dokładność). Analiza startuje dopiero po potwierdzeniu użytkownika — dokładność GPS bywa gorsza niż szerokość działki.
 */
export function LocateParcelControl({ loading, onAnalyze }: LocateParcelControlProps) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<LocateParcelResponse | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => () => abortRef.current?.abort(), []);

  const supported = typeof navigator !== "undefined" && "geolocation" in navigator;

  const resolve = async (latitude: number, longitude: number, accuracy: number | null) => {
    const controller = new AbortController();
    abortRef.current = controller;
    setPhase("resolving");
    try {
      const response = await locateParcel({ lat: latitude, lon: longitude, accuracyM: accuracy }, controller.signal);
      setResult(response);
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === "AbortError") return;
      setError(caught instanceof ApiError ? caught.message : "Nie udało się sprawdzić działki w tym położeniu.");
    } finally {
      if (!controller.signal.aborted) setPhase("idle");
    }
  };

  const locate = () => {
    setError(null);
    setResult(null);
    if (!supported) {
      setError("Ta przeglądarka nie udostępnia ustalania położenia. Użyj adresu lub identyfikatora działki.");
      return;
    }
    setPhase("locating");
    navigator.geolocation.getCurrentPosition(
      (position) => {
        void resolve(
          position.coords.latitude,
          position.coords.longitude,
          Number.isFinite(position.coords.accuracy) ? position.coords.accuracy : null,
        );
      },
      (failure) => {
        setPhase("idle");
        setError(geolocationErrorMessage(failure.code));
      },
      { enableHighAccuracy: true, timeout: GEOLOCATION_TIMEOUT_MS, maximumAge: 0 },
    );
  };

  const busy = loading || phase !== "idle";

  return (
    <div className="locate-parcel">
      <button type="button" className="secondary-button" disabled={busy || !supported} onClick={locate}>
        {phase === "locating"
          ? "Ustalam położenie…"
          : phase === "resolving"
            ? "Szukam działki…"
            : "Znajdź działkę w moim położeniu"}
      </button>
      {!supported && (
        <p className="field-hint">Ta przeglądarka nie udostępnia ustalania położenia.</p>
      )}
      <p className="field-hint">
        Przeglądarka zapyta o zgodę. Położenie służy tylko do wskazania działki i nie jest zapisywane.
      </p>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      {result?.status === "available" && result.parcel_identifier && (
        <div className="inline-status" role="status" data-testid="locate-result">
          <p>
            Działka w Twoim położeniu: <strong>{result.parcel_identifier}</strong>
            {result.obreb ? ` (obręb ${result.obreb.label})` : ""}
            {result.accuracy_m !== null ? `, dokładność położenia ±${Math.round(result.accuracy_m)} m` : ""}.
          </p>
          {result.low_accuracy && (
            <p className="field-error">
              Dokładność położenia jest niska — wskazana działka może być sąsiednią. Sprawdź identyfikator przed
              analizą.
            </p>
          )}
          <button
            type="button"
            className="primary-button"
            disabled={loading}
            onClick={() => void onAnalyze({ method: "parcel_id", parcel_identifier: result.parcel_identifier as string })}
          >
            Analizuj tę działkę
          </button>
        </div>
      )}
      {result?.status === "no_match" && (
        <p className="inline-status" role="status">
          ULDK nie zwrócił działki w tym położeniu (np. droga, woda albo teren bez działki ewidencyjnej). Wskaż
          działkę na mapie albo użyj adresu.
        </p>
      )}
      {result?.status === "no_coverage" && (
        <p className="inline-status" role="status">
          Ustalone położenie jest poza Polską, więc nie da się wskazać działki ewidencyjnej.
        </p>
      )}
    </div>
  );
}
