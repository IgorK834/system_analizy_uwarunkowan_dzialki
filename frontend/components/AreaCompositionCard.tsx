import { partLayerText } from "@/lib/area";
import type { AreaComposition } from "@/lib/types";

const nf = (value: number, digits = 2) =>
  value.toLocaleString("pl-PL", { minimumFractionDigits: digits, maximumFractionDigits: digits });

const KIND_LABELS: Record<AreaComposition["kind"], string> = {
  parcels: "teren z kilku działek",
  polygon: "wielokąt narysowany przez użytkownika",
};

/** Skład terenu (AU-211): działki składowe, pole sumy i nakładanie, rozbicie stref MPZP i POG na części. */
export function AreaCompositionCard({ composition }: { composition: AreaComposition | null | undefined }) {
  if (!composition) return null;
  return (
    <section className="result-section" aria-label="Skład terenu" data-testid="area-composition">
      <h3>Skład terenu</h3>
      <p>
        {composition.display_name} <small>({KIND_LABELS[composition.kind]})</small>
      </p>
      <dl className="result-summary">
        <div>
          <dt>Pole sumy (analiza)</dt>
          <dd>{nf(composition.union_area_sqm)} m²</dd>
        </div>
        <div>
          <dt>Suma pól części</dt>
          <dd>{nf(composition.parts_area_sum_sqm)} m²</dd>
        </div>
        <div>
          <dt>Nakładanie części</dt>
          <dd>{nf(composition.overlap_area_sqm)} m²</dd>
        </div>
        <div>
          <dt>Rozłączne płaty</dt>
          <dd>{composition.component_count}</dd>
        </div>
      </dl>
      <div className="result-table-scroll" role="region" aria-label="Części terenu">
        <table className="result-table">
          <caption>Części terenu i rozbicie stref planistycznych</caption>
          <thead>
            <tr>
              <th scope="col">Nr</th>
              <th scope="col">Część</th>
              <th scope="col">Pole</th>
              <th scope="col">Obwód</th>
              <th scope="col">Udział w sumie pól</th>
              <th scope="col">MPZP w części</th>
              <th scope="col">POG w części</th>
            </tr>
          </thead>
          <tbody>
            {composition.parts.map((part) => (
              <tr key={part.index}>
                <td>{part.index}</td>
                <td>{part.label}</td>
                <td>{nf(part.area_sqm)} m²</td>
                <td>{nf(part.perimeter_m)} m</td>
                <td>{nf(part.share_of_sum_pct)}%</td>
                <td>{partLayerText(part.mpzp)}</td>
                <td>{partLayerText(part.pog)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {composition.warnings.map((warning) => (
        <p className="manual-review" key={warning}>
          {warning}
        </p>
      ))}
      <p className="result-preview" role="note">
        Analiza dotyczy sumy geometrii. Rozbicie stref na części jest wyliczone z przecięć w EPSG:2180 w chwili analizy;
        „nie ustalono” nie oznacza braku stref. Limity: {composition.limits.max_parcels} działek,{" "}
        {composition.limits.max_area_ha} ha, {composition.limits.max_vertices} wierzchołków wielokąta. Klucz geometrii
        (SHA-256): <span className="mono">{composition.geometry_sha256}</span>.
      </p>
    </section>
  );
}
