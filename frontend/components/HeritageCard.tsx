import { BdotSourceLine } from "@/components/BdotSourceLine";
import { formatMeters } from "@/lib/bdot";
import {
  heritageOrUnknown,
  heritageReasonLabel,
  heritageStatusLabel,
  heritageStatusNote,
} from "@/lib/heritage";
import { label } from "@/lib/labels";
import { formatPlDate } from "@/lib/pogStatus";
import type { HeritageResult } from "@/lib/types";

const TABLE_ROWS = 25;

function formatShare(value: number | null): string {
  return value == null ? "—" : `${(value * 100).toFixed(1).replace(".", ",")}%`;
}

/**
 * Zabytki i ochrona archeologiczna z rejestrów NID (#314): Pomniki Historii i UNESCO z geometrii (WFS) oraz rejestr zabytków
 * nieruchomych i archeologicznych sprawdzony punktowo (WMS, bez geometrii).
 *
 * Uwaga interpretacyjna jest widoczna zawsze. Brak wyniku, awaria rejestru i zapis sprzed sekcji mają osobne komunikaty —
 * żaden nie jest „brakiem zabytków”, a nieznana odległość obiektu bez geometrii to „—”, nie 0.
 */
export function HeritageCard({ value }: { value: HeritageResult | null | undefined }) {
  const section = heritageOrUnknown(value);
  const note = heritageStatusNote(section.status);
  const reason = section.status === "available" ? null : heritageReasonLabel(section.reason_code);
  const summary = section.summary;
  const shown = section.objects.slice(0, TABLE_ROWS);
  const unchecked = section.registers.filter((check) => check.status === "unavailable");

  return (
    <section className="result-section" aria-label="Zabytki i ochrona archeologiczna">
      <h3>Zabytki i ochrona archeologiczna</h3>
      <dl className="result-summary bdot-summary">
        <div>
          <dt>Status</dt>
          <dd data-testid="heritage-status" data-status={section.status}>
            {heritageStatusLabel(section.status)}
            {reason ? ` (${reason})` : ""}
          </dd>
        </div>
        {section.radius_m != null && (
          <div>
            <dt>Promień wyszukiwania</dt>
            <dd data-testid="heritage-radius">{formatMeters(section.radius_m, 0)}</dd>
          </div>
        )}
        {(section.status === "available" || section.status === "no_match") && summary && (
          <>
            <div>
              <dt>Obiekty w promieniu</dt>
              <dd data-testid="heritage-count">{summary.count}</dd>
            </div>
            <div>
              <dt>Wg rejestru</dt>
              <dd data-testid="heritage-registers-count">
                {label("heritage_register", "monuments_of_history")}: {summary.monuments_of_history_count};{" "}
                {label("heritage_register", "world_heritage")}: {summary.world_heritage_count};{" "}
                {label("heritage_register", "immovable_register")}: {summary.immovable_register_count};{" "}
                {label("heritage_register", "archaeological_register")}: {summary.archaeological_register_count}
              </dd>
            </div>
            <div>
              <dt>Przecinają, stykają się lub leżą pod punktem działki</dt>
              <dd data-testid="heritage-in-contact">{summary.in_contact_count}</dd>
            </div>
            <div>
              <dt>Najbliższy obiekt z geometrią</dt>
              <dd data-testid="heritage-nearest">{formatMeters(summary.nearest_distance_m)}</dd>
            </div>
          </>
        )}
      </dl>
      <p className="result-preview" role="note" data-testid="heritage-note">
        {section.interpretation_note}
      </p>
      {note && (
        <p className="manual-review" data-testid="heritage-status-note">
          {note}
        </p>
      )}
      {unchecked.length > 0 && section.status !== "unavailable" && (
        <p className="manual-review" data-testid="heritage-unchecked">
          Nie sprawdzono: {unchecked.map((check) => label("heritage_register", check.register_id)).join(", ")} (usługa
          niedostępna) — wynik jest niepełny.
        </p>
      )}
      {shown.length > 0 && (
        <div
          className="result-table-scroll"
          role="region"
          aria-label="Obiekty zabytkowe (przewijana tabela)"
          // Przewijana tabela musi być dostępna z klawiatury (WCAG 2.1.1).
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="result-table" data-testid="heritage-list">
            <caption>Obiekty zabytkowe w rejestrach NID</caption>
            <thead>
              <tr>
                <th scope="col">Rejestr</th>
                <th scope="col">Nazwa</th>
                <th scope="col">Położenie</th>
                <th scope="col">Odległość</th>
                <th scope="col">Udział działki</th>
                <th scope="col">Ochrona</th>
                <th scope="col">Data wpisu</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((item) => (
                <tr key={`${item.register_id}:${item.feature_id}`}>
                  <td>{label("heritage_register", item.register_id)}</td>
                  <td>{item.name ?? "—"}</td>
                  <td>{label("heritage_relation", item.relation)}</td>
                  <td>{formatMeters(item.distance_m)}</td>
                  <td>{formatShare(item.overlap_share)}</td>
                  <td>{item.protection_class ? label("heritage_protection_class", item.protection_class) : "—"}</td>
                  <td>{item.legal_foundation_date ? (formatPlDate(item.legal_foundation_date) ?? "—") : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {(section.objects_truncated || section.objects.length > TABLE_ROWS) && (
        <p className="field-hint" data-testid="heritage-truncated">
          Pokazano {shown.length} z {section.objects.length} obiektów; pełna lista jest w pakiecie audytowym.
        </p>
      )}
      {section.registers.length > 0 && (
        <ul className="field-hint" data-testid="heritage-register-checks">
          {section.registers.map((check) => (
            <li key={check.register_id}>
              {label("heritage_register", check.register_id)} — {label("heritage_method", check.method)}:{" "}
              {label("heritage_check_status", check.status)}
              {check.reason_code ? ` (${heritageReasonLabel(check.reason_code)})` : ""}
            </li>
          ))}
        </ul>
      )}
      {section.status !== "unknown" && (
        <p className="field-hint" data-testid="heritage-probe-note">
          {section.probe_note}
        </p>
      )}
      {section.status !== "unknown" && (
        <>
          <BdotSourceLine source={section.source} testId="heritage-source" label="NID (WFS)" />
          <BdotSourceLine source={section.probe_source} testId="heritage-probe-source" label="NID (WMS)" />
        </>
      )}
      {section.warnings.map((warning) => (
        <p key={warning} className="field-hint">
          {warning}
        </p>
      ))}
    </section>
  );
}
