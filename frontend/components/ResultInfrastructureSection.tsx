import { ConfidenceBadge } from "@/components/ConfidenceBadge";
import type { InfrastructureResult } from "@/lib/types";

export function InfrastructureSection({ items }: { items: InfrastructureResult[] }) {
  return (
    <section className="result-section" aria-label="Infrastruktura i sieci uzbrojenia terenu">
      <h3>Infrastruktura</h3>
      {items.length === 0 && (
        <p className="section-empty">
          Nie sprawdzono albo nie wykryto sieci uzbrojenia terenu na działce.
        </p>
      )}
      {items.length > 0 && (
        <ul className="result-list">
          {items.map((item, index) => (
            <li key={`${item.network_type}-${index}`} className="result-list-item">
              <strong>{item.network_type}</strong>
              <p>Bufor techniczny: {item.buffer_m.toLocaleString("pl-PL")} m</p>
              {item.affects_buildable_area && (
                <p className="manual-review">
                  Strefa pomniejszyła szacowany obszar zabudowy o{" "}
                  {item.zone_area_sqm.toLocaleString("pl-PL")} m².
                </p>
              )}
              {item.rule_note && <p className="field-hint">{item.rule_note}</p>}
              <ConfidenceBadge source={item.source} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
