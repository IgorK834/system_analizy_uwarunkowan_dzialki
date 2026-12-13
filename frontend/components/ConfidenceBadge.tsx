import type { SourceMetadata } from "@/lib/types";

/** Pewność danych źródła i flaga ręcznej weryfikacji; brak metadanych to jawny komunikat, nie domyślna pewność. */
export function ConfidenceBadge({ source }: { source: SourceMetadata | null }) {
  if (!source) {
    return <p className="section-empty">Brak metadanych źródła.</p>;
  }
  return (
    <p className="field-hint">
      Pewność danych: {(source.confidence * 100).toFixed(0)}%
      {source.manual_review_required && " · wymaga weryfikacji"}
    </p>
  );
}
