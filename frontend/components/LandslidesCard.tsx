import { BdotSourceLine } from "@/components/BdotSourceLine";
import { bdotReasonLabel, formatMeters } from "@/lib/bdot";
import { label } from "@/lib/labels";
import { LANDSLIDES_STATUS_LABELS, landslidesOrUnknown, landslidesStatusNote } from "@/lib/landslides";
import type { LandslideItem, LandslidesResult } from "@/lib/types";

const TABLE_ROWS = 25;

function overlapText(item: LandslideItem): string {
  if (item.intersection_area_sqm == null || item.intersection_pct == null) return "—";
  return `${Math.round(item.intersection_area_sqm)} m² (${item.intersection_pct.toFixed(1).replace(".", ",")}%)`;
}

/**
 * Osuwiska i ruchy masowe z SOPO10k PIG-PIB (#315): strefy aktywności i tereny zagrożone w promieniu od działki.
 *
 * Pokazuje fakty geometryczne (odległość od obrysu działki do granicy strefy, relacja, przecięcie) i klasę aktywności ze źródła.
 * Skala 1:10 000: wynik orientacyjny, nie ocena stateczności. Uwaga interpretacyjna jest widoczna zawsze; brak stref w promieniu,
 * brak opracowania gminy i awaria zapytania mają osobne komunikaty — żaden nie jest prezentowany jako „brak osuwisk”, a nieznana
 * wielkość to „—”, nie 0.
 */
export function LandslidesCard({ value }: { value: LandslidesResult | null | undefined }) {
  const section = landslidesOrUnknown(value);
  const note = landslidesStatusNote(section.status);
  const reason = section.status === "available" ? null : bdotReasonLabel(section.reason_code);
  const summary = section.summary;
  const shown = section.items.slice(0, TABLE_ROWS);

  return (
    <section className="result-section" aria-label="Osuwiska i ruchy masowe">
      <h3>Osuwiska i ruchy masowe</h3>
      <dl className="result-summary bdot-summary">
        <div>
          <dt>Status</dt>
          <dd data-testid="landslides-status" data-status={section.status}>
            {LANDSLIDES_STATUS_LABELS[section.status]}
            {reason ? ` (${reason})` : ""}
          </dd>
        </div>
        {section.radius_m != null && (
          <div>
            <dt>Promień wyszukiwania</dt>
            <dd data-testid="landslides-radius">{formatMeters(section.radius_m, 0)}</dd>
          </div>
        )}
        {section.status === "available" && summary && (
          <>
            <div>
              <dt>Obiekty w promieniu</dt>
              <dd data-testid="landslides-count">{summary.count}</dd>
            </div>
            <div>
              <dt>Najbliższa strefa</dt>
              <dd data-testid="landslides-nearest">{formatMeters(summary.nearest_distance_m, 1)}</dd>
            </div>
            <div>
              <dt>Najbliższa strefa aktywna</dt>
              <dd data-testid="landslides-nearest-active">{formatMeters(summary.nearest_active_distance_m, 1)}</dd>
            </div>
            <div>
              <dt>Wg klasy aktywności</dt>
              <dd data-testid="landslides-classes">
                {label("landslide_activity", "continuous")}: {summary.continuous_count};{" "}
                {label("landslide_activity", "periodic")}: {summary.periodic_count};{" "}
                {label("landslide_activity", "inactive")}: {summary.inactive_count}; tereny zagrożone:{" "}
                {summary.threatened_area_count}
              </dd>
            </div>
            <div>
              <dt>Przecinają lub stykają się z działką</dt>
              <dd data-testid="landslides-intersecting">{summary.intersecting_count}</dd>
            </div>
          </>
        )}
      </dl>
      <p className="result-preview" role="note" data-testid="landslides-note">
        {section.interpretation_note}
      </p>
      {note && (
        <p className="manual-review" data-testid="landslides-status-note">
          {note}
        </p>
      )}
      {section.status === "available" && section.parcel_in_register === false && (
        <p className="manual-review" data-testid="landslides-commune-not-listed">
          Gmina działki nie występuje na liście opracowań SOPO; strefy w promieniu są faktem ze źródła, ale pokrycie
          opracowaniem jest niepotwierdzone.
        </p>
      )}
      {section.parcel_in_register === true && section.search_area_within_coverage === false && (
        <p className="manual-review" data-testid="landslides-partial-coverage">
          Promień wyszukiwania wykracza poza gminy objęte opracowaniem SOPO — wynik dotyczy wyłącznie pokrytej części
          otoczenia.
        </p>
      )}
      {shown.length > 0 && (
        <div
          className="result-table-scroll"
          role="region"
          aria-label="Najbliższe strefy osuwisk (przewijana tabela)"
          // Przewijana tabela musi być dostępna z klawiatury (WCAG 2.1.1).
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="result-table" data-testid="landslides-list">
            <caption>Najbliższe strefy osuwisk (do {formatMeters(section.radius_m, 0)} od działki)</caption>
            <thead>
              <tr>
                <th scope="col">Nr w SOPO</th>
                <th scope="col">Rodzaj</th>
                <th scope="col">Aktywność</th>
                <th scope="col">Odległość</th>
                <th scope="col">Położenie</th>
                <th scope="col">Przecięcie</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((item) => (
                <tr key={`${item.kind}-${item.item_id}`}>
                  <td>
                    <code>{item.landslide_id ?? item.item_id}</code>
                  </td>
                  <td>{label("landslide_kind", item.kind)}</td>
                  <td>{item.activity_class ? label("landslide_activity", item.activity_class) : "—"}</td>
                  <td>{formatMeters(item.distance_m, 1)}</td>
                  <td>{label("landslide_relation", item.relation)}</td>
                  <td>{overlapText(item)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {(section.items_truncated || section.items.length > TABLE_ROWS) && (
        <p className="field-hint" data-testid="landslides-truncated">
          Pokazano {shown.length} z {section.items.length} najbliższych obiektów.
        </p>
      )}
      {section.communes.length > 0 && (
        <p className="field-hint" data-testid="landslides-communes">
          Opracowanie SOPO:{" "}
          {section.communes
            .map(
              (c) =>
                `${c.name ?? c.teryt} (do ${c.completion_year ?? "nieznany rok"}, aktualność terenowa ${c.field_currency ?? "—"})`,
            )
            .join("; ")}
          .
        </p>
      )}
      <BdotSourceLine source={section.source} testId="landslides-source" label="SOPO" />
      {section.warnings.map((warning) => (
        <p key={warning} className="field-hint">
          {warning}
        </p>
      ))}
    </section>
  );
}
