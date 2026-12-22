import { BdotSourceLine } from "@/components/BdotSourceLine";
import { bdotReasonLabel } from "@/lib/bdot";
import { SOILS_STATUS_LABELS, soilCodes, soilsNotCoveredLabels, soilsOrUnknown, soilsStatusNote } from "@/lib/soils";
import type { SoilsResult } from "@/lib/types";

function yesNo(value: boolean | null): string {
  return value == null ? "—" : value ? "tak" : "nie";
}

/**
 * Gleby z Mapy glebowo-rolniczej GUGiK (#321): kontury glebowe pod punktami próbkowania działki.
 *
 * Sekcja jest punktowa i archiwalna: nie pokazuje pola, udziału procentowego ani odległości (zasada małej skali). Kody kompleksu i typu
 * gleby są przekazane bez interpretacji. Brak konturu, brak pokrycia i awaria zapytania mają osobne komunikaty — żaden nie jest
 * prezentowany jako „brak gleb”, a nieznana wartość to „—”, nie 0.
 */
export function SoilsCard({ value }: { value: SoilsResult | null | undefined }) {
  const section = soilsOrUnknown(value);
  const note = soilsStatusNote(section.status);
  const reason = section.status === "available" ? null : bdotReasonLabel(section.reason_code);
  const partial = section.status === "available" && section.reason_code === "SOILS_PROBE_PARTIAL";

  return (
    <section className="result-section" aria-label="Gleby">
      <h3>Gleby (mapa glebowo-rolnicza)</h3>
      <dl className="result-summary bdot-summary">
        <div>
          <dt>Status</dt>
          <dd data-testid="soils-status" data-status={section.status}>
            {SOILS_STATUS_LABELS[section.status]}
            {reason ? ` (${reason})` : ""}
          </dd>
        </div>
        {section.points_total != null && (
          <div>
            <dt>Sprawdzone punkty działki</dt>
            <dd data-testid="soils-points">
              {section.points_checked ?? "—"} z {section.points_total}
            </dd>
          </div>
        )}
      </dl>
      <p className="result-preview" role="note" data-testid="soils-note">
        {section.interpretation_note}
      </p>
      {note && (
        <p className="manual-review" data-testid="soils-status-note">
          {note}
        </p>
      )}
      {partial && (
        <p className="manual-review" data-testid="soils-partial">
          Część punktów próbkowania nie została sprawdzona (usługa niedostępna) — wynik jest niepełny.
        </p>
      )}
      {section.contours.length > 0 && (
        <div
          className="result-table-scroll"
          role="region"
          aria-label="Kontury glebowe pod punktami działki (przewijana tabela)"
          // Przewijana tabela musi być dostępna z klawiatury (WCAG 2.1.1).
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="result-table" data-testid="soils-contours">
            <caption>Kontury glebowe pod punktami próbkowania działki</caption>
            <thead>
              <tr>
                <th scope="col">Kompleks</th>
                <th scope="col">Typ/podtyp</th>
                <th scope="col">Podłoże</th>
                <th scope="col">Szkieletowość</th>
                <th scope="col">Gleba organiczna</th>
                <th scope="col">Opracowanie</th>
                <th scope="col">Stan</th>
                <th scope="col">Teren zalewowy</th>
                <th scope="col">Punkty</th>
              </tr>
            </thead>
            <tbody>
              {section.contours.map((item) => (
                <tr key={item.item_id} data-testid="soils-contour">
                  <td>
                    <code>{item.complex_code ?? "—"}</code>
                  </td>
                  <td>
                    <code>{item.type_subtype ?? "—"}</code>
                  </td>
                  <td>{soilCodes(item.substrate)}</td>
                  <td>{soilCodes(item.skeleton)}</td>
                  <td>{soilCodes(item.organic_soil)}</td>
                  <td>{item.source_study ?? "—"}</td>
                  <td>{item.currency_date ?? "—"}</td>
                  <td>{yesNo(item.flooded_area)}</td>
                  <td>{item.points_hit}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {section.status !== "unknown" && (
        <p className="field-hint" data-testid="soils-not-covered">
          Poza zakresem sekcji: {soilsNotCoveredLabels(section).join("; ")}.
        </p>
      )}
      <BdotSourceLine source={section.source} testId="soils-source" label="GUGiK" />
      {section.warnings.map((warning) => (
        <p key={warning} className="field-hint">
          {warning}
        </p>
      ))}
    </section>
  );
}
