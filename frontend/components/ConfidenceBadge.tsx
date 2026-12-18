import { CONFIDENCE_METRIC, CONFIDENCE_METRIC_HELP, confidencePercent, describeConfidence } from "@/lib/confidence";
import type { SourceMetadata } from "@/lib/types";

/**
 * Jedna metryka pewności (#329): „Pewność danych źródła: 95% (wysoka)”. Gdy wynik wymaga ręcznej weryfikacji, opis
 * słowny brzmi „wymaga weryfikacji” (nigdy „wysoka”). Opis metryki jest podpowiedzią (title); brak metadanych to jawny
 * komunikat, nie domyślna pewność.
 */
export function ConfidenceBadge({ source }: { source: SourceMetadata | null }) {
  if (!source) {
    return <p className="section-empty">Brak metadanych źródła.</p>;
  }
  return (
    <p className="field-hint" title={CONFIDENCE_METRIC_HELP}>
      {CONFIDENCE_METRIC}: {confidencePercent(source.confidence)} ({describeConfidence(source.confidence, source.manual_review_required)})
    </p>
  );
}
