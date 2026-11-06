import { coverageDate, formatVolumeM3, matchMethodLabel, permitsOrUnknown, permitsReasonLabel, permitsStatusLabel } from "@/lib/permits";
import { verifiedHttpsHref } from "@/lib/safeLink";
import type { PermitsResult } from "@/lib/types";

/**
 * Pozwolenia na budowę (BK-804): kontekst informacyjny z urzędowym linkiem, metodą dopasowania i ograniczeniami.
 * Niedostępność źródła nie oznacza braku pozwoleń; wniosek, decyzja i uchylenie są odrębnymi rodzajami i statusami.
 */
export function PermitContext({ value }: { value: PermitsResult | null | undefined }) {
  const state = permitsOrUnknown(value);
  const reason = permitsReasonLabel(state.reason_code);
  const officialUrl = value ? verifiedHttpsHref(value.official_url, true) : null;
  return (
    <section className="result-section" aria-label="Pozwolenia na budowę" data-testid="permit-context">
      <h3>Pozwolenia na budowę (opcjonalnie)</h3>
      <p data-testid="permit-status">
        {permitsStatusLabel(state.status, state.reason_code)}
        {reason ? ` — ${reason}` : ""}
      </p>
      {state.status !== "available" && state.reason_code !== "PERMITS_NOT_APPLICABLE_NO_PARCEL" && (
        <p className="manual-review">
          Pozwoleń nie ustalono w pełni. Niedostępność źródła nie oznacza braku pozwoleń.
        </p>
      )}
      {value && value.items.length > 0 && (
        <div className="result-table-scroll" role="region" aria-label="Dokumenty z rejestru">
          <table className="result-table">
            <caption>
              Dokumenty powiązane z działką (wniosek, decyzja i uchylenie są odrębne)
              {value.documents_total && value.documents_total > value.items.length
                ? ` — pokazano ${value.items.length} z ${value.documents_total}`
                : ""}
            </caption>
            <thead>
              <tr>
                <th scope="col">Dokument</th>
                <th scope="col">Organ</th>
                <th scope="col">Rodzaj</th>
                <th scope="col">Status</th>
                <th scope="col">Zakres</th>
                <th scope="col">Data</th>
                <th scope="col">Dopasowanie</th>
                <th scope="col">Link urzędowy</th>
              </tr>
            </thead>
            <tbody>
              {value.items.map((item) => {
                const link = item.official_url ? verifiedHttpsHref(item.official_url, true) : null;
                return (
                  <tr key={item.permit_id} data-testid={`permit-${item.permit_id}`}>
                    <td>{item.permit_id}</td>
                    <td>{item.authority}</td>
                    <td>{item.document_kind_label}</td>
                    <td>{item.status_label}</td>
                    <td>
                      {item.scope ?? "nie określono"}
                      {item.category ? <small> · kategoria {item.category}</small> : null}
                      {item.volume_m3 ? <small> · {formatVolumeM3(item.volume_m3)}</small> : null}
                    </td>
                    <td>{item.document_date ?? "nie określono"}</td>
                    <td>
                      {matchMethodLabel(item.match_method)}
                      <br />
                      <small>{item.match_note}</small>
                    </td>
                    <td>
                      {link ? (
                        <a href={link} target="_blank" rel="noopener noreferrer">
                          rejestr urzędowy
                        </a>
                      ) : (
                        "nie określono"
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {value && value.coverage && value.coverage.length > 0 && (
        <details>
          <summary>Użyte pliki GUNB ({value.coverage.length})</summary>
          <ul data-testid="permit-coverage">
            {value.coverage.map((file) => (
              <li key={file.partition_key}>
                {file.label}: {file.source_file}, stan pliku {coverageDate(file.source_last_modified)}, rekordów {file.rows_stored.toLocaleString("pl-PL")}
              </li>
            ))}
          </ul>
          {value.missing_partitions && value.missing_partitions.length > 0 && (
            <p className="manual-review" data-testid="permit-missing">
              Niezaimportowane pliki: {value.missing_partitions.join(", ")} — wynik jest niepełny.
            </p>
          )}
        </details>
      )}
      {officialUrl && (
        <p>
          Urzędowa wyszukiwarka:{" "}
          <a href={officialUrl} target="_blank" rel="noopener noreferrer" data-testid="permit-official-link">
            {officialUrl}
          </a>
        </p>
      )}
      {value && value.limitations.length > 0 && (
        <details open>
          <summary>Ograniczenia</summary>
          <ul>
            {value.limitations.map((limitation) => (
              <li key={limitation}>{limitation}</li>
            ))}
          </ul>
        </details>
      )}
      {value?.warnings.map((warning) => (
        <p className="manual-review" key={warning}>
          {warning}
        </p>
      ))}
      <p className="result-preview" role="note">
        {value?.interpretation_note ?? "Informacja o dokumentach nie jest informacją o prawie do zabudowy działki."}
      </p>
    </section>
  );
}
