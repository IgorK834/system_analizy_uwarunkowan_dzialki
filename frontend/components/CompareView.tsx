"use client";

import { useState } from "react";

import {
  GROUP_ORDER,
  GROUP_TITLES,
  MISSING_TEXT,
  VERDICT_LABELS,
  type CompareCell,
  type CompareModel,
  type CompareRow,
} from "@/lib/compare";

/** Treść komórki: wartość albo „brak danych” z powodem — brak danych nigdy nie wygląda jak „brak ograniczeń”. */
function CellContent({ cell }: { cell: CompareCell }) {
  if (cell.state === "missing") {
    return (
      <>
        <strong className="compare-missing">{MISSING_TEXT}</strong>
        {cell.text !== MISSING_TEXT && <span className="compare-reason">{cell.text}</span>}
      </>
    );
  }
  return (
    <>
      {cell.state === "partial" && <span className="compare-tag">dane częściowe</span>}
      <span>{cell.text}</span>
    </>
  );
}

function RowHeader({ row }: { row: CompareRow }) {
  const verdict = VERDICT_LABELS[row.verdict];
  return (
    <th scope="row">
      {row.label}
      {verdict && <span className="compare-verdict">{verdict}</span>}
    </th>
  );
}

/**
 * Widok obok siebie (#350): wiersze z różnicami są wyróżnione tekstem i ramką (nie samym kolorem); komórki bez danych
 * mówią „brak danych”, a różnica liczbowa pojawia się tylko między dwiema wartościami podanymi przez źródła.
 * Brak oceny punktowej i rankingu działek.
 */
export function CompareView({ model }: { model: CompareModel }) {
  const [onlyDifferences, setOnlyDifferences] = useState(false);
  const visible = model.rows.filter(
    (row) => !onlyDifferences || row.verdict === "different" || row.verdict === "incomplete",
  );

  return (
    <section className="compare-view" aria-label="Porównanie działek" data-testid="compare-view">
      <div className="compare-toolbar">
        <p data-testid="compare-difference-count" role="status">
          Wierszy z różnicami lub brakiem danych: {model.differenceCount} z{" "}
          {model.rows.filter((row) => row.verdict !== "info").length}.
        </p>
        <label className="compare-toggle">
          <input
            type="checkbox"
            checked={onlyDifferences}
            onChange={(event) => setOnlyDifferences(event.target.checked)}
          />
          Pokaż tylko różnice
        </label>
        <button type="button" className="secondary-button compare-print" onClick={() => window.print()}>
          Drukuj / zapisz jako PDF
        </button>
      </div>
      <p className="compare-note">
        Porównanie zestawia fakty z zapisanych analiz i nie jest oceną punktową ani rekomendacją wyboru. „Brak danych”
        oznacza, że źródło nie dało wyniku — nie oznacza braku ograniczeń; różnicy między wartością a brakiem danych nie
        liczymy liczbowo.
      </p>
      {GROUP_ORDER.map((group) => {
        const rows = visible.filter((row) => row.group === group);
        if (rows.length === 0) return null;
        return (
          <div className="compare-group" key={group}>
            <table className="compare-table" data-testid={`compare-group-${group}`}>
              <caption>{GROUP_TITLES[group]}</caption>
              <thead>
                <tr>
                  <th scope="col">Cecha</th>
                  {model.headings.map((heading, index) => (
                    <th scope="col" key={index}>
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} data-testid={`compare-row-${row.id}`} data-verdict={row.verdict}>
                    <RowHeader row={row} />
                    {row.cells.map((cell, index) => (
                      <td key={index} data-state={cell.state}>
                        <CellContent cell={cell} />
                        {row.deltas[index] && (
                          <span className="compare-delta" data-testid={`compare-delta-${row.id}-${index}`}>
                            względem pierwszej: {row.deltas[index]}
                          </span>
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
      {visible.length === 0 && <p>Brak różnic do pokazania.</p>}
    </section>
  );
}
