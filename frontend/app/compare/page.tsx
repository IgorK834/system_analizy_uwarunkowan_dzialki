"use client";

import { useRef, useState } from "react";

import { CompareView } from "@/components/CompareView";
import { ApiError, getSavedAnalysis } from "@/lib/api";
import { MAX_COMPARED, MIN_COMPARED, buildComparison, parseShareLink } from "@/lib/compare";
import type { AnalyzeResponse } from "@/lib/types";

const SLOT_NAMES = ["Działka A", "Działka B", "Działka C (opcjonalnie)"];
const INVALID_LINK =
  "To nie jest link udostępnienia analizy (oczekiwany kształt: …/a/{numer}?t=…). Link bez tokenu nie otwiera analizy.";

type Outcome = {
  results: AnalyzeResponse[];
  errors: { slot: number; message: string }[];
};

/**
 * Porównanie 2–3 zapisanych analiz (#350). Każda analiza jest czytana z własnego linku udostępnienia i tokenu
 * (`GET /analyze/{id}`, nagłówek `X-Analysis-Token`) — porównanie niczego nie omija w kontroli dostępu AU-005 i nie
 * wydaje nowych linków. Tokeny nie trafiają do adresu strony.
 */
export default function ComparePage() {
  const [links, setLinks] = useState<string[]>(["", "", ""]);
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  async function run() {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    const errors: Outcome["errors"] = [];
    const jobs: { slot: number; analysisId: number; token: string }[] = [];
    links.forEach((value, slot) => {
      if (!value.trim()) {
        if (slot < MIN_COMPARED) errors.push({ slot, message: "Podaj link udostępnienia analizy." });
        return;
      }
      const parsed = parseShareLink(value);
      if (parsed) jobs.push({ slot, analysisId: parsed.analysisId, token: parsed.token });
      else errors.push({ slot, message: INVALID_LINK });
    });
    if (errors.length > 0) {
      setOutcome({ results: [], errors });
      return;
    }
    setBusy(true);
    setOutcome(null);
    type Loaded = { slot: number; result: AnalyzeResponse; message?: undefined } | { slot: number; message: string; result?: undefined };
    const loaded: Loaded[] = await Promise.all(
      jobs.map(async (job): Promise<Loaded> => {
        try {
          const { result } = await getSavedAnalysis(job.analysisId, job.token, { signal: controller.signal });
          return { slot: job.slot, result };
        } catch (caught) {
          return {
            slot: job.slot,
            message: caught instanceof ApiError ? caught.message : "Nie udało się otworzyć zapisanej analizy.",
          };
        }
      }),
    );
    if (controller.signal.aborted) return;
    setBusy(false);
    setOutcome({
      results: loaded.flatMap((entry) => (entry.result ? [entry.result] : [])),
      errors: loaded.flatMap((entry) => (entry.message ? [{ slot: entry.slot, message: entry.message }] : [])),
    });
  }

  const model =
    outcome && outcome.errors.length === 0 && outcome.results.length >= MIN_COMPARED
      ? buildComparison(outcome.results.slice(0, MAX_COMPARED))
      : null;

  return (
    <main className="app-shell compare-page">
      <header className="app-header">
        <div>
          <span className="eyebrow">Porównanie</span>
          <h1>Porównanie działek</h1>
        </div>
        <p>
          Wklej linki udostępnienia dwóch lub trzech zapisanych analiz („Udostępnij” w wyniku analizy). Analizy są
          czytane ze snapshotów, bez ponownej analizy; wynik ma charakter informacyjny i wymaga weryfikacji.
        </p>
      </header>

      <div className="compare-body">
        <form
          className="compare-form"
          onSubmit={(event) => {
            event.preventDefault();
            void run();
          }}
        >
          {SLOT_NAMES.map((name, slot) => (
            <label key={name}>
              {name}
              <input
                value={links[slot]}
                onChange={(event) => {
                  const next = [...links];
                  next[slot] = event.target.value;
                  setLinks(next);
                  setOutcome(null);
                }}
                spellCheck={false}
                autoComplete="off"
                placeholder="https://…/a/123?t=…"
                data-testid={`compare-link-${slot}`}
              />
              {outcome?.errors
                .filter((error) => error.slot === slot)
                .map((error) => (
                  <span key={error.message} role="alert" className="analysis-error" data-testid={`compare-error-${slot}`}>
                    {error.message}
                  </span>
                ))}
            </label>
          ))}
          <button type="submit" className="secondary-button" disabled={busy}>
            {busy ? "Wczytywanie…" : "Porównaj"}
          </button>
        </form>

        {model && <CompareView model={model} />}
      </div>
    </main>
  );
}
