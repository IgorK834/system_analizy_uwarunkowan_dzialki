import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AccessibilityContext } from "@/components/AccessibilityContext";
import { buildAccessibilityResult } from "@/test/optionalFixtures";

describe("AccessibilityContext", () => {
  it("pokazuje wersje, progi, izochrony z jednostkami i założenia trybu", () => {
    render(<AccessibilityContext value={buildAccessibilityResult()} />);
    expect(screen.getByTestId("accessibility-status")).toHaveTextContent("obliczono po sieci");
    expect(screen.getByTestId("accessibility-versions")).toHaveTextContent("Silnik graph-dijkstra/1.0, sieć control-net/1, profil profiles/1.0");
    expect(screen.getByTestId("accessibility-versions")).toHaveTextContent("Progi: 5/10/15 min");
    const walk = screen.getByTestId("accessibility-mode-walk");
    expect(walk).toHaveTextContent("węzeł A, 30 m od punktu wskazanego");
    expect(walk).toHaveTextContent(/Izochrona 5 min: 54\s?000 m², 3 węzłów sieci/);
    expect(within(walk).getByText("Założenia trybu pieszo")).toBeInTheDocument();
    expect(walk).toHaveTextContent("nie okrąg");
  });

  it("czas trasy jest osobno od linii prostej, a brak połączenia nie ma czasu 0", () => {
    render(<AccessibilityContext value={buildAccessibilityResult()} />);
    const rows = screen.getAllByRole("row");
    const near = rows.find((row) => row.textContent?.includes("Szkoła Podstawowa nr 1")) as HTMLElement;
    expect(near).toHaveTextContent("200 m");
    expect(near).toHaveTextContent("27,5 min");
    expect(near).toHaveTextContent(/2\s?200 m/);
    const island = rows.find((row) => row.textContent?.includes("Szkoła za wyspą")) as HTMLElement;
    expect(island).toHaveTextContent("brak połączenia");
    expect(island).not.toHaveTextContent("0,0 min");
  });

  it("bez potwierdzonego źródła sieci: niedostępne (research), z raportem i bez wyniku zastępczego", () => {
    const research = buildAccessibilityResult({
      status: "unavailable", reason_code: "ACCESSIBILITY_CONTRACT_NOT_CONFIRMED", contract_status: "research",
      engine_version: null, network_version: null, profile_version: null, poi_version: null, modes: [],
    });
    render(<AccessibilityContext value={research} />);
    expect(screen.getByTestId("accessibility-status")).toHaveTextContent("niedostępne — źródło sieci (BDOT10k) nie jest potwierdzone");
    expect(screen.getByText(/Brak danych nie oznacza braku usług ani braku połączenia/)).toBeInTheDocument();
    expect(screen.getByText(/docs\/data_sources\/accessibility_research.md/)).toBeInTheDocument();
    expect(screen.queryByTestId("accessibility-versions")).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("start poza siecią i starsza odpowiedź są odrębnymi stanami", () => {
    const nowhere = buildAccessibilityResult({
      status: "no_coverage", reason_code: "ACCESSIBILITY_START_NOT_SNAPPABLE",
      modes: [{ mode: "car", label: "samochodem", snap: null, isochrones: [], poi_routes: [], reason_code: "ACCESSIBILITY_START_NOT_SNAPPABLE", assumptions: ["a"] }],
    });
    const { rerender } = render(<AccessibilityContext value={nowhere} />);
    expect(screen.getByTestId("accessibility-mode-car")).toHaveTextContent("punkt startu nie leży w zasięgu sieci");
    rerender(<AccessibilityContext value={null} />);
    expect(screen.getByTestId("accessibility-status")).toHaveTextContent("nie ustalono — zapis sprzed tej sekcji — brak informacji (nie oznacza braku obiektów)");
  });

  it("punkty usług z BDOT10k mają kategorię i podtyp zamiast nazwy; izochrona sięgająca brzegu sieci jest oznaczona jako zaniżona", () => {
    const base = buildAccessibilityResult();
    const walk = base.modes[0];
    const result = buildAccessibilityResult({
      modes: [
        {
          ...walk,
          truncated_minutes: [10],
          poi_routes: [
            { poi_id: "school:1", category: "school", name: null, kind: "przedszkole", straight_line_m: 73, duration_s: 90, distance_m: 120, reachable: true, reason_code: null, geometry_geojson: null },
            { poi_id: "shop:2", category: "shop", name: null, straight_line_m: 400, duration_s: 400, distance_m: 520, reachable: true, reason_code: null, geometry_geojson: null },
          ],
        },
      ],
    });
    render(<AccessibilityContext value={result} />);
    const rows = screen.getAllByRole("row");
    expect(rows.find((row) => row.textContent?.includes("szkoły i przedszkola — przedszkole"))).toBeTruthy();
    expect(rows.find((row) => row.textContent?.includes("handel i usługi"))).toBeTruthy();
    expect(screen.getByTestId("accessibility-truncated-walk")).toHaveTextContent("Izochrona 10 min sięga granicy pobranej sieci");
  });

  it("brak wydania BDOT10k w okolicy to osobny stan, który nie znaczy braku usług", () => {
    const none = buildAccessibilityResult({
      status: "no_coverage", reason_code: "ACCESSIBILITY_NO_NETWORK_COVERAGE", modes: [], engine_version: null, network_version: null, profile_version: null,
    });
    render(<AccessibilityContext value={none} />);
    expect(screen.getByTestId("accessibility-status")).toHaveTextContent("brak sieci w otoczeniu startu — brak aktywnego wydania BDOT10k");
    expect(screen.getByText(/Brak danych nie oznacza braku usług/)).toBeInTheDocument();
  });
});
