import { BdotReleaseLine, BdotSourceLine } from "@/components/BdotSourceLine";
import { bdotReasonLabel, formatMeters } from "@/lib/bdot";
import { label } from "@/lib/labels";
import {
  SPECIAL_ZONES_BLOCK_STATUS_LABELS,
  SPECIAL_ZONES_STATUS_LABELS,
  cpkLayerKind,
  specialZoneDistanceText,
  specialZonesNotCoveredLabels,
  specialZonesOrUnknown,
  specialZonesStatusNote,
} from "@/lib/specialZones";
import { formatPlDate } from "@/lib/pogStatus";
import type { SpecialZonesResult } from "@/lib/types";

const TABLE_ROWS = 25;

function haText(value: number | null): string {
  return value == null ? "—" : `${value.toFixed(2).replace(".", ",")} ha`;
}

/**
 * Strefy ochronne i ograniczenia specjalne (#322): obszary Portu Polska (CPK), cmentarze (BDOT10k), uzdrowiska (rejestr
 * Ministra Zdrowia) i tereny zamknięte.
 *
 * Każda podwarstwa ma własny status i źródło. Położenie to pasmo tolerancji ±10 m, odległości są zaokrąglone do 10 m, a pola
 * ani udziału przecięcia nie ma. Uwaga interpretacyjna i lista zagadnień poza zakresem są widoczne zawsze; brak wpisu, brak
 * pokrycia i awaria źródła nie są prezentowane jako „brak ograniczenia”, a nieznana wielkość to „—”, nie 0.
 */
