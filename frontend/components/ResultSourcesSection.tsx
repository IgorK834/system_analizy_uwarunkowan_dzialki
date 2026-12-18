import { CollapsibleSection } from "@/components/CollapsibleSection";
import { ConfidenceBadge } from "@/components/ConfidenceBadge";
import { CONFIDENCE_METRIC_HELP } from "@/lib/confidence";
import { label as codeLabel } from "@/lib/labels";
import { uniqueSources } from "@/lib/warnings";
import type { SourceMetadata } from "@/lib/types";

/** Źródła danych analizy bez duplikatów po `source_id` + `data_release_id` (#329): sekcja zwijana, domyślnie zwinięta. */
export function SourcesSection({ sources: rawSources }: { sources: SourceMetadata[] }) {
  const sources = uniqueSources(rawSources);
  return (
    <CollapsibleSection title="Źródła" hint={String(sources.length)} testId="section-sources">
      <section className="result-section result-section-flat" aria-label="Źródła danych">
        {sources.length === 0 && (
          <p className="section-empty">Brak zarejestrowanych źródeł dla tej analizy.</p>
        )}
        {sources.length > 0 && (
          <p className="field-hint">{CONFIDENCE_METRIC_HELP}</p>
        )}
        {sources.length > 0 && (
          <ul className="result-list">
            {sources.map((source, index) => (
              <li key={`${source.source_name}-${index}`} className="result-list-item">
                <strong>{codeLabel("source", source.source_name)}</strong>
                <ConfidenceBadge source={source} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </CollapsibleSection>
  );
}
