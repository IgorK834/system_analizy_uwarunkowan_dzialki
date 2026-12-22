import { BdotSourceLine } from "@/components/BdotSourceLine";
import { bdotReasonLabel, formatMeters } from "@/lib/bdot";
import {
  GEOLOGY_STATUS_LABELS,
  geologyNotCoveredLabels,
  geologyOrUnknown,
  geologyStatusNote,
} from "@/lib/geology";
import { label } from "@/lib/labels";
import type { GeologyConditionItem, GeologyResult } from "@/lib/types";

const TABLE_ROWS = 25;

function pct(value: number | null | undefined): string {
  return value == null ? "—" : `${value.toFixed(1).replace(".", ",")}%`;
}

function overlapText(item: GeologyConditionItem): string {
  return `${Math.round(item.overlap_area_sqm)} m² (${pct(item.overlap_pct)})`;
}

function studyText(item: GeologyConditionItem): string {
  const parts = [item.scale, item.sheet_name ? `arkusz ${item.sheet_name}` : null, item.year ? String(item.year) : null];
  return parts.filter(Boolean).join(", ") || "—";
}

function depthText(value: number | null): string {
  return value == null ? "—" : `${value.toFixed(1).replace(".", ",")} m`;
}

function livenessText(value: boolean | null): string {
  return value == null ? "—" : value ? "tak" : "nie";
}

/**
 * Geologia i wody podziemne z PIG-PIB (#320): warunki budowlane pod działką (mapa geologiczno-inżynierska 1:300 000) oraz
 * obiekty hydrogeologiczne CBDH i otwory CBDG w promieniu.
 *
 * Skala 1:300 000: wskazówka regionalna, nie opis gruntu działki. Uwaga interpretacyjna i lista zagadnień poza zakresem (m.in.
 * głębokość zwierciadła wody) są widoczne zawsze; brak poligonu, brak obiektów i awaria zapytania mają osobne komunikaty — żaden
 * nie jest prezentowany jako „dobre warunki” albo „brak wody”, a nieznana wielkość to „—”, nie 0.
 */
