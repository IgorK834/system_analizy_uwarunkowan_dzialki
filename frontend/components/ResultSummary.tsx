import { useMemo } from "react";

import { CollapsibleSection } from "@/components/CollapsibleSection";
import { MAX_MANUAL_ITEMS, buildResultSummary } from "@/lib/resultSummary";
import type { AnalyzeResponse } from "@/lib/types";

/**
 * Karta podsumowania na górze wyniku (AU-301): co wiemy, czego nie wiemy (z powodem) i co sprawdzić ręcznie.
 * Wszystko wynika z odpowiedzi analizy (`lib/resultSummary.ts`). Sekcja jest domyślnie rozwinięta — jako jedyna.
 * Brak danych nigdy nie trafia do „Co wiemy” jako zdanie uspokajające.
 */
export function ResultSummary({ result }: { result: AnalyzeResponse }) {
  const model = useMemo(() => buildResultSummary(result), [result]);
  const manual = model.manual.slice(0, MAX_MANUAL_ITEMS);
  const hidden = model.manual.length - manual.length;

  return (
    <CollapsibleSection title="Podsumowanie" defaultOpen testId="result-summary">
      <div className="result-summary-card">
        <section aria-labelledby="summary-known-title" data-testid="summary-known">
          <h4 id="summary-known-title">Co wiemy</h4>
          {model.known.length === 0 ? (
            <p className="section-empty">Żadna z ocenianych sekcji nie ma ustalonego wyniku.</p>
          ) : (
            <ul className="summary-list">
              {model.known.map((line) => (
                <li key={line.topic} data-topic={line.topic}>
                  <strong>{line.title}:</strong> {line.text}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="summary-unknown-title" data-testid="summary-unknown">
          <h4 id="summary-unknown-title">Czego nie wiemy</h4>
          {model.unknown.length === 0 ? (
            <p className="section-empty">Żadna z ocenianych sekcji nie ma braku danych.</p>
          ) : (
            <ul className="summary-list">
              {model.unknown.map((item) => (
                <li key={item.id}>
                  <strong>{item.title}:</strong> {item.reason}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="summary-manual-title" data-testid="summary-manual">
          <h4 id="summary-manual-title">Co sprawdzić ręcznie</h4>
          {manual.length === 0 ? (
            <p className="section-empty">Wynik nie wskazuje pozycji do ręcznego sprawdzenia.</p>
          ) : (
            <ul className="summary-list">
              {manual.map((item) => (
                <li key={item.id}>
                  {item.text}
                  {item.href && item.linkLabel && (
                    <>
                      {" — "}
                      <a href={item.href} target="_blank" rel="noopener noreferrer">
                        {item.linkLabel}
                      </a>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
          {hidden > 0 && (
            <p className="field-hint">
              Oraz {hidden} kolejnych — pełna lista jest w sekcji „Ostrzeżenia” i w macierzy jakości.
            </p>
          )}
        </section>
      </div>
    </CollapsibleSection>
  );
}
