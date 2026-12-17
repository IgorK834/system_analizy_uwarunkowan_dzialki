import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { EgibCard } from "@/components/EgibCard";
import fixtures from "@/test/areaFixtures.json";
import type { EgibResult } from "@/lib/types";

afterEach(cleanup);
const available = fixtures.egib_available.egib as unknown as EgibResult;
const noCoverage = fixtures.egib_no_coverage.egib as unknown as EgibResult;

describe("EgibCard (rzeczywiste odpowiedzi API)", () => {
  it("pokazuje powierzchnię urzędową, różnicę z geometrią oraz użytki i klasy gleby", () => {
    render(<EgibCard value={available} />);
    expect(screen.getByTestId("egib-status")).toHaveTextContent("dane odczytane");
    const row = screen.getAllByRole("row")[1];
    expect(row).toHaveTextContent(available.parcels[0].parcel_identifier);
    expect(row).toHaveTextContent("1199 m²");
    expect(row).toHaveTextContent("R IVa 0.0800; B 0.0399");
    expect(screen.queryByText(/Danych ewidencyjnych nie ustalono w pełni/)).not.toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("wyłącznie atrybuty nieosobowe");
  });

  it("bez potwierdzonego kontraktu to brak danych z wyjaśnieniem, nie brak użytku ani zero", () => {
    render(<EgibCard value={noCoverage} />);
    expect(screen.getByTestId("egib-status")).toHaveTextContent("brak pokrycia — brak potwierdzonego kontraktu usługi WFS powiatu");
    expect(screen.getByText(/Brak danych nie oznacza braku użytku, klasy gleby ani ograniczeń/)).toBeInTheDocument();
    const cells = within(screen.getAllByRole("row")[1]).getAllByRole("cell");
    expect(cells[2]).toHaveTextContent("nie określono"); // powierzchnia urzędowa: brak, a nie 0
    expect(cells[4]).toHaveTextContent("nie określono"); // różnica: brak, a nie 0
    expect(cells[5]).toHaveTextContent("nie określono"); // użytki: brak
  });

  it("wielokąt użytkownika: sekcja „nie dotyczy” bez ostrzeżenia o braku danych", () => {
    const polygon = fixtures.polygon.egib as unknown as EgibResult;
    render(<EgibCard value={polygon} />);
    expect(screen.getByTestId("egib-status")).toHaveTextContent("nie dotyczy — teren z wielokąta nie jest działką");
    expect(screen.queryByText(/Danych ewidencyjnych nie ustalono w pełni/)).not.toBeInTheDocument();
  });

  it("odpowiedź sprzed AU-212 jest nieustalona", () => {
    render(<EgibCard value={null} />);
    expect(screen.getByTestId("egib-status")).toHaveTextContent("nie ustalono — zapis sprzed tej sekcji — brak informacji (nie oznacza braku obiektów)");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("pokazuje klasyfikację poza słownikiem w oryginale i ostrzeżenia", () => {
    const value = {
      ...available,
      warnings: ["Działka X: część klasoużytków nie pasuje do słownika EGiB."],
      parcels: [{ ...available.parcels[0], land_use: [{ raw: "Qq 9", use_code: null, soil_class: null, recognized: false }] }],
    };
    render(<EgibCard value={value} />);
    expect(screen.getByText("Qq 9 (poza słownikiem)")).toBeInTheDocument();
    expect(screen.getByText(/nie pasuje do słownika EGiB/)).toBeInTheDocument();
  });
});
