import { BdotReleaseLine, BdotSourceLine } from "@/components/BdotSourceLine";
import {
  bdotReasonLabel,
  bdotStatusLabel,
  formatMeters,
  powerLinesOrUnknown,
  powerLinesStatusNote,
} from "@/lib/bdot";
import { label } from "@/lib/labels";
import { formatPlDate } from "@/lib/pogStatus";
import type { NearestSubstation, PowerLineItem, PowerLinesResult } from "@/lib/types";

const TABLE_ROWS = 25;

function stripText(item: PowerLineItem): string {
  if (item.indicative_strip_half_width_m == null) return "nieustalony";
  const half = formatMeters(item.indicative_strip_half_width_m, 1);
  return `±${half} od osi; ${item.within_indicative_strip ? "działka w pasie" : "działka poza pasem"}`;
}

/**
 * Najbliższa podstacja (#313): odległość zaokrąglona do 10 m z tolerancją, nigdy „brak podstacji” przy braku danych.
 * Zapis sprzed #313 (pole nieobecne) nie pokazuje bloku, żeby nie sugerować sprawdzenia, którego nie było.
 */
function SubstationBlock({ value }: { value: NearestSubstation | null | undefined }) {
  if (!value) return null;
  const reason = value.status === "available" ? null : bdotReasonLabel(value.reason_code);
  return (
    <div data-testid="power-lines-substation" data-status={value.status}>
      <dl className="result-summary bdot-summary">
        <div>
          <dt>Najbliższa podstacja</dt>
          <dd data-testid="power-lines-substation-distance">
            {value.status === "available" && value.distance_m != null
              ? `${formatMeters(value.distance_m, 0)} (±${formatMeters(value.tolerance_m, 0)}; ${
                  value.geometry_kind === "point" ? "punkt" : "obszar"
                } w BDOT10k)`
              : `${bdotStatusLabel(value.status)}${reason ? ` (${reason})` : ""}`}
          </dd>
        </div>
      </dl>
      <p className="field-hint" data-testid="power-lines-substation-note">
        {value.interpretation_note}
      </p>
      {value.search_area_within_coverage === false && (
        <p className="manual-review" data-testid="power-lines-substation-partial">
          Promień szukania podstacji wykracza poza zasięg zaimportowanego powiatu — bliższa podstacja mogła zostać
          pominięta.
        </p>
      )}
      {value.warnings.map((warning) => (
        <p key={warning} className="field-hint">
          {warning}
        </p>
      ))}
      <BdotReleaseLine
        release={null}
        releases={value.releases}
        formatDate={formatPlDate}
        testId="power-lines-substation-releases"
      />
    </div>
  );
}

/**
 * Linie energetyczne z lokalnego wydania BDOT10k (#391): najbliższe istniejące linie w promieniu od działki.
 *
 * Pokazuje fakty geometryczne (odległość od poligonu działki do osi linii, relację) i klasę napięcia ze źródła. To nie jest
 * ocena stref ochronnych ani uzgodnienie z operatorem sieci: uwaga interpretacyjna jest widoczna zawsze, a orientacyjny pas
 * ma własne zastrzeżenie. Brak linii w promieniu, brak pokrycia i awaria zapytania mają osobne komunikaty — żaden nie jest
 * prezentowany jako „brak linii”, a nieznana wielkość to „—”, nie 0.
 */
