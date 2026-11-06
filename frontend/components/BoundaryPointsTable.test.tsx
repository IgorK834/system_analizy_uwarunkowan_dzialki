import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import { BOUNDARY_PREVIEW_ROWS, BoundaryPointsTable } from "@/components/BoundaryPointsTable";
import fixtures from "@/test/areaFixtures.json";
import type { BoundaryPointsTable as Table } from "@/lib/types";

afterEach(cleanup);
const real = fixtures.parcels.parcel.boundary as unknown as Table;

function manyPoints(count: number, extra: Partial<Table> = {}): Table {
  return {
    ...real,
    point_count: count,
    points: Array.from({ length: count }, (_, i) => ({ ...real.points[0], number: i + 1 })),
    ...extra,
  };
}

describe("BoundaryPointsTable (rzeczywista tabela terenu 23/7 + 23/8)", () => {
  it("pokazuje numerowane wierzchołki z EPSG:2180, WGS84 i długościami odcinków oraz adnotację o źródle", () => {
    render(<BoundaryPointsTable table={real} />);
    expect(screen.getByText(/Wierzchołki obrysu \(7\)/)).toBeInTheDocument();
    const rows = screen.getAllByRole("row");
    expect(rows).toHaveLength(1 + 7);
    expect(rows[1]).toHaveTextContent("1");
    expect(rows[1]).toHaveTextContent("zewn.");
    expect(screen.getByText("Układ EPSG:2180 (x — wschód, y — północ) i WGS84")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("ULDK");
    expect(screen.getByRole("note")).toHaveTextContent("nie są numerowane punkty graniczne");
    expect(screen.getByRole("note")).toHaveTextContent("geometria poprawna");
  });

  it("nic nie rysuje bez tabeli (odpowiedź sprzed AU-210)", () => {
    const { container } = render(<BoundaryPointsTable table={undefined} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("zwija długą listę, pozwala ją rozwinąć i sygnalizuje przycięcie do limitu API", async () => {
    render(<BoundaryPointsTable table={manyPoints(40, { point_count: 5000, truncated: true, ring_count: 2, geometry_state: "repaired", fetched_at: null })} />);
    expect(screen.getAllByRole("row")).toHaveLength(1 + BOUNDARY_PREVIEW_ROWS);
    expect(screen.getByText(/pierścieni: 2/)).toBeInTheDocument();
    expect(screen.getByTestId("boundary-truncated")).toHaveTextContent("Pokazano 40 z 5000");
    expect(screen.getByRole("note")).toHaveTextContent("naprawiona");
    expect(screen.getByRole("note")).toHaveTextContent("brak daty pobrania");
    await userEvent.click(screen.getByRole("button", { name: /Pokaż wszystkie wierzchołki \(40\)/ }));
    expect(screen.getAllByRole("row")).toHaveLength(1 + 40);
    await userEvent.click(screen.getByRole("button", { name: "Zwiń tabelę" }));
    expect(screen.getAllByRole("row")).toHaveLength(1 + BOUNDARY_PREVIEW_ROWS);
  });

  it("oznacza otwory", () => {
    const table = manyPoints(3);
    table.points[1] = { ...table.points[1], ring: 1 };
    render(<BoundaryPointsTable table={table} />);
    expect(screen.getByText(/otwór 1/)).toBeInTheDocument();
  });
});
