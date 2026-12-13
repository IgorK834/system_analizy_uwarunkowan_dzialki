/**
 * Fixture'y karty podsumowania (AU-301): zamrożone odpowiedzi z korpusu (`test/corpus`, te same, na których stoi
 * raport PDF) uzupełnione realnymi przypadkami kompletności, stanów MPZP, terenu i drogi z `test/*Fixtures.ts`.
 */
import multizone from "@/test/corpus/multizone.json";
import type { AnalyzeResponse } from "@/lib/types";
import { ROAD_CASES } from "@/test/bdotFixtures";
import { COMPLETENESS_CASES } from "@/test/completenessFixtures";
import { MPZP_ACTS_CASES } from "@/test/mpzpActsFixtures";
import { buildAnalyzeResponse } from "@/test/fixtures";
import { NO_COVERAGE_TERRAIN, TIMEOUT_TERRAIN } from "@/test/terrainFixtures";

/** Korpus sprzed pól `nearest_distance_m` / `proximities` sekcji ryzyka — uzupełnione tak jak w teście surowych kodów. */
function hydrate(response: AnalyzeResponse): AnalyzeResponse {
  const copy = JSON.parse(JSON.stringify(response)) as AnalyzeResponse;
  for (const section of copy.risk_sections ?? []) {
    (section as { nearest_distance_m?: number | null }).nearest_distance_m ??= null;
    (section as { proximities?: unknown[] }).proximities ??= [];
  }
  return copy;
}

const CORPUS = hydrate((multizone as unknown as { response: AnalyzeResponse }).response);

/** Pełny wynik: dwie strefy MPZP (MN.1 62,5% i U.2 37,5%), POG, powódź i przyroda, teren, droga; kompletność „complete_vector”. */
export function fullResult(): AnalyzeResponse {
  const completeness = COMPLETENESS_CASES.complete_vector;
  return {
    ...CORPUS,
    analysis_id: 42,
    access_token: "token-42",
    status: "complete",
    completeness,
    headline: completeness.headline,
    road_context: ROAD_CASES.available,
  };
}

/**
 * Wynik częściowy: ISOK niedostępny, teren bez pokrycia, brak drogi, a status nagłówkowy „partial_pog” uznaje POG za
 * brakujący mimo że odpowiedź niesie strefy POG (status nagłówkowy ma pierwszeństwo).
 */
export function partialResult(): AnalyzeResponse {
  const completeness = COMPLETENESS_CASES.partial_pog;
  const base = fullResult();
  return {
    ...base,
    status: "partial",
    completeness,
    headline: completeness.headline,
    risk_sections: (base.risk_sections ?? []).map((section) =>
      section.section === "flood"
        ? { ...section, status: "unavailable", reason_code: "SERVICE_TIMEOUT", relation: "unknown" }
        : section,
    ),
    terrain: NO_COVERAGE_TERRAIN,
    road_context: { ...ROAD_CASES.available, status: "unavailable", reason_code: "ROAD_CONTEXT_UNAVAILABLE", nearest: null },
  };
}

/** Błąd analizy: brak geometrii, stref i wyników sekcji. */
export function failedResult(): AnalyzeResponse {
  return buildAnalyzeResponse({ status: "failed", analysis_id: null, access_token: null });
}

export { MPZP_ACTS_CASES, NO_COVERAGE_TERRAIN, ROAD_CASES, TIMEOUT_TERRAIN };
