import {
  exclusionLabel,
  formatAreaSqm,
  formatPeriod,
  formatRadius,
  formatUnitPrice,
  marketOrUnknown,
  marketReasonLabel,
  marketStatusLabel,
  nonMarketLabel,
} from "@/lib/market";
import type { MarketResult } from "@/lib/types";
import { label as codeLabel } from "@/lib/labels";

/**
 * Kontekst rynku nieruchomości z RCN (BK-802): obserwacje z jawnego okresu, promienia i rodzaju — nie wycena działki.
 * Próba < 5 ukrywa statystyki z powodem; brak danych, brak pokrycia i awaria usługi są rozłączne i nigdy nie oznaczają ceny 0.
 */
export function MarketContext({ value }: { value: MarketResult | null | undefined }) {
  const state = marketOrUnknown(value);
  const reason = marketReasonLabel(state.reason_code);
  const query = value?.query ?? null;
  return (
    <section className="result-section" aria-label="Kontekst rynku nieruchomości (RCN)" data-testid="market-context">
      <h3>Kontekst rynku (RCN) — obserwacje, nie wycena</h3>
      <p data-testid="market-status">
        {marketStatusLabel(state.status)}
        {reason ? ` — ${reason}` : ""}
      </p>
      {state.status !== "available" && state.status !== "no_match" && (
        <p className="manual-review">
          Kontekstu rynku nie ustalono. Brak danych nie oznacza braku transakcji, a niedostępność usługi nie jest ceną 0.
        </p>
      )}
      {query && (
        <p data-testid="market-query">
          Zakres: promień {formatRadius(query.radius_m)} od granicy działki, okno {query.window_months} mies. (
          {query.window_start} – {query.window_end}, wg daty dokumentu), ceny {query.price_basis} w {query.currency},
          jednostka {query.price_unit}, wszystkie powierzchnie w m²; kwantyle: {query.quantile_method}.
        </p>
      )}
      {value && value.groups.length > 0 && (
        <div className="result-table-scroll" role="region" aria-label="Statystyki cen jednostkowych transakcji">
          <table className="result-table">
            <caption>Ceny jednostkowe transakcji z RCN (wolny rynek, pełne prawo własności)</caption>
            <thead>
              <tr>
                <th scope="col">Rodzaj</th>
                <th scope="col">Mianownik ceny</th>
                <th scope="col">Transakcje</th>
                <th scope="col">Próba cen</th>
                <th scope="col">Okres</th>
                <th scope="col">Mediana</th>
                <th scope="col">Mediana powierzchni</th>
                <th scope="col">Kwartyle Q1–Q3</th>
                <th scope="col">Zakres</th>
              </tr>
            </thead>
            <tbody>
              {value.groups.map((group) => (
                <tr key={group.kind} data-testid={`market-group-${group.kind}`}>
                  <td>{group.label}</td>
                  <td>{group.denominator}</td>
                  <td>
                    {group.transaction_count} (w tym wolny rynek: {group.free_market_count})
                  </td>
                  <td>
                    {group.priced_count} (min. {group.min_sample_size})
                  </td>
                  <td>{formatPeriod(group.period_start, group.period_end)}</td>
                  {group.statistics ? (
                    <>
                      <td>{formatUnitPrice(group.statistics.median)}</td>
                      <td data-testid={`market-area-${group.kind}`}>{formatAreaSqm(group.median_area_sqm)}</td>
                      <td>
                        {formatUnitPrice(group.statistics.q1)} – {formatUnitPrice(group.statistics.q3)}
                      </td>
                      <td>
                        {formatUnitPrice(group.statistics.minimum)} – {formatUnitPrice(group.statistics.maximum)}
                      </td>
                    </>
                  ) : (
                    <td colSpan={4} data-testid="market-hidden">
                      statystyki ukryte: {marketReasonLabel(group.hidden_reason) ?? "brak powodu"}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {value?.groups.map((group) => {
        const excluded = Object.entries(group.excluded);
        const nonMarket = Object.entries(group.non_market);
        if (excluded.length === 0 && nonMarket.length === 0) return null;
        return (
          <details key={`${group.kind}-details`} className="result-preview">
            <summary>Wykluczenia z cen jednostkowych — {group.label}</summary>
            <ul>
              {excluded.map(([code, count]) => (
                <li key={code}>
                  {count} × {exclusionLabel(code)}
                </li>
              ))}
              {nonMarket.map(([code, count]) => (
                <li key={code}>
                  {count} × {nonMarketLabel(code)} (poza statystyką wolnego rynku)
                </li>
              ))}
            </ul>
          </details>
        );
      })}
      {value && value.status === "available" && (
        <p className="result-preview">
          Z rejestru zwrócono {value.raw_rows} wierszy; po deduplikacji (łącznie złączono {value.duplicates_collapsed}{" "}
          powtórzeń, odrzucono {value.old_versions_dropped} starszych wersji) powstały obserwacje powyżej.
          {value.same_parcel_transactions > 0
            ? ` Transakcje na tej działce (${value.same_parcel_transactions}) nie wchodzą do statystyk.`
            : ""}
        </p>
      )}
      {value?.warnings.map((warning) => (
        <p className="manual-review" key={warning}>
          {warning}
        </p>
      ))}
      {value?.source && (
        <p className="result-preview" data-testid="market-source">
          Źródło: {codeLabel("source", value.source.source_name)}
          {value.source.fetched_at ? `, pobrano ${value.source.fetched_at.slice(0, 10)}` : ""}
          {value.source.data_as_of_reason ? `. ${value.source.data_as_of_reason}` : ""}
        </p>
      )}
      <p className="result-preview" role="note">
        {value?.interpretation_note ??
          "Obserwacje z Rejestru Cen Nieruchomości — nie wycena działki ani ocena inwestycyjna."}{" "}
        {value?.personal_data_policy ?? ""}
      </p>
    </section>
  );
}
