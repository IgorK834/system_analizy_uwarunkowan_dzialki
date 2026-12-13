import { CollapsibleSection } from "@/components/CollapsibleSection";
import { plainWarning } from "@/lib/labels";
import type { WarningMessage } from "@/lib/types";

const SEVERITY_LABEL: Record<WarningMessage["severity"], string> = {
  info: "Informacja",
  warning: "Ostrzeżenie",
  error: "Błąd",
};

/**
 * Pełna lista ostrzeżeń analizy (bez deduplikacji): sekcja zwijana, domyślnie zwinięta. Karta podsumowania
 * pokazuje tylko pozycje do ręcznego sprawdzenia, bez powtórzeń; stopniowanie ostrzeżeń to osobne zadanie.
 */
export function WarningsSection({ warnings }: { warnings: WarningMessage[] }) {
  return (
    <CollapsibleSection title="Ostrzeżenia" hint={String(warnings.length)} testId="section-warnings">
      <section className="result-section result-section-flat" aria-label="Ostrzeżenia">
        {warnings.length === 0 && <p className="section-empty">Brak ostrzeżeń dla tej analizy.</p>}
        {warnings.length > 0 && (
          <ul className="result-list">
            {warnings.map((warning, index) => (
              <li key={`${warning.code}-${index}`} className="result-list-item">
                <span className={`severity-badge severity-${warning.severity}`}>
                  {SEVERITY_LABEL[warning.severity]}
                </span>
                <p>{plainWarning(warning.message)}</p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </CollapsibleSection>
  );
}
