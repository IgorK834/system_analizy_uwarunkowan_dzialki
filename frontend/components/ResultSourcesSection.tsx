import { CollapsibleSection } from "@/components/CollapsibleSection";
import { ConfidenceBadge } from "@/components/ConfidenceBadge";
import { label as codeLabel } from "@/lib/labels";
import type { SourceMetadata } from "@/lib/types";

/** Źródła danych analizy: sekcja zwijana, domyślnie zwinięta. */
export function SourcesSection({ sources }: { sources: SourceMetadata[] }) {
  return (
    <CollapsibleSection title="Źródła" hint={String(sources.length)} testId="section-sources">
      <section className="result-section result-section-flat" aria-label="Źródła danych">
        {sources.length === 0 && (
          <p className="section-empty">Brak zarejestrowanych źródeł dla tej analizy.</p>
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
