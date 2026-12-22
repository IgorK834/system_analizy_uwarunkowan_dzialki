import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PowerLinesCard } from "@/components/PowerLinesCard";
import type { NearestSubstation, PowerLinesResult } from "@/lib/types";
import { POWER_LINES_CASES } from "@/test/bdotFixtures";

const NOTE = "Podstacja z BDOT10k: odległość zaokrąglona do 10 m, tolerancja ±10 m; nie dowód, że najbliższa w kraju.";

function withSubstation(patch: Partial<NearestSubstation>): PowerLinesResult {
  return {
    ...POWER_LINES_CASES.available,
    nearest_substation: {
      status: "available",
      reason_code: null,
      distance_reference: "parcel_polygon_to_substation_geometry",
      radius_m: 5000,
      distance_m: 1410,
      tolerance_m: 10,
      geometry_kind: "area",
      feature_id: "330474AF-BAB9-2EA6-E053-CA2BA8C08578",
      search_area_within_coverage: true,
      interpretation_note: NOTE,
      warnings: [],
      ...patch,
    },
  };
}

describe("PowerLinesCard", () => {
  it("pokazuje liczbę linii, najbliższą odległość, klasy napięcia i orientacyjny pas z zastrzeżeniem", () => {
    render(<PowerLinesCard value={POWER_LINES_CASES.available} />);

    expect(screen.getByTestId("power-lines-status")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("power-lines-radius")).toHaveTextContent("200 m");
    expect(screen.getByTestId("power-lines-count")).toHaveTextContent("3");
    expect(screen.getByTestId("power-lines-nearest")).toHaveTextContent("0 m");
    expect(screen.getByTestId("power-lines-classes")).toHaveTextContent(
      "średnie napięcie: 1; wysokie napięcie: 1; najwyższe napięcie: 1",
    );
    expect(screen.getByTestId("power-lines-intersecting")).toHaveTextContent("1");
    expect(screen.getByTestId("power-lines-in-strip")).toHaveTextContent(
      "orientacyjne, nie zastępują uzgodnień z operatorem sieci",
    );
    expect(screen.getByTestId("power-lines-note")).toHaveTextContent("nie zastępuje uzgodnień z operatorem sieci");
    expect(screen.getByTestId("power-lines-release")).toHaveTextContent("powiat 1261");
    expect(screen.queryByTestId("power-lines-status-note")).not.toBeInTheDocument();
  });

  it("tabela podaje odległość, położenie, klasę napięcia, długość w promieniu i pas", () => {
    render(<PowerLinesCard value={POWER_LINES_CASES.available} />);

    const rows = within(screen.getByTestId("power-lines-list")).getAllByRole("row");
    expect(rows).toHaveLength(4); // nagłówek + 3 linie
    expect(rows[1]).toHaveTextContent("0 m");
    expect(rows[1]).toHaveTextContent("oś linii przecina działkę");
    expect(rows[1]).toHaveTextContent("średnie napięcie");
    expect(rows[1]).toHaveTextContent("±7,5 m od osi; działka w pasie");
    expect(rows[2]).toHaveTextContent("61,5 m");
    expect(rows[2]).toHaveTextContent("oś linii leży poza działką");
    expect(rows[2]).toHaveTextContent("działka poza pasem");
    expect(rows[3]).toHaveTextContent("najwyższe napięcie");
    expect(screen.getByTestId("power-lines-strip-hint")).toHaveTextContent("BDOT10k nie podaje napięcia znamionowego");
  });

  it("długa lista jest skrócona do 25 wierszy z informacją o pełnej liście w pakiecie audytowym", () => {
    render(<PowerLinesCard value={POWER_LINES_CASES.crowded} />);

    expect(within(screen.getByTestId("power-lines-list")).getAllByRole("row")).toHaveLength(26);
    expect(screen.getByTestId("power-lines-truncated")).toHaveTextContent("Pokazano 25 z 30");
  });

  it("przekroczony limit kandydatów pokazuje ostrzeżenie, że zestawienie obejmuje tylko najbliższe linie", () => {
    render(<PowerLinesCard value={POWER_LINES_CASES.truncated} />);

    expect(screen.getByTestId("power-lines-truncated")).toBeVisible();
    expect(screen.getByText(/więcej niż 29 linii/)).toBeVisible();
  });

  it("pusty ograniczony promień to „nie znaleziono”, bez liczb i bez twierdzenia o braku linii", () => {
    render(<PowerLinesCard value={POWER_LINES_CASES.no_match} />);

    expect(screen.getByTestId("power-lines-status")).toHaveAttribute("data-status", "no_match");
    expect(screen.getByTestId("power-lines-status-note")).toHaveTextContent("nie dowodzą braku linii");
    expect(screen.queryByTestId("power-lines-count")).not.toBeInTheDocument();
    expect(screen.queryByTestId("power-lines-nearest")).not.toBeInTheDocument();
    expect(screen.queryByTestId("power-lines-list")).not.toBeInTheDocument();
    expect(screen.getByTestId("power-lines-note")).toBeVisible();
  });

  it("brak pokrycia, wydanie bez klasy linii i awaria nie pokazują liczb ani nie sugerują braku linii", () => {
    const { rerender } = render(<PowerLinesCard value={POWER_LINES_CASES.no_coverage} />);
    expect(screen.getByTestId("power-lines-status")).toHaveTextContent("brak pokrycia");
    expect(screen.getByTestId("power-lines-status-note")).toHaveTextContent("Brak danych nie oznacza braku linii");
    expect(screen.queryByTestId("power-lines-count")).not.toBeInTheDocument();

    rerender(<PowerLinesCard value={POWER_LINES_CASES.class_not_imported} />);
    expect(screen.getByTestId("power-lines-status")).toHaveTextContent("nie zawiera klasy linii energetycznych");
    expect(screen.getByTestId("power-lines-status-note")).toHaveTextContent("Brak danych nie oznacza braku linii");

    rerender(<PowerLinesCard value={POWER_LINES_CASES.unavailable} />);
    expect(screen.getByTestId("power-lines-status")).toHaveAttribute("data-status", "unavailable");
    expect(screen.getByTestId("power-lines-status-note")).toHaveTextContent("wynik nie oznacza braku linii");
    expect(screen.queryByTestId("power-lines-list")).not.toBeInTheDocument();
  });

  it("promień wykraczający poza zasięg powiatu pokazuje ostrzeżenie o wyniku częściowym", () => {
    render(<PowerLinesCard value={POWER_LINES_CASES.partial_coverage} />);

    expect(screen.getByTestId("power-lines-partial-coverage")).toHaveTextContent("wyłącznie pokrytej części");
  });

  it("odpowiedź sprzed sekcji pokazuje stan nieznany z uwagą interpretacyjną", () => {
    render(<PowerLinesCard value={undefined} />);

    expect(screen.getByTestId("power-lines-status")).toHaveAttribute("data-status", "unknown");
    expect(screen.getByTestId("power-lines-status-note")).toHaveTextContent("Brak informacji nie oznacza braku linii");
    expect(screen.getByTestId("power-lines-note")).toHaveTextContent("operatorem sieci");
  });

  it("najbliższa podstacja: odległość zaokrąglona do 10 m z tolerancją i zastrzeżeniem, bez powierzchni", () => {
    render(<PowerLinesCard value={withSubstation({})} />);

    expect(screen.getByTestId("power-lines-substation")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("power-lines-substation-distance")).toHaveTextContent("1410 m (±10 m; obszar w BDOT10k)");
    expect(screen.getByTestId("power-lines-substation-note")).toHaveTextContent("tolerancja ±10 m");
    expect(screen.queryByTestId("power-lines-substation-partial")).not.toBeInTheDocument();
  });

  it("podstacja bez pokrycia, bez klasy w wydaniu i po awarii nie pokazuje 0 m ani „brak podstacji”", () => {
    const { rerender } = render(
      <PowerLinesCard
        value={withSubstation({ status: "no_coverage", reason_code: "SUBSTATIONS_NOT_IMPORTED", distance_m: null, feature_id: null, geometry_kind: null })}
      />,
    );
    const text = () => screen.getByTestId("power-lines-substation-distance").textContent ?? "";
    expect(text()).toContain("brak pokrycia");
    expect(text()).toContain("nie zawiera klas podstacji");
    expect(text()).not.toMatch(/\b0 m\b/);

    rerender(
      <PowerLinesCard
        value={withSubstation({ status: "unavailable", reason_code: "QUERY_TIMEOUT", distance_m: null, feature_id: null, geometry_kind: null })}
      />,
    );
    expect(screen.getByTestId("power-lines-substation")).toHaveAttribute("data-status", "unavailable");
    expect(text()).not.toMatch(/brak podstacji/i);
  });

  it("wynik częściowy podstacji ostrzega, że bliższa mogła zostać pominięta; zapis sprzed #313 nie pokazuje bloku", () => {
    const { rerender } = render(<PowerLinesCard value={withSubstation({ search_area_within_coverage: false })} />);
    expect(screen.getByTestId("power-lines-substation-partial")).toHaveTextContent("bliższa podstacja mogła zostać pominięta");

    rerender(<PowerLinesCard value={{ ...POWER_LINES_CASES.available, nearest_substation: undefined }} />);
    expect(screen.queryByTestId("power-lines-substation")).not.toBeInTheDocument();
  });
});
