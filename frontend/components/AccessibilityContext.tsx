import {
  accessibilityOrUnknown,
  accessibilityReasonLabel,
  accessibilityStatusLabel,
  formatDuration,
  formatMeters,
  formatSquareMeters,
  poiLabel,
} from "@/lib/accessibility";
import type { AccessibilityResult } from "@/lib/types";

/**
 * Dostępność usług i transportu (BK-803): czas trasy po sieci z jawnymi założeniami, osobno od odległości w linii prostej.
 * Sieć i punkty usług pochodzą z BDOT10k; bez potwierdzonego źródła albo bez wydania w okolicy sekcja nie pokazuje żadnego modelu zastępczego.
 */
export function AccessibilityContext({ value }: { value: AccessibilityResult | null | undefined }) {
  const state = accessibilityOrUnknown(value);
  const reason = accessibilityReasonLabel(state.reason_code);
  return (
    <section className="result-section" aria-label="Dostępność usług i transportu" data-testid="accessibility-context">
      <h3>Dostępność usług i transportu (opcjonalnie)</h3>
      <p data-testid="accessibility-status">
        {accessibilityStatusLabel(state.status)}
        {reason ? ` — ${reason}` : ""}
      </p>
      {state.status !== "available" && (
        <p className="manual-review">
          Dostępności nie ustalono. Brak danych nie oznacza braku usług ani braku połączenia.
          {value?.contract_status === "research" ? ` Raport rozpoznania: ${value.research_report}.` : ""}
        </p>
      )}
      {value && value.status === "available" && (
        <p data-testid="accessibility-versions">
          Silnik {value.engine_version}, sieć {value.network_version}, profil {value.profile_version}
          {value.poi_version ? `, punkty usług ${value.poi_version}` : ""}. Progi: {value.thresholds_min.join("/")} min.
        </p>
      )}
      {value?.modes.map((mode) => (
        <div key={mode.mode} data-testid={`accessibility-mode-${mode.mode}`}>
          <h4>Tryb: {mode.label}</h4>
          <p>
            Punkt startu:{" "}
            {mode.snap
              ? `węzeł ${mode.snap.node_id}, ${formatMeters(mode.snap.distance_m)} od punktu wskazanego`
              : (accessibilityReasonLabel(mode.reason_code) ?? "nie określono")}
            .
          </p>
          {mode.truncated_minutes && mode.truncated_minutes.length > 0 && (
            <p className="manual-review" data-testid={`accessibility-truncated-${mode.mode}`}>
              Izochrona {mode.truncated_minutes.join(", ")} min sięga granicy pobranej sieci — obszar osiągalny jest zaniżony.
            </p>
          )}
          {mode.isochrones.length > 0 && (
            <ul>
              {mode.isochrones.map((iso) => (
                <li key={iso.minutes}>
                  Izochrona {iso.minutes} min: {formatSquareMeters(iso.area_sqm)}, {iso.reachable_nodes} węzłów sieci
                </li>
              ))}
            </ul>
          )}
          {mode.poi_routes.length > 0 && (
            <div className="result-table-scroll" role="region" aria-label={`Trasy do punktów usług — ${mode.label}`}>
              <table className="result-table">
                <caption>Czas trasy po sieci a odległość w linii prostej</caption>
                <thead>
                  <tr>
                    <th scope="col">Cel</th>
                    <th scope="col">W linii prostej</th>
                    <th scope="col">Czas trasy</th>
                    <th scope="col">Długość trasy</th>
                  </tr>
                </thead>
                <tbody>
                  {mode.poi_routes.map((route) => (
                    <tr key={route.poi_id}>
                      <td>{poiLabel(route)}</td>
                      <td>{formatMeters(route.straight_line_m)}</td>
                      <td>{formatDuration(route.duration_s, route.reachable)}</td>
                      <td>{route.reachable ? formatMeters(route.distance_m) : "nie określono"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <details>
            <summary>Założenia trybu {mode.label}</summary>
            <ul>
              {mode.assumptions.map((assumption) => (
                <li key={assumption}>{assumption}</li>
              ))}
            </ul>
          </details>
        </div>
      ))}
      {value?.warnings.map((warning) => (
        <p className="manual-review" key={warning}>
          {warning}
        </p>
      ))}
      <p className="result-preview" role="note">
        {value?.interpretation_note ?? "Czas trasy jest modelem po sieci, nie odległością w linii prostej."}
      </p>
    </section>
  );
}
