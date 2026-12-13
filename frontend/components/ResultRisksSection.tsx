import { ConfidenceBadge } from "@/components/ConfidenceBadge";
import { capitalizeFirst, hasLabel, label as codeLabel } from "@/lib/labels";
import type { RiskResult, RiskSectionResult } from "@/lib/types";

const RISK_SECTION_LABEL: Record<RiskSectionResult["section"], string> = {
  flood: "Zagrożenie powodziowe",
  nature: "Przyroda i obiekty środowiskowe",
};

function proximityText(item: RiskSectionResult["proximities"][number]): string {
  if (item.status === "intersection") return "przecina działkę (0 m)";
  if (item.status === "near" && item.distance_m !== null) {
    return `${item.distance_m.toLocaleString("pl-PL", { maximumFractionDigits: 1 })} m od granicy działki`;
  }
  return `brak obiektu w promieniu ${item.search_radius_m.toLocaleString("pl-PL")} m`;
}

/** Tytuł pozycji ryzyka: etykieta typu ryzyka (albo formy ochrony) ze wspólnego słownika, nie surowy kod. */
function riskTitle(item: RiskResult): string {
  const category = hasLabel("risk_type", item.risk_type) || !item.protection_type ? "risk_type" : "protection_type";
  return capitalizeFirst(codeLabel(category, category === "risk_type" ? item.risk_type : item.protection_type));
}

export function RisksSection({
  items,
  sections,
}: {
  items: RiskResult[];
  sections: RiskSectionResult[];
}) {
  return (
    <section className="result-section" aria-label="Ryzyka środowiskowe i przestrzenne">
      <h3>Ryzyka</h3>
      {sections.map((section) => (
        <article key={section.section} className="result-list-item">
          <strong>{RISK_SECTION_LABEL[section.section]}</strong>
          {section.status !== "available" ? (
            <p className="manual-review">
              Dane niedostępne ({section.reason_code ? codeLabel("reason", section.reason_code) : "nieustalona przyczyna"}). Brak wyniku nie oznacza braku ograniczeń.
            </p>
          ) : (
            <>
              {section.relation === "none_within_radius" && (
                <p className="section-empty">Nie wykryto obiektów w sprawdzonych promieniach.</p>
              )}
              {section.nearest_distance_m !== null && (
                <p>
                  Najbliższy obiekt: {section.nearest_distance_m.toLocaleString("pl-PL", { maximumFractionDigits: 1 })} m od granicy działki.
                </p>
              )}
              <ul className="result-list">
                {section.proximities.map((proximity) => (
                  <li key={`${section.section}-${proximity.layer_name}-${proximity.category}`}>
                    <span>{proximity.label}: {proximityText(proximity)}</span>
                    {proximity.name && <span> · {proximity.name}</span>}
                    {proximity.informational_only && <span> · informacja geometryczna</span>}
                  </li>
                ))}
              </ul>
            </>
          )}
          {section.preliminary_assessment?.status === "contract_required" && (
            <p className="field-hint">
              Wstępna ocena {section.preliminary_assessment.method}: niewyliczona — kontrakt wymaga potwierdzenia. {section.preliminary_assessment.note}
            </p>
          )}
          <ConfidenceBadge source={section.source} />
        </article>
      ))}
      {sections.length === 0 && items.length === 0 && (
        <p className="section-empty">
          Nie sprawdzono albo nie wykryto ryzyk środowiskowych ani przestrzennych.
        </p>
      )}
      {items.length > 0 && (
        <ul className="result-list">
          {items.map((item, index) => (
            <li key={`${item.risk_type}-${index}`} className="result-list-item">
              <strong>{riskTitle(item)}</strong>
              <p>{item.description}</p>
              <ConfidenceBadge source={item.source} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
