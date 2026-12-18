import { CollapsibleSection } from "@/components/CollapsibleSection";
import { label, plainWarning, term } from "@/lib/labels";
import { consolidateWarnings } from "@/lib/warnings";
import type { WarningMessage } from "@/lib/types";

/**
 * Lista ostrzeżeń analizy (#329): ostrzeżenia o tej samej treści są jednym wpisem z listą sekcji, a poziom ma ustaloną
 * semantykę (opis pod listą): „Błąd źródła lub systemu” oznacza awarię, nigdy brak danych. Sekcja zwijana, domyślnie
 * zwinięta; karta podsumowania pokazuje tylko pozycje do ręcznego sprawdzenia.
 */
export function WarningsSection({ warnings }: { warnings: WarningMessage[] }) {
  const items = consolidateWarnings(warnings);
  return (
    <CollapsibleSection title="Ostrzeżenia" hint={String(items.length)} testId="section-warnings">
      <section className="result-section result-section-flat" aria-label="Ostrzeżenia">
        {items.length === 0 && <p className="section-empty">Brak ostrzeżeń dla tej analizy.</p>}
        {items.length > 0 && (
          <>
            <ul className="result-list">
              {items.map((warning, index) => (
                <li key={`${warning.code}-${index}`} className="result-list-item" data-testid="warning-item">
                  <span className={`severity-badge severity-${warning.severity}`}>
                    {label("warning_severity", warning.severity)}
                  </span>
                  <p>{plainWarning(warning.message)}</p>
                  {warning.sections && warning.sections.length > 1 && (
                    <p className="field-hint" data-testid="warning-sections">
                      {term("warning_sections")}: {warning.sections.map((name) => label("source", name)).join(", ")}
                    </p>
                  )}
                </li>
              ))}
            </ul>
            <p className="field-hint">{term("warning_severity_help")}</p>
          </>
        )}
      </section>
    </CollapsibleSection>
  );
}