export function SpecialZonesCard({ value }: { value: SpecialZonesResult | null | undefined }) {
  const section = specialZonesOrUnknown(value);
  const note = specialZonesStatusNote(section.status);
  const reason = section.status === "available" ? null : bdotReasonLabel(section.reason_code);
  const { cpk, cemeteries, spa, closed_areas: closed } = section;
  const cpkItems = (cpk?.items ?? []).slice(0, TABLE_ROWS);
  const cemeteryItems = (cemeteries?.items ?? []).slice(0, TABLE_ROWS);
  const blocks = [
    { key: "cpk", block: cpk },
    { key: "cemeteries", block: cemeteries },
    { key: "spa", block: spa },
    { key: "closed_areas", block: closed },
  ] as const;

  return (
    <section className="result-section" aria-label="Strefy ochronne i ograniczenia specjalne">
      <h3>Strefy ochronne i ograniczenia specjalne</h3>
      <dl className="result-summary bdot-summary">
        <div>
          <dt>Status</dt>
          <dd data-testid="special-zones-status" data-status={section.status}>
            {SPECIAL_ZONES_STATUS_LABELS[section.status]}
            {reason ? ` (${reason})` : ""}
          </dd>
        </div>
        {blocks.map(({ key, block }) =>
          block ? (
            <div key={key}>
              <dt>{label("special_zones_block", key)}</dt>
              <dd data-testid={`special-zones-${key}-status`} data-status={block.status}>
                {SPECIAL_ZONES_BLOCK_STATUS_LABELS[block.status]}
                {block.reason_code && block.status !== "available" ? ` (${bdotReasonLabel(block.reason_code)})` : ""}
              </dd>
            </div>
          ) : null,
        )}
        {cpk?.summary && cpk.items.length > 0 && (
          <div>
            <dt>Prawo pierwokupu (CPK) w obszarze lub paśmie ±10 m</dt>
            <dd data-testid="special-zones-pre-emption">{cpk.summary.pre_emption_within_or_near ? "tak" : "nie"}</dd>
          </div>
        )}
        {cemeteries?.summary && cemeteries.items.length > 0 && (
          <>
            <div>
              <dt>Cmentarz — próg 50 m</dt>
              <dd data-testid="special-zones-cemetery-near">
                {cemeteries.summary.near_state ? label("special_zones_threshold_state", cemeteries.summary.near_state) : "—"}
              </dd>
            </div>
            <div>
              <dt>Cmentarz — próg 300 m</dt>
              <dd data-testid="special-zones-cemetery-presence">
                {cemeteries.summary.presence_state
                  ? label("special_zones_threshold_state", cemeteries.summary.presence_state)
                  : "—"}
              </dd>
            </div>
          </>
        )}
      </dl>
      <p className="result-preview" role="note" data-testid="special-zones-note">
        {section.interpretation_note}
      </p>
      {note && (
        <p className="manual-review" data-testid="special-zones-status-note">
          {note}
        </p>
      )}
      {cpk && cpk.layers_failed.length > 0 && (
        <p className="manual-review" data-testid="special-zones-cpk-issue">
          Nie wszystkie warstwy CPK odpowiedziały ({cpk.layers_failed.map((layer) => label("special_zones_cpk_kind", cpkLayerKind(layer) ?? "")).join(", ")}) — brak danych nie oznacza braku obszaru.
        </p>
      )}
      {cemeteries?.search_area_within_coverage === false && (
        <p className="manual-review" data-testid="special-zones-cemetery-issue">
          Promień wyszukiwania cmentarzy wykracza poza zasięg zaimportowanego powiatu — cmentarze poza zasięgiem nie zostały
          sprawdzone.
        </p>
      )}
      {cpkItems.length > 0 && (
        <div
          className="result-table-scroll"
          role="region"
          aria-label="Obszary Portu Polska (CPK) (przewijana tabela)"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="result-table" data-testid="special-zones-cpk-list">
            <caption>Obszary Portu Polska (CPK) w promieniu {formatMeters(cpk?.radius_m, 0)} od działki</caption>
            <thead>
              <tr>
                <th scope="col">Rodzaj</th>
                <th scope="col">Opis ze źródła</th>
                <th scope="col">Podstawa prawna</th>
                <th scope="col">Załączniki</th>
                <th scope="col">Położenie</th>
                <th scope="col">Odległość</th>
              </tr>
            </thead>
            <tbody>
              {cpkItems.map((item) => (
                <tr key={item.item_id}>
                  <td>{label("special_zones_cpk_kind", item.kind)}</td>
                  <td>{item.title ?? "—"}</td>
                  <td>{item.legal_basis ?? "—"}</td>
                  <td>{item.annex ?? "—"}</td>
                  <td>{label("special_zones_relation", item.relation)}</td>
                  <td>{specialZoneDistanceText(item.relation, item.distance_m)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {cpk && (cpk.items_truncated || cpk.items.length > TABLE_ROWS) && (
        <p className="field-hint" data-testid="special-zones-cpk-truncated">
          Pokazano {cpkItems.length} z {cpk.items.length} najbliższych obszarów.
        </p>
      )}
      {cemeteryItems.length > 0 && (
        <div
          className="result-table-scroll"
          role="region"
          aria-label="Cmentarze w promieniu (przewijana tabela)"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="result-table" data-testid="special-zones-cemetery-list">
            <caption>Cmentarze (BDOT10k) w promieniu {formatMeters(cemeteries?.radius_m, 0)} od działki</caption>
            <thead>
              <tr>
                <th scope="col">Rodzaj</th>
                <th scope="col">Położenie</th>
                <th scope="col">Odległość</th>
                <th scope="col">Próg 50 m</th>
                <th scope="col">Próg 300 m</th>
              </tr>
            </thead>
            <tbody>
              {cemeteryItems.map((item) => (
                <tr key={item.item_id}>
                  <td>{label("special_zones_cemetery_kind", item.kind)}</td>
                  <td>{label("special_zones_relation", item.relation)}</td>
                  <td>{specialZoneDistanceText(item.relation, item.distance_m)}</td>
                  <td>{label("special_zones_threshold_state", item.near_state)}</td>
                  <td>{label("special_zones_threshold_state", item.presence_state)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {cemeteries && (cemeteries.items_truncated || cemeteries.items.length > TABLE_ROWS) && (
        <p className="field-hint" data-testid="special-zones-cemetery-truncated">
          Pokazano {cemeteryItems.length} z {cemeteries.items.length} najbliższych cmentarzy.
        </p>
      )}
      {spa && spa.items.length > 0 && (
        <div
          className="result-table-scroll"
          role="region"
          aria-label="Gmina w rejestrze uzdrowisk (przewijana tabela)"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="result-table" data-testid="special-zones-spa-list">
            <caption>Gmina w rejestrze uzdrowisk (wersja rejestru {spa.register_version ?? "—"})</caption>
            <thead>
              <tr>
                <th scope="col">Rodzaj</th>
                <th scope="col">Nazwa</th>
                <th scope="col">Gmina</th>
                <th scope="col">Strefa A</th>
                <th scope="col">Strefa B</th>
                <th scope="col">Strefa C</th>
                <th scope="col">Podstawa prawna</th>
              </tr>
            </thead>
            <tbody>
              {spa.items.map((item) => (
                <tr key={`${item.kind}-${item.name}`}>
                  <td>{label("special_zones_spa_kind", item.kind)}</td>
                  <td>{item.name}</td>
                  <td>{item.commune_name ?? "—"}</td>
                  <td>{haText(item.zone_a_ha)}</td>
                  <td>{haText(item.zone_b_ha)}</td>
                  <td>{haText(item.zone_c_ha)}</td>
                  <td>{item.legal_basis ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {spa && spa.items.length > 0 && (
        <p className="manual-review" data-testid="special-zones-spa-note">
          Rejestr wskazuje gminę, a nie granice stref A, B i C — nie ustalono, czy działka leży w strefie uzdrowiskowej.
        </p>
      )}
      {section.status !== "unknown" && (
        <p className="field-hint" data-testid="special-zones-not-covered">
          Poza zakresem sekcji: {specialZonesNotCoveredLabels(section).join("; ")}.
        </p>
      )}
      {cpk?.source && <BdotSourceLine source={cpk.source} testId="special-zones-cpk-source" label="CPK (GUGiK)" />}
      {cemeteries?.source && (
        <BdotSourceLine source={cemeteries.source} testId="special-zones-cemeteries-source" label="BDOT10k" />
      )}
      <BdotReleaseLine
        release={null}
        releases={cemeteries?.releases}
        formatDate={formatPlDate}
        testId="special-zones-cemeteries-releases"
      />
      {spa?.source && <BdotSourceLine source={spa.source} testId="special-zones-spa-source" label="Rejestr uzdrowisk" />}
      {[...section.warnings, ...blocks.flatMap(({ block }) => block?.warnings ?? [])].map((warning) => (
        <p key={warning} className="field-hint">
          {warning}
        </p>
      ))}
    </section>
  );
}
