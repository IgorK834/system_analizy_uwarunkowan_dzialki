import { BdotSourceLine } from "@/components/BdotSourceLine";
import { bdotReasonLabel, formatMeters } from "@/lib/bdot";
import { label } from "@/lib/labels";
import {
  NUISANCES_BLOCK_STATUS_LABELS,
  NUISANCES_STATUS_LABELS,
  asbestosDistanceText,
  nuisancesNotCoveredLabels,
  nuisancesOrUnknown,
  nuisancesStatusNote,
} from "@/lib/nuisances";
import type { NuisancesResult } from "@/lib/types";

const TABLE_ROWS = 25;

function dash(value: string | number | null | undefined): string {
  return value == null || value === "" ? "—" : String(value);
}

/**
 * Zagrożenia i uciążliwości (#319): hałas i jakość powietrza (odnotowane z „Dodatkowych uwarunkowań”), azbest z Bazy Azbestowej
 * oraz trzy podsekcje bez potwierdzonego kontraktu (obiekty uciążliwe, osiadanie terenu, stagnacja wody).
 *
 * Każda podsekcja ma własny status i źródło. Uwaga interpretacyjna i lista zagadnień poza zakresem są widoczne zawsze; brak
 * wpisu, brak pokrycia i awaria źródła nie są prezentowane jako „brak zagrożenia”, a nieznana wielkość to „—”, nie 0.
 */
export function NuisancesCard({ value }: { value: NuisancesResult | null | undefined }) {
  const section = nuisancesOrUnknown(value);
  const note = nuisancesStatusNote(section.status);
  const reason = section.status === "available" ? null : bdotReasonLabel(section.reason_code);
  const { noise, air_quality: air, asbestos } = section;
  const items = (asbestos?.items ?? []).slice(0, TABLE_ROWS);
  const blocks = [
    { key: "noise", block: noise },
    { key: "air_quality", block: air },
    { key: "asbestos", block: asbestos },
    { key: "nuisance_objects", block: section.nuisance_objects },
    { key: "subsidence", block: section.subsidence },
    { key: "water_stagnation", block: section.water_stagnation },
  ] as const;

  return (
    <section className="result-section" aria-label="Zagrożenia i uciążliwości">
      <h3>Zagrożenia i uciążliwości</h3>
      <dl className="result-summary bdot-summary">
        <div>
          <dt>Status</dt>
          <dd data-testid="nuisances-status" data-status={section.status}>
            {NUISANCES_STATUS_LABELS[section.status]}
            {reason ? ` (${reason})` : ""}
          </dd>
        </div>
        {blocks.map(({ key, block }) =>
          block ? (
            <div key={key}>
              <dt>{label("nuisances_block", key)}</dt>
              <dd data-testid={`nuisances-${key}-status`} data-status={block.status}>
                {NUISANCES_BLOCK_STATUS_LABELS[block.status]}
                {block.reason_code && block.status !== "available" ? ` (${bdotReasonLabel(block.reason_code)})` : ""}
              </dd>
            </div>
          ) : null,
        )}
        {noise?.status === "available" && (
          <div>
            <dt>Hałas — najwyższa klasa Lden / Lnight</dt>
            <dd data-testid="nuisances-noise-class">
              {dash(noise.strongest_lden_class)} / {dash(noise.strongest_lnight_class)}
            </dd>
          </div>
        )}
        {air?.nearest_station && (
          <div>
            <dt>Najbliższa stacja jakości powietrza</dt>
            <dd data-testid="nuisances-air-station">
              {air.nearest_station}
              {air.nearest_station_distance_km != null
                ? `, ${air.nearest_station_distance_km.toFixed(1).replace(".", ",")} km`
                : ""}
              {air.index_category ? `, indeks: ${air.index_category}` : ""}
            </dd>
          </div>
        )}
        {asbestos?.summary && asbestos.items.length > 0 && (
          <div>
            <dt>Azbest — wpisy na działce / w promieniu</dt>
            <dd data-testid="nuisances-asbestos-count">
              {asbestos.summary.on_parcel_count} / {asbestos.summary.count}
            </dd>
          </div>
        )}
      </dl>
      <p className="result-preview" role="note" data-testid="nuisances-note">
        {section.interpretation_note}
      </p>
      {note && (
        <p className="manual-review" data-testid="nuisances-status-note">
          {note}
        </p>
      )}
      {asbestos && asbestos.layers_failed.length > 0 && (
        <p className="manual-review" data-testid="nuisances-asbestos-issue">
          Nie wszystkie warstwy Bazy Azbestowej odpowiedziały — brak danych nie oznacza braku azbestu.
        </p>
      )}
      {items.length > 0 && (
        <div
          className="result-table-scroll"
          role="region"
          aria-label="Wpisy Bazy Azbestowej (przewijana tabela)"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="result-table" data-testid="nuisances-asbestos-list">
            <caption>Wpisy Bazy Azbestowej w promieniu {formatMeters(asbestos?.radius_m, 0)} od działki</caption>
            <thead>
              <tr>
                <th scope="col">Rodzaj</th>
                <th scope="col">Położenie</th>
                <th scope="col">Odległość</th>
                <th scope="col">Stopień pilności</th>
                <th scope="col">Planowany rok usunięcia</th>
                <th scope="col">Rok unieszkodliwienia</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.item_id}>
                  <td>{label("nuisances_asbestos_kind", item.kind)}</td>
                  <td>{label("nuisances_relation", item.relation)}</td>
                  <td>{asbestosDistanceText(item.relation, item.distance_m)}</td>
                  <td>{item.urgency_degree != null ? `${item.urgency_degree}${item.urgency_label ? ` — ${item.urgency_label}` : ""}` : "—"}</td>
                  <td>{dash(item.planned_removal_year)}</td>
                  <td>{dash(item.removal_year)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {asbestos && (asbestos.items_truncated || asbestos.items.length > TABLE_ROWS) && (
        <p className="field-hint" data-testid="nuisances-asbestos-truncated">
          Pokazano {items.length} z {asbestos.items.length} najbliższych wpisów.
        </p>
      )}
      {section.status !== "unknown" && (
        <p className="field-hint" data-testid="nuisances-not-covered">
          Poza zakresem sekcji: {nuisancesNotCoveredLabels(section).join("; ")}.
        </p>
      )}
      {asbestos?.source && <BdotSourceLine source={asbestos.source} testId="nuisances-asbestos-source" label="Baza Azbestowa" />}
      {[...section.warnings, ...blocks.flatMap(({ block }) => block?.warnings ?? [])].map((warning) => (
        <p key={warning} className="field-hint">
          {warning}
        </p>
      ))}
    </section>
  );
}
