import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SpecialZonesCard } from "@/components/SpecialZonesCard";
import {
  specialZoneDistanceText,
  specialZonesCemeteryFeatures,
  specialZonesCpkFeatures,
  specialZonesNotCoveredLabels,
  specialZonesOrUnknown,
  specialZonesStatusNote,
} from "@/lib/specialZones";
import { SPECIAL_ZONES_CASES } from "@/test/specialZonesFixtures";

describe("SpecialZonesCard", () => {
  it("pokazuje podwarstwy z osobnymi statusami, pasmo ±10 m, progi cmentarza i gminę w rejestrze", () => {
    render(<SpecialZonesCard value={SPECIAL_ZONES_CASES.available} />);
    expect(screen.getByTestId("special-zones-status")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("special-zones-cpk-status")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("special-zones-closed_areas-status")).toHaveAttribute("data-status", "no_coverage");
    expect(screen.getByTestId("special-zones-pre-emption")).toHaveTextContent("tak");
    expect(screen.getByTestId("special-zones-cemetery-near")).toHaveTextContent(/na granicy progu/);
    expect(screen.getByTestId("special-zones-cemetery-presence")).toHaveTextContent("w progu");
    const cpk = within(screen.getByTestId("special-zones-cpk-list"));
    expect(cpk.getAllByRole("row")).toHaveLength(3);
    expect(cpk.getByText("w pasie ±10 m")).toBeInTheDocument();
    expect(cpk.getByText("ok. 120 m")).toBeInTheDocument();
    expect(screen.getByTestId("special-zones-cemetery-list")).toHaveTextContent("ok. 40 m");
    // brak strefy C w rejestrze to kreska, nie 0 ha
    expect(screen.getByTestId("special-zones-spa-list")).toHaveTextContent("—");
    expect(screen.getByTestId("special-zones-spa-note")).toHaveTextContent(/nie granice stref A, B i C|nie ustalono/);
    expect(screen.getByTestId("special-zones-note")).toHaveTextContent(/±10 m/);
    expect(screen.getByTestId("special-zones-not-covered")).toHaveTextContent(/tereny zamknięte/);
  });

  it("częściowa awaria: warstwy CPK bez odpowiedzi, brak pokrycia cmentarzy i nieznana gmina nie są „brakiem ograniczeń”", () => {
    render(<SpecialZonesCard value={SPECIAL_ZONES_CASES.partial} />);
    expect(screen.getByTestId("special-zones-cpk-issue")).toHaveTextContent(/nie oznacza braku obszaru/);
    expect(screen.getByTestId("special-zones-cemeteries-status")).toHaveAttribute("data-status", "no_coverage");
    expect(screen.getByTestId("special-zones-spa-status")).toHaveAttribute("data-status", "unknown");
    expect(screen.queryByTestId("special-zones-cemetery-list")).not.toBeInTheDocument();
    expect(screen.queryByTestId("special-zones-spa-list")).not.toBeInTheDocument();
  });

  it.each(["noMatch", "unavailable"] as const)("status %s ma jawną uwagę i nie twierdzi, że ograniczeń nie ma", (key) => {
    render(<SpecialZonesCard value={SPECIAL_ZONES_CASES[key]} />);
    expect(screen.getByTestId("special-zones-status-note")).toHaveTextContent(/nie dowodzi braku ograniczenia|nie oznacza braku ograniczeń/);
    expect(screen.queryByTestId("special-zones-cpk-list")).not.toBeInTheDocument();
    expect(screen.queryByTestId("special-zones-cemetery-list")).not.toBeInTheDocument();
  });

  it("brak sekcji (zapis sprzed #322) to status unknown bez listy zakresu", () => {
    render(<SpecialZonesCard value={undefined} />);
    expect(screen.getByTestId("special-zones-status")).toHaveAttribute("data-status", "unknown");
    expect(screen.queryByTestId("special-zones-not-covered")).not.toBeInTheDocument();
    expect(specialZonesOrUnknown(null).cpk).toBeNull();
    expect(specialZonesStatusNote("available")).toBeNull();
    expect(specialZonesStatusNote("unknown")).toMatch(/nie oznacza braku ograniczeń/);
  });

  it("zwraca do mapy tylko obiekty z geometrią i etykiety zakresu ze słownika", () => {
    expect(specialZonesCpkFeatures(SPECIAL_ZONES_CASES.available)).toHaveLength(2);
    expect(specialZonesCemeteryFeatures(SPECIAL_ZONES_CASES.available)).toHaveLength(1);
    expect(specialZonesCpkFeatures(undefined)).toEqual([]);
    expect(specialZonesNotCoveredLabels(SPECIAL_ZONES_CASES.available).join(" ")).toMatch(/granice stref A, B i C/);
    expect(specialZoneDistanceText("outside", null)).toBe("—");
  });
});
