import { type ReviewEntry, PAGE_QUALITY_LABELS, describeFlag, formatValue, requiresReview } from "@/lib/mpzpReview";

interface Props {
  entries: ReviewEntry[];
  selectedId: number | null;
  onSelect: (valueId: number) => void;
}

/** Lista kolejki: strefa, parametr, wartość, cytat, miejsce, powody, jakość strony i ruch aktu. Cytaty są wyświetlane jako tekst. */
export default function MpzpReviewQueue({ entries, selectedId, onSelect }: Props) {
  return (
    <div className="result-table-scroll">
      <table className="result-table" data-testid="review-queue">
        <caption>Wartości do przeglądu</caption>
        <thead>
          <tr>
            <th scope="col">Akt / strefa</th>
            <th scope="col">Parametr</th>
            <th scope="col">Wartość</th>
            <th scope="col">Cytat i miejsce</th>
            <th scope="col">Powód przeglądu</th>
            <th scope="col">Jakość strony</th>
            <th scope="col">Ruch aktu</th>
            <th scope="col">
              <span className="visually-hidden">Działanie</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <tr key={entry.value_id} aria-selected={entry.value_id === selectedId} data-testid={`review-row-${entry.value_id}`}>
              <td>
                {entry.act_key}
                <br />
                strefa {entry.zone_symbol}
              </td>
              <td>{entry.parameter_name}</td>
              <td>{formatValue(entry)}</td>
              <td>
                <q>{entry.quote ?? "brak cytatu"}</q>
                <br />
                {entry.page_number !== null ? `strona ${entry.page_number}` : "strona nieznana"}
              </td>
              <td>
                {requiresReview(entry) ? "wymaga przeglądu (skan)" : "wymaga przeglądu"}
                {entry.review_flags.length > 0 && <small> — {entry.review_flags.map(describeFlag).join("; ")}</small>}
              </td>
              <td>{entry.page_quality ? PAGE_QUALITY_LABELS[entry.page_quality] : "—"}</td>
              <td>{entry.act_request_count}</td>
              <td>
                <button type="button" className="secondary-button" onClick={() => onSelect(entry.value_id)}>
                  Przejrzyj <span className="visually-hidden">wartość {entry.value_id}</span>
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
