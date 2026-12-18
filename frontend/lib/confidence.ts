import { label, term } from "@/lib/labels";

/**
 * Jedna metryka pewności (#329): „Pewność danych źródła” — wiarygodność odpowiedzi źródła w skali 0–100%.
 * Lustro `describe_confidence` z `backend/app/core/report_config.py`; etykiety pasm i opis metryki pochodzą ze wspólnego
 * słownika. Gdy wynik wymaga ręcznej weryfikacji, zamiast pasma pokazujemy „wymaga weryfikacji”, więc „wysoka” nigdy
 * nie stoi obok wymogu weryfikacji.
 */
export const CONFIDENCE_HIGH_THRESHOLD = 0.8;
export const CONFIDENCE_MEDIUM_THRESHOLD = 0.5;

export function describeConfidence(confidence: number | null | undefined, manualReviewRequired = false): string {
  if (manualReviewRequired || confidence === null || confidence === undefined) return label("confidence_band", "review");
  if (confidence >= CONFIDENCE_HIGH_THRESHOLD) return label("confidence_band", "high");
  if (confidence >= CONFIDENCE_MEDIUM_THRESHOLD) return label("confidence_band", "medium");
  return label("confidence_band", "low");
}

export function confidencePercent(confidence: number): string {
  return `${(confidence * 100).toFixed(0)}%`;
}

export const CONFIDENCE_METRIC = term("confidence_metric");
export const CONFIDENCE_METRIC_HELP = term("confidence_metric_help");
