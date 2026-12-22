import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { GeologyCard } from "@/components/GeologyCard";
import { geologyMapFeatures, geologyNotCoveredLabels, geologyOrUnknown } from "@/lib/geology";
import { GEOLOGY_CASES } from "@/test/geologyFixtures";

describe("GeologyCard", () => {
  it("pokazuje warunki budowlane, obiekty z odległościami, zastrzeżenie o skali i zakres", () => {
    render(<GeologyCard value={GEOLOGY_CASES.available} />);
    expect(screen.getByTestId("geology-status")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("geology-coverage")).toHaveTextContent("100,0%");
    expect(screen.getByTestId("geology-counts")).toHaveTextContent("1 / 1");
    expect(screen.getByTestId("geology-nearest-hydro")).toHaveTextContent("80,6 m");
    expect(screen.getByTestId("geology-deepest")).toHaveTextContent("92,0 m");
    expect(screen.getByTestId("geology-note")).toHaveTextContent("1:300 000");
    expect(within(screen.getByTestId("geology-conditions")).getByText(/Warunki budowlane dobre/)).toBeInTheDocument();
    expect(within(screen.getByTestId("geology-list")).getAllByRole("row")).toHaveLength(3);
    expect(screen.getByTestId("geology-not-covered")).toHaveTextContent(/zwierciadła wody/);
    expect(screen.queryByTestId("geology-status-note")).not.toBeInTheDocument();
    // nieznana głębokość otworu to kreska, nie 0
    expect(within(screen.getByTestId("geology-list")).getAllByRole("row")[2]).toHaveTextContent("—");
  });

  it("awaria jednej części: warunki zostają, a obiekty mają jawny komunikat „nie sprawdzono”", () => {
    render(<GeologyCard value={GEOLOGY_CASES.partial} />);
    expect(screen.getByTestId("geology-objects-issue")).toHaveTextContent("nie oznacza braku wody");
    expect(screen.getByTestId("geology-conditions")).toBeInTheDocument();
    expect(screen.queryByTestId("geology-counts")).not.toBeInTheDocument();
    expect(screen.queryByTestId("geology-list")).not.toBeInTheDocument();
  });

  it.each(["noCoverage", "unavailable"] as const)("status %s nie twierdzi, że warunki są dobre ani że wody nie ma", (key) => {
    render(<GeologyCard value={GEOLOGY_CASES[key]} />);
    expect(screen.getByTestId("geology-status-note")).toHaveTextContent(/Brak danych nie oznacza|nie oznacza dobrych/);
    expect(screen.queryByTestId("geology-conditions")).not.toBeInTheDocument();
    expect(screen.queryByTestId("geology-list")).not.toBeInTheDocument();
  });

  it("brak obiektów w pokrytym obszarze pokazuje kreski, a nie zera odległości", () => {
    render(<GeologyCard value={GEOLOGY_CASES.noCoverage} />);
    expect(screen.getByTestId("geology-nearest-hydro")).toHaveTextContent("—");
    expect(screen.getByTestId("geology-nearest-borehole")).toHaveTextContent("—");
  });

  it("brak sekcji (zapis sprzed #320) to status unknown bez listy zakresu", () => {
    render(<GeologyCard value={undefined} />);
    expect(screen.getByTestId("geology-status")).toHaveAttribute("data-status", "unknown");
    expect(screen.queryByTestId("geology-not-covered")).not.toBeInTheDocument();
    expect(geologyOrUnknown(null).objects).toBeNull();
  });

  it("zwraca do mapy tylko punkty z geometrią i etykiety zakresu ze słownika", () => {
    expect(geologyMapFeatures(GEOLOGY_CASES.available)).toHaveLength(1);
    expect(geologyMapFeatures(undefined)).toEqual([]);
    expect(geologyNotCoveredLabels(GEOLOGY_CASES.available).join(" ")).toMatch(/Szczegółowa Mapa Geologiczna/);
  });
});
