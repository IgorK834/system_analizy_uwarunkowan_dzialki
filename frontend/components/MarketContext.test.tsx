import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MarketContext } from "@/components/MarketContext";
import { buildMarketGroup, buildMarketResult } from "@/test/marketFixtures";

describe("MarketContext", () => {
  it("pokazuje jawny zakres, jednostki, liczności, okres i statystyki — jako obserwacje, nie wycenę", () => {
    render(<MarketContext value={buildMarketResult()} />);
    expect(screen.getByRole("heading", { name: /obserwacje, nie wycena/ })).toBeInTheDocument();
    expect(screen.getByTestId("market-status")).toHaveTextContent("dane odczytane");
    const query = screen.getByTestId("market-query");
    expect(query).toHaveTextContent("promień 1 km");
    expect(query).toHaveTextContent("2024-11-04 – 2026-11-04");
    expect(query).toHaveTextContent("brutto w PLN");
    expect(query).toHaveTextContent("PLN/m²");
    expect(query).toHaveTextContent("wszystkie powierzchnie w m²");
    const row = screen.getByTestId("market-group-land_unbuilt");
    expect(within(row).getByText("powierzchnia gruntu nieruchomości")).toBeInTheDocument();
    expect(row).toHaveTextContent("12 (w tym wolny rynek: 11)");
    expect(row).toHaveTextContent("7 (min. 5)");
    expect(row).toHaveTextContent("2025-02-10 – 2026-09-30");
    expect(row).toHaveTextContent(/1\s?520 PLN\/m²/);
    expect(row).toHaveTextContent(/980 PLN\/m²/);
    expect(row).toHaveTextContent(/5\s?741 PLN\/m²/);
    expect(screen.getByTestId("market-area-land_unbuilt")).toHaveTextContent("893 m²"); // mediana powierzchni próby, zawsze w m²
    expect(screen.queryByText(/\bha\b/)).not.toBeInTheDocument(); // jednostka źródła nie wycieka do widoku
    expect(screen.getByRole("note")).toHaveTextContent("nie wycena wskazanej działki");
    expect(screen.getByTestId("market-source")).toHaveTextContent("Rejestr Cen Nieruchomości");
  });

  it("mała próba ukrywa statystyki z powodem i nie pokazuje żadnej ceny", () => {
    const small = buildMarketGroup({
      priced_count: 3,
      free_market_count: 4,
      transaction_count: 4,
      statistics: null,
      median_area_sqm: null,
      hidden_reason: "MARKET_SAMPLE_TOO_SMALL",
    });
    render(<MarketContext value={buildMarketResult({ groups: [small], warnings: ["Przy małej próbie statystyki cen są ukryte."] })} />);
    expect(screen.getByTestId("market-hidden")).toHaveTextContent("próba jest za mała");
    expect(screen.queryByText(/PLN\/m²$/)).not.toBeInTheDocument();
    expect(screen.getByText("Przy małej próbie statystyki cen są ukryte.")).toBeInTheDocument();
  });

  it("wykluczenia i transakcje poza wolnym rynkiem są wyjaśnione, a transakcje na działce nie wchodzą do statystyk", () => {
    render(<MarketContext value={buildMarketResult()} />);
    const details = screen.getByText(/Wykluczenia z cen jednostkowych/).closest("details") as HTMLElement;
    expect(details).toHaveTextContent("2 × udział ułamkowy");
    expect(details).toHaveTextContent("2 × brak ceny nieruchomości");
    expect(details).toHaveTextContent("1 × sprzedaż przetargowa (poza statystyką wolnego rynku)");
    expect(screen.getByText(/Transakcje na tej działce \(1\) nie wchodzą do statystyk/)).toBeInTheDocument();
  });

  it.each([
    ["unavailable", "MARKET_SERVICE_TIMEOUT", "usługa niedostępna", "limicie czasu"],
    ["no_coverage", "MARKET_NO_COVERAGE", "brak pokrycia rejestru", "nie ma transakcji tego powiatu"],
    ["unavailable", "MARKET_CONTRACT_REQUIRED", "usługa niedostępna", "brak potwierdzonego kontraktu"],
    ["unknown", "MARKET_AREA_UNIT_MISMATCH", "nie ustalono", "nie liczono cen"],
  ] as const)("status %s (%s) nie jest ceną 0 ani pustym rynkiem", (status, reason, label, text) => {
    render(<MarketContext value={buildMarketResult({ status, reason_code: reason, groups: [], query: null })} />);
    expect(screen.getByTestId("market-status")).toHaveTextContent(label);
    expect(screen.getByTestId("market-status")).toHaveTextContent(text);
    expect(screen.getByText(/Brak danych nie oznacza braku transakcji/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("brak transakcji w zakresie to osobny stan od braku danych", () => {
    const empty = buildMarketGroup({
      transaction_count: 0, free_market_count: 0, priced_count: 0, excluded: {}, non_market: {},
      period_start: null, period_end: null, statistics: null, median_area_sqm: null, hidden_reason: "MARKET_NO_TRANSACTIONS_IN_SCOPE",
    });
    render(<MarketContext value={buildMarketResult({ status: "no_match", reason_code: "MARKET_NO_TRANSACTIONS_IN_SCOPE", groups: [empty] })} />);
    expect(screen.getByTestId("market-status")).toHaveTextContent("brak transakcji w zakresie zapytania");
    expect(screen.queryByText(/Brak danych nie oznacza braku transakcji/)).not.toBeInTheDocument();
    expect(screen.getByTestId("market-hidden")).toHaveTextContent("nie zawiera transakcji");
  });

  it("starsza odpowiedź bez sekcji jest „nie ustalono”", () => {
    render(<MarketContext value={null} />);
    expect(screen.getByTestId("market-status")).toHaveTextContent("nie ustalono — zapis sprzed tej sekcji — brak informacji (nie oznacza braku obiektów)");
    expect(screen.getByRole("note")).toHaveTextContent("nie wycena działki");
  });
});
