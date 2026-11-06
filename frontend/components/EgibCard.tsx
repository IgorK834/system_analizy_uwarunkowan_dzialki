import { egibOrUnknown, egibReasonLabel, egibStatusLabel } from "@/lib/egib";
import type { EgibResult } from "@/lib/types";

const sqm = (value: number | null) =>
  value === null ? "nie określono" : `${value.toLocaleString("pl-PL", { maximumFractionDigits: 2 })} m²`;

/** Nieosobowe dane ewidencyjne (AU-212): powierzchnia urzędowa, użytki i klasy gleby; brak danych ≠ brak użytku. */
export function EgibCard({ value }: { value: EgibResult | null | undefined }) {
  const state = egibOrUnknown(value);
  const reason = egibReasonLabel(state.reason_code);
  return (
    <section className="result-section" aria-label="Dane ewidencyjne (EGiB)" data-testid="egib-card">
      <h3>Dane ewidencyjne (EGiB)</h3>
      <p data-testid="egib-status">
        {egibStatusLabel(state.status, state.reason_code)}
        {reason ? ` — ${reason}` : ""}
      </p>
      {state.status !== "available" && state.reason_code !== "EGIB_POLYGON_NOT_A_PARCEL" && (
        <p className="manual-review">
          Danych ewidencyjnych nie ustalono w pełni. Brak danych nie oznacza braku użytku, klasy gleby ani ograniczeń.
        </p>
      )}
      {value && value.parcels.length > 0 && (
        <div className="result-table-scroll" role="region" aria-label="Dane ewidencyjne działek">
          <table className="result-table">
            <caption>Dane z powiatowej usługi WFS (wyłącznie atrybuty nieosobowe)</caption>
            <thead>
              <tr>
                <th scope="col">Działka</th>
                <th scope="col">Stan</th>
                <th scope="col">Powierzchnia urzędowa</th>
                <th scope="col">Pole geometrii</th>
                <th scope="col">Różnica</th>
                <th scope="col">Użytki i klasy gleby</th>
              </tr>
            </thead>
            <tbody>
              {value.parcels.map((parcel) => (
                <tr key={parcel.parcel_identifier}>
                  <td>{parcel.parcel_identifier}</td>
                  <td>
                    {egibStatusLabel(parcel.status, parcel.reason_code)}
                    {parcel.reason_code && <small> ({egibReasonLabel(parcel.reason_code)})</small>}
                  </td>
                  <td>{sqm(parcel.official_area_sqm)}</td>
                  <td>{sqm(parcel.geometric_area_sqm)}</td>
                  <td>{sqm(parcel.area_difference_sqm)}</td>
                  <td>
                    {parcel.land_use.length > 0
                      ? parcel.land_use.map((item) => (item.recognized ? item.raw : `${item.raw} (poza słownikiem)`)).join("; ")
                      : (parcel.land_use_raw ?? "nie określono")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {value?.warnings.map((warning) => (
        <p className="manual-review" key={warning}>
          {warning}
        </p>
      ))}
      <p className="result-preview" role="note">
        {value?.personal_data_policy ??
          "System odczytuje wyłącznie atrybuty nieosobowe; dane osobowe nie są pobierane ani zapisywane."}{" "}
        {value?.interpretation_note ?? ""}
      </p>
    </section>
  );
}
