import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { NuisancesCard } from "@/components/NuisancesCard";
import {
  asbestosDistanceText,
  nuisancesAsbestosFeatures,
  nuisancesNotCoveredLabels,
  nuisancesOrUnknown,
  nuisancesStatusNote,
} from "@/lib/nuisances";
import { NUISANCES_CASES } from "@/test/nuisancesFixtures";

describe("NuisancesCard", () => {
  it("pokazuje podsekcje z osobnymi statusami, wpisy azbestu i odnotowane źródła hałasu oraz powietrza", () => {
    render(<NuisancesCard value={NUISANCES_CASES.available} />);
    expect(screen.getByTestId("nuisances-status")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("nuisances-noise-status")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("nuisances-asbestos-status")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("nuisances-subsidence-status")).toHaveAttribute("data-status", "no_coverage");
    expect(screen.getByTestId("nuisances-noise-class")).toHaveTextContent("65–69 dB / 55–59 dB");
    expect(screen.getByTestId("nuisances-air-station")).toHaveTextContent(/Piastów, 3,2 km, indeks: Dobry/);
    expect(screen.getByTestId("nuisances-asbestos-count")).toHaveTextContent("1 / 2");
    const list = within(screen.getByTestId("nuisances-asbestos-list"));
    expect(list.getAllByRole("row")).toHaveLength(3);
    expect(list.getByText("na działce")).toBeInTheDocument();
    expect(list.getByText("ok. 37 m")).toBeInTheDocument();
    // nieznany rok to kreska, nie 0
    expect(screen.getByTestId("nuisances-asbestos-list")).toHaveTextContent("—");
    expect(screen.getByTestId("nuisances-note")).toHaveTextContent(/nie dowodzi braku azbestu/);
    expect(screen.getByTestId("nuisances-not-covered")).toHaveTextContent(/roczny model stężeń/);
  });

  it("częściowa awaria: warstwa bez odpowiedzi i niedostępny hałas nie są „brakiem zagrożenia”", () => {
    render(<NuisancesCard value={NUISANCES_CASES.partial} />);
    expect(screen.getByTestId("nuisances-asbestos-issue")).toHaveTextContent(/nie oznacza braku azbestu/);
    expect(screen.getByTestId("nuisances-noise-status")).toHaveAttribute("data-status", "unavailable");
    expect(screen.queryByTestId("nuisances-noise-class")).not.toBeInTheDocument();
  });

  it.each(["noMatch", "unavailable"] as const)("status %s ma jawną uwagę i nie twierdzi, że zagrożeń nie ma", (key) => {
    render(<NuisancesCard value={NUISANCES_CASES[key]} />);
    expect(screen.getByTestId("nuisances-status-note")).toHaveTextContent(/nie dowodzi braku zagrożenia|nie oznacza braku zagrożeń/);
    expect(screen.queryByTestId("nuisances-asbestos-list")).not.toBeInTheDocument();
    expect(screen.queryByTestId("nuisances-asbestos-count")).not.toBeInTheDocument();
  });

  it("brak sekcji (zapis sprzed #319) to status unknown bez listy zakresu", () => {
    render(<NuisancesCard value={undefined} />);
    expect(screen.getByTestId("nuisances-status")).toHaveAttribute("data-status", "unknown");
    expect(screen.queryByTestId("nuisances-not-covered")).not.toBeInTheDocument();
    expect(nuisancesOrUnknown(null).asbestos).toBeNull();
    expect(nuisancesStatusNote("available")).toBeNull();
    expect(nuisancesStatusNote("unknown")).toMatch(/nie oznacza braku zagrożeń/);
  });

  it("zapis unknown pokazuje ostrzeżenie zapisu", () => {
    render(<NuisancesCard value={NUISANCES_CASES.unknown} />);
    expect(screen.getByText(/Zapis sprzed sekcji zagrożeń/)).toBeInTheDocument();
  });

  it("obcina tabelę do 25 wierszy i mówi o tym", () => {
    const base = NUISANCES_CASES.available.asbestos!;
    const many = { ...base, items: Array.from({ length: 30 }, (_, i) => ({ ...base.items[1], item_id: `b${i}` })), items_truncated: true };
    render(<NuisancesCard value={{ ...NUISANCES_CASES.available, asbestos: many }} />);
    expect(within(screen.getByTestId("nuisances-asbestos-list")).getAllByRole("row")).toHaveLength(26);
    expect(screen.getByTestId("nuisances-asbestos-truncated")).toHaveTextContent("Pokazano 25 z 30");
  });

  it("pomocnicze: odległość, obrysy do mapy i etykiety zakresu", () => {
    expect(asbestosDistanceText("on_parcel", null)).toBe("na działce");
    expect(asbestosDistanceText("nearby", null)).toBe("—");
    expect(asbestosDistanceText("nearby", 12.4)).toBe("ok. 12 m");
    expect(nuisancesAsbestosFeatures(NUISANCES_CASES.available)).toHaveLength(2);
    expect(nuisancesAsbestosFeatures(null)).toEqual([]);
    expect(nuisancesNotCoveredLabels(NUISANCES_CASES.available)).toHaveLength(3);
  });
});
