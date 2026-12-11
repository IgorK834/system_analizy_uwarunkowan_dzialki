"use client";

import { useState } from "react";

import type { BoundaryPointsTable as BoundaryPointsData } from "@/lib/types";
import { label as codeLabel } from "@/lib/labels";

/** Liczba wierzchołków widocznych bez rozwijania — obrys z ULDK bywa bardzo długi. */
export const BOUNDARY_PREVIEW_ROWS = 12;

const STATE_LABELS: Record<BoundaryPointsData["geometry_state"], string> = {
  valid: "geometria poprawna (OGC)",
  repaired: "geometria naprawiona przed obliczeniami — wymaga weryfikacji",
};

const nf = (value: number, digits: number) =>
  value.toLocaleString("pl-PL", { minimumFractionDigits: digits, maximumFractionDigits: digits });

function ringLabel(ring: number): string {
  return ring === 0 ? "zewn." : `otwór ${ring}`;
}

/** Tabela wierzchołków obrysu (AU-210): numer, współrzędne EPSG:2180 i WGS84, długość odcinka, źródło i stan. */
export function BoundaryPointsTable({ table }: { table: BoundaryPointsData | null | undefined }) {
  const [expanded, setExpanded] = useState(false);
  if (!table) return null;
  const rows = expanded ? table.points : table.points.slice(0, BOUNDARY_PREVIEW_ROWS);
  const hidden = table.points.length - rows.length;
  const fetched = table.fetched_at ? new Date(table.fetched_at).toLocaleDateString("pl-PL") : "brak daty pobrania";

  return (
    <details className="boundary-points" data-testid="boundary-points">
      <summary>
        Wierzchołki obrysu ({table.point_count}
        {table.ring_count > 1 ? `, pierścieni: ${table.ring_count}` : ""})
      </summary>
      <div className="result-table-scroll" role="region" aria-label="Wierzchołki obrysu">
        <table className="result-table">
          <caption>Układ EPSG:2180 (x — wschód, y — północ) i WGS84</caption>
          <thead>
            <tr>
              <th scope="col">Nr</th>
              <th scope="col">Część / kontur</th>
              <th scope="col">X [m]</th>
              <th scope="col">Y [m]</th>
              <th scope="col">Dł. geogr. [°]</th>
              <th scope="col">Szer. geogr. [°]</th>
              <th scope="col">Odcinek [m]</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((point) => (
              <tr key={point.number}>
                <td>{point.number}</td>
                <td>
                  {point.part} / {ringLabel(point.ring)}
                </td>
                <td>{nf(point.x_2180_m, 3)}</td>
                <td>{nf(point.y_2180_m, 3)}</td>
                <td>{nf(point.lon, 7)}</td>
                <td>{nf(point.lat, 7)}</td>
                <td>{nf(point.segment_length_m, 3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {hidden > 0 && (
        <button type="button" className="secondary-button" onClick={() => setExpanded(true)}>
          Pokaż wszystkie wierzchołki ({table.points.length})
        </button>
      )}
      {expanded && table.points.length > BOUNDARY_PREVIEW_ROWS && (
        <button type="button" className="secondary-button" onClick={() => setExpanded(false)}>
          Zwiń tabelę
        </button>
      )}
      {table.truncated && (
        <p className="manual-review" data-testid="boundary-truncated">
          Pokazano {table.points.length} z {table.point_count} wierzchołków — pełną listę zawierają pliki do pobrania.
        </p>
      )}
      <p className="result-preview" role="note">
        Źródło: {codeLabel("source", table.source_name)}, pobrano {fetched}; stan: {STATE_LABELS[table.geometry_state]}. {table.annotation}
      </p>
    </details>
  );
}
