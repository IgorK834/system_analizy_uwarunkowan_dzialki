import { BoundaryPointsTable } from "@/components/BoundaryPointsTable";
import { CollapsibleSection } from "@/components/CollapsibleSection";
import type { AnalyzeResponse } from "@/lib/types";

/** Wymiar z brakiem wartości jako „—” (null/brak ≠ 0): geometria zdegenerowana albo odpowiedź sprzed AU-210. */
function formatMetric(value: number | null | undefined, unit: string, digits = 2): string {
  if (value == null) return "—";
  const text = value.toLocaleString("pl-PL", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return unit ? `${text} ${unit}` : text;
}

/** Geometria i wymiary działki: sekcja zwijana (dane techniczne), domyślnie zwinięta. */
export function GeometrySection({ result }: { result: AnalyzeResponse }) {
  const parcel = result.parcel;
  return (
    <CollapsibleSection title="Geometria" testId="section-geometry">
      <section className="result-section result-section-flat" aria-label="Geometria działki">
        {!parcel && <p className="section-empty">Nie udało się ustalić geometrii działki.</p>}
        <dl className="result-summary">
          <div>
            <dt>ID analizy</dt>
            <dd>{result.analysis_id ?? "—"}</dd>
          </div>
        </dl>
        {parcel && (
          <dl className="result-summary">
            <div>
              <dt>Powierzchnia</dt>
              <dd>{parcel.metrics.area_sqm.toLocaleString("pl-PL")} m²</dd>
            </div>
            <div>
              <dt>Powierzchnia (ha)</dt>
              <dd>{parcel.metrics.area_ha.toLocaleString("pl-PL")} ha</dd>
            </div>
            <div>
              <dt>Obwód</dt>
              <dd>{parcel.metrics.perimeter_m.toLocaleString("pl-PL")} m</dd>
            </div>
            <div>
              <dt>Długość (dłuższy bok prostokąta obrysu)</dt>
              <dd data-testid="metric-length">{formatMetric(parcel.metrics.length_m, "m")}</dd>
            </div>
            <div>
              <dt>Szerokość (krótszy bok prostokąta obrysu)</dt>
              <dd data-testid="metric-width">{formatMetric(parcel.metrics.width_m, "m")}</dd>
            </div>
            <div>
              <dt title="4·π·P / O², gdzie P to pole, a O obwód w EPSG:2180; 1 ma koło">Współczynnik kształtu (4·π·P / O²)</dt>
              <dd data-testid="metric-shape-factor">{formatMetric(parcel.metrics.shape_factor, "", 3)}</dd>
            </div>
            <div>
              <dt>Geometria naprawiana</dt>
              <dd>{parcel.metrics.geometry_repaired ? "Tak" : "Nie"}</dd>
            </div>
          </dl>
        )}
        {parcel && <BoundaryPointsTable table={parcel.boundary} />}
        {result.buildable_area_sqm != null && (
          <p className="result-preview">
            Szacowana powierzchnia zabudowy (przybliżenie techniczne):{" "}
            {result.buildable_area_sqm.toLocaleString("pl-PL")} m²
          </p>
        )}
      </section>
    </CollapsibleSection>
  );
}