export function GeologyCard({ value }: { value: GeologyResult | null | undefined }) {
  const section = geologyOrUnknown(value);
  const note = geologyStatusNote(section.status);
  const reason = section.status === "available" ? null : bdotReasonLabel(section.reason_code);
  const conditions = section.conditions;
  const objects = section.objects;
  const summary = objects?.summary ?? null;
  const shownObjects = (objects?.items ?? []).slice(0, TABLE_ROWS);
  const conditionsIssue =
    conditions && conditions.status !== "available"
      ? conditions.status === "no_coverage"
        ? "Warunki budowlane: działka poza wydzieleniami mapy 1:300 000 — brak danych nie oznacza dobrych warunków gruntowych."
        : "Warunków budowlanych (mapa 1:300 000) nie udało się sprawdzić — brak danych nie oznacza dobrych warunków."
      : null;
  const objectsIssue =
    objects?.status === "unavailable"
      ? "Obiektów hydrogeologicznych i otworów w promieniu nie udało się sprawdzić — brak danych nie oznacza braku wody."
      : null;

  return (
    <section className="result-section" aria-label="Geologia i wody podziemne">
      <h3>Geologia i wody podziemne</h3>
      <dl className="result-summary bdot-summary">
        <div>
          <dt>Status</dt>
          <dd data-testid="geology-status" data-status={section.status}>
            {GEOLOGY_STATUS_LABELS[section.status]}
            {reason ? ` (${reason})` : ""}
          </dd>
        </div>
        {section.radius_m != null && (
          <div>
            <dt>Promień wyszukiwania obiektów</dt>
            <dd data-testid="geology-radius">{formatMeters(section.radius_m, 0)}</dd>
          </div>
        )}
        {conditions?.status === "available" && (
          <div>
            <dt>Pokrycie działki mapą 1:300 000</dt>
            <dd data-testid="geology-coverage">{pct(conditions.covered_pct)}</dd>
          </div>
        )}
        {summary && objects?.status !== "unavailable" && (
          <>
            <div>
              <dt>Obiekty hydrogeologiczne (CBDH) / otwory (CBDG)</dt>
              <dd data-testid="geology-counts">
                {summary.hydro_count} / {summary.borehole_count}
              </dd>
            </div>
            <div>
              <dt>Najbliższy obiekt hydrogeologiczny</dt>
              <dd data-testid="geology-nearest-hydro">{formatMeters(summary.nearest_hydro_distance_m, 1)}</dd>
            </div>
            <div>
              <dt>Najbliższy otwór wiertniczy</dt>
              <dd data-testid="geology-nearest-borehole">{formatMeters(summary.nearest_borehole_distance_m, 1)}</dd>
            </div>
            <div>
              <dt>Największa głębokość obiektu (nie zwierciadła wody)</dt>
              <dd data-testid="geology-deepest">{depthText(summary.deepest_m)}</dd>
            </div>
          </>
        )}
      </dl>
      <p className="result-preview" role="note" data-testid="geology-note">
        {section.interpretation_note}
      </p>
      {note && (
        <p className="manual-review" data-testid="geology-status-note">
          {note}
        </p>
      )}
      {section.status === "available" && conditionsIssue && (
        <p className="manual-review" data-testid="geology-conditions-issue">
          {conditionsIssue}
        </p>
      )}
      {section.status === "available" && objectsIssue && (
        <p className="manual-review" data-testid="geology-objects-issue">
          {objectsIssue}
        </p>
      )}
      {conditions && conditions.items.length > 0 && (
        <div
          className="result-table-scroll"
          role="region"
          aria-label="Warunki budowlane pod działką (przewijana tabela)"
          // Przewijana tabela musi być dostępna z klawiatury (WCAG 2.1.1).
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="result-table" data-testid="geology-conditions">
            <caption>Warunki budowlane pod działką (mapa geologiczno-inżynierska {conditions.scale})</caption>
            <thead>
              <tr>
                <th scope="col">Seria</th>
                <th scope="col">Obszar</th>
                <th scope="col">Warunki budowlane</th>
                <th scope="col">Przecięcie</th>
                <th scope="col">Opracowanie</th>
              </tr>
            </thead>
            <tbody>
              {conditions.items.map((item) => (
                <tr key={item.item_id}>
                  <td>
                    <code>{item.series ?? "—"}</code>
                  </td>
                  <td>{item.area_description ?? "—"}</td>
                  <td>{item.conditions ?? "—"}</td>
                  <td>{overlapText(item)}</td>
                  <td>{studyText(item)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {shownObjects.length > 0 && (
        <div
          className="result-table-scroll"
          role="region"
          aria-label="Najbliższe obiekty hydrogeologiczne i otwory (przewijana tabela)"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <table className="result-table" data-testid="geology-list">
            <caption>Najbliższe obiekty (do {formatMeters(section.radius_m, 0)} od działki)</caption>
            <thead>
              <tr>
                <th scope="col">Rodzaj</th>
                <th scope="col">Nazwa</th>
                <th scope="col">Odległość</th>
                <th scope="col">Głębokość</th>
                <th scope="col">Przeznaczenie</th>
                <th scope="col">Stratygrafia</th>
                <th scope="col">Rok</th>
                <th scope="col">Zlikwidowany</th>
              </tr>
            </thead>
            <tbody>
              {shownObjects.map((item) => (
                <tr key={`${item.kind}-${item.item_id}`}>
                  <td>{label("geology_object_kind", item.kind)}</td>
                  <td>{item.name ?? "—"}</td>
                  <td>{formatMeters(item.distance_m, 1)}</td>
                  <td>{depthText(item.depth_m)}</td>
                  <td>{item.purpose ?? "—"}</td>
                  <td>{item.stratigraphy ?? "—"}</td>
                  <td>{item.year ?? "—"}</td>
                  <td>{livenessText(item.liquidated)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {objects && (objects.items_truncated || objects.items.length > TABLE_ROWS) && (
        <p className="field-hint" data-testid="geology-truncated">
          Pokazano {shownObjects.length} z {objects.items.length} najbliższych obiektów.
        </p>
      )}
      {section.status !== "unknown" && (
        <p className="field-hint" data-testid="geology-not-covered">
          Poza zakresem sekcji: {geologyNotCoveredLabels(section).join("; ")}.
        </p>
      )}
      <BdotSourceLine source={section.source} testId="geology-source" label="PIG-PIB" />
      {section.warnings.map((warning) => (
        <p key={warning} className="field-hint">
          {warning}
        </p>
      ))}
    </section>
  );
}
