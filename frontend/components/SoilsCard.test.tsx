import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SoilsCard } from "@/components/SoilsCard";
import { soilsNotCoveredLabels, soilsOrUnknown } from "@/lib/soils";
import { SOILS_CASES } from "@/test/soilsFixtures";

describe("SoilsCard", () => {
  it("pokazuje kody konturu bez interpretacji, stan opracowania, liczbę punktów i zakres", () => {
    render(<SoilsCard value={SOILS_CASES.available} />);
    expect(screen.getByTestId("soils-status")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("soils-points")).toHaveTextContent("9 z 9");
    const row = within(screen.getByTestId("soils-contours")).getByTestId("soils-contour");
    expect(row).toHaveTextContent("6");
    expect(row).toHaveTextContent("Bk");
    expect(row).toHaveTextContent("ps");
    expect(row).toHaveTextContent("Mgr5000");
    expect(row).toHaveTextContent("01.01.1966");
    expect(screen.getByTestId("soils-note")).toHaveTextContent(/archiwalne/);
    expect(screen.getByTestId("soils-not-covered")).toHaveTextContent(/klimat/);
    expect(screen.queryByTestId("soils-status-note")).not.toBeInTheDocument();
  });

  it("nie pokazuje pola, udziału procentowego ani odległości (zasada małej skali)", () => {
    render(<SoilsCard value={SOILS_CASES.available} />);
    const text = `${screen.getByTestId("soils-contours").textContent ?? ""} ${screen.getByTestId("soils-points").textContent ?? ""}`;
    expect(text).not.toMatch(/m²|%|odległość/i);
  });

  it("nieznane wartości to kreski, a częściowe sprawdzenie ma jawny komunikat", () => {
    render(<SoilsCard value={SOILS_CASES.partial} />);
    expect(screen.getByTestId("soils-points")).toHaveTextContent("8 z 9");
    expect(screen.getByTestId("soils-partial")).toHaveTextContent("niepełny");
    const row = screen.getByTestId("soils-contour");
    expect(row).toHaveTextContent("—");
  });

  it.each(["noMatch", "noCoverage", "unavailable"] as const)("status %s nie twierdzi, że gleb nie ma", (key) => {
    render(<SoilsCard value={SOILS_CASES[key]} />);
    expect(screen.getByTestId("soils-status-note")).toHaveTextContent(/nie dowodzi|nie oznacza|Brak danych nie oznacza/);
    expect(screen.queryByTestId("soils-contours")).not.toBeInTheDocument();
  });

  it("brak sekcji (zapis sprzed #321) to status unknown bez listy zakresu", () => {
    render(<SoilsCard value={undefined} />);
    expect(screen.getByTestId("soils-status")).toHaveAttribute("data-status", "unknown");
    expect(screen.queryByTestId("soils-not-covered")).not.toBeInTheDocument();
    expect(soilsOrUnknown(null).contours).toEqual([]);
  });

  it("etykiety zakresu pochodzą ze słownika", () => {
    expect(soilsNotCoveredLabels(SOILS_CASES.available).join(" ")).toMatch(/IMGW/);
  });
});