export function PowerLinesCard({ value }: { value: PowerLinesResult | null | undefined }) {
  const section = powerLinesOrUnknown(value);
  const note = powerLinesStatusNote(section.status);
  const reason = section.status === "available" ? null : bdotReasonLabel(section.reason_code);
  const summary = section.summary;
  const shown = section.lines.slice(0, TABLE_ROWS);

  return (
    <section className="result-section" aria-label="Linie energetyczne">
      <h3>Linie energetyczne</h3>
      <dl className="result-summary bdot-summary">
        <div>
          <dt>Status</dt>
          <dd data-testid="power-lines-status" data-status={section.status}>
            {bdotStatusLabel(section.status)}
            {reason ? ` (${reason})` : ""}
          </dd>
        </div>
        {section.radius_m != null && (
          <div>
            <dt>Promień wyszukiwania</dt>
            <dd data-testid="power-lines-radius">{formatMeters(section.radius_m, 0)}</dd>
          </div>
        )}
        {section.status === "available" && summary && (
          <>
            <div>
              <dt>Linie w promieniu</dt>
              <dd data-testid="power-lines-count">{summary.count}</dd>
            </div>
            <div>
              <dt>Najbliższa linia</dt>
              <dd data-testid="power-lines-nearest">{formatMeters(summary.nearest_distance_m)}</dd>
            </div>
            <div>
              <dt>Wg klasy napięcia</dt>
              <dd data-testid="power-lines-classes">
                {label("power_line_class", "medium")}: {summary.medium_count}; {label("power_line_class", "high")}:{" "}
                {summary.high_count}; {label("power_line_class", "extra_high")}: {summary.extra_high_count}
                {summary.unknown_class_count > 0
                  ? `; ${label("power_line_class", "unknown")}: ${summary.unknown_class_count}`
                  : ""}
              </dd>
            </div>
            <div>
              <dt>Przecinają lub stykają się z działką</dt>
              <dd data-testid="power-lines-intersecting">{summary.intersecting_count}</dd>
            </div>
            <div>
              <dt>Orientacyjny pas obejmuje działkę</dt>
              <dd data-testid="power-lines-in-strip">
                {summary.within_indicative_strip_count} ({section.strip_disclaimer})
              </dd>
            </div>
          </>
        )}
      </dl>
      <p className="result-preview" role="note" data-testid="power-lines-note">
        {section.interpretation_note}
      </p>
      {note && (
        <p className="manual-review" data-testid="power-lines-status-note">
          {note}
        </p>
      )}
      {section.search_area_within_coverage === false && (
        <p className="manual-review" data-testid="power-lines-partial-coverage">
          Promień wyszukiwania wykracza poza zasięg zaimportowanego powiatu — wynik dotyczy wyłącznie pokrytej części
          otoczenia.
        </p>
      )}
      {shown.length > 0 && (
        <div
          className="result-table-scroll"
          role="region"
          aria-label="Najbliższe linie energetyczne (przewijana tabela)"
          // Przewijana tabela musi być dostępna z klawiatury (WCAG 2.1.1).
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="result-table" data-testid="power-lines-list">
            <caption>Najbliższe linie energetyczne (do {formatMeters(section.radius_m, 0)} od działki)</caption>
            <thead>
              <tr>
                <th scope="col">Linia</th>
                <th scope="col">Odległość</th>
                <th scope="col">Położenie</th>
                <th scope="col">Klasa napięcia</th>
                <th scope="col">Długość w promieniu</th>
                <th scope="col">Orientacyjny pas</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((item) => (
                <tr key={item.line_id}>
                  <td>
                    <code>{item.line_id.slice(0, 8)}…</code>
                  </td>
                  <td>{formatMeters(item.distance_m)}</td>
                  <td>{label("power_line_relation", item.relation)}</td>
                  <td>{label("power_line_class", item.voltage_class)}</td>
                  <td>{formatMeters(item.length_in_radius_m, 1)}</td>
                  <td>{stripText(item)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <SubstationBlock value={section.nearest_substation} />
      {shown.length > 0 && (
        <p className="field-hint" data-testid="power-lines-strip-hint">
          Orientacyjny pas to półszerokość zależna od klasy napięcia, mierzona od osi linii ({section.strip_disclaimer}).
          BDOT10k nie podaje napięcia znamionowego ani rodzaju linii (napowietrzna/kablowa).
        </p>
      )}
      {(section.lines_truncated || section.lines.length > TABLE_ROWS) && (
        <p className="field-hint" data-testid="power-lines-truncated">
          Pokazano {shown.length} z {section.lines.length} najbliższych linii; pełna lista jest w pakiecie audytowym.
        </p>
      )}
      <BdotReleaseLine release={section.release} releases={section.releases} formatDate={formatPlDate} testId="power-lines-release" />
      <BdotSourceLine source={section.source} testId="power-lines-source" label="BDOT10k" />
      {section.warnings.map((warning) => (
        <p key={warning} className="field-hint">
          {warning}
        </p>
      ))}
    </section>
  );
}
