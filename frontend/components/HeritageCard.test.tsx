import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { HeritageCard } from "@/components/HeritageCard";
import { heritageMapFeatures, heritageOrUnknown, heritageStatusNote } from "@/lib/heritage";
import { HERITAGE_CASES } from "@/test/heritageFixtures";

describe("HeritageCard", () => {
  it("pokazuje obiekty z odległością, udziałem i datą wpisu oraz uwagę interpretacyjną", () => {
    render(<HeritageCard value={HERITAGE_CASES.available} />);

    expect(screen.getByTestId("heritage-status")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("heritage-radius")).toHaveTextContent("500 m");
    expect(screen.getByTestId("heritage-count")).toHaveTextContent("3");
    expect(screen.getByTestId("heritage-nearest")).toHaveTextContent("0 m");
    expect(screen.getByTestId("heritage-note")).toHaveTextContent("nie dowodzi braku ochrony");
    const rows = within(screen.getByTestId("heritage-list")).getAllByRole("row");
    expect(rows).toHaveLength(4);
    expect(rows[1]).toHaveTextContent("Kraków - historyczny zespół miasta");
    expect(rows[1]).toHaveTextContent("100,0%");
    expect(rows[1]).toHaveTextContent("1994");
    expect(screen.queryByTestId("heritage-status-note")).not.toBeInTheDocument();
  });

  it("obiekt z rejestru WMS nie ma odległości: pokazuje „—”, nie 0", () => {
    render(<HeritageCard value={HERITAGE_CASES.available} />);

    const row = within(screen.getByTestId("heritage-list")).getAllByRole("row")[3];
    expect(row).toHaveTextContent("Kraków-Stare Miasto, st. 2");
    expect(row).toHaveTextContent("—");
    expect(row).not.toHaveTextContent(/0 m/);
  });

  it("brak wyniku jest oznaczony jako orientacyjny i nie twierdzi, że zabytków nie ma", () => {
    render(<HeritageCard value={HERITAGE_CASES.no_match} />);

    expect(screen.getByTestId("heritage-status")).toHaveAttribute("data-status", "no_match");
    expect(screen.getByTestId("heritage-status-note")).toHaveTextContent("nie dowodzi braku ochrony");
    expect(screen.getByTestId("heritage-nearest")).toHaveTextContent("—");
    expect(screen.queryByTestId("heritage-list")).not.toBeInTheDocument();
  });

  it("awaria rejestrów to „niedostępne”, bez zestawienia i bez zer", () => {
    render(<HeritageCard value={HERITAGE_CASES.unavailable} />);

    expect(screen.getByTestId("heritage-status")).toHaveAttribute("data-status", "unavailable");
    expect(screen.getByTestId("heritage-status-note")).toHaveTextContent("Brak danych nie oznacza braku ochrony");
    expect(screen.queryByTestId("heritage-count")).not.toBeInTheDocument();
    expect(screen.queryByTestId("heritage-list")).not.toBeInTheDocument();
  });

  it("częściowa awaria zachowuje znalezione obiekty i wymienia niesprawdzone rejestry", () => {
    render(<HeritageCard value={HERITAGE_CASES.partial} />);

    expect(screen.getByTestId("heritage-unchecked")).toHaveTextContent("Rejestr zabytków nieruchomych");
    expect(screen.getByTestId("heritage-unchecked")).toHaveTextContent("wynik jest niepełny");
    expect(within(screen.getByTestId("heritage-list")).getAllByRole("row")).toHaveLength(2);
  });

  it("starsza odpowiedź bez sekcji ma stan nieznany z uwagą, bez źródła", () => {
    render(<HeritageCard value={undefined} />);

    expect(screen.getByTestId("heritage-status")).toHaveAttribute("data-status", "unknown");
    expect(screen.getByTestId("heritage-note")).toBeVisible();
    expect(screen.queryByTestId("heritage-source")).not.toBeInTheDocument();
    expect(heritageStatusNote("unknown")).toMatch(/brak informacji/);
    expect(heritageOrUnknown(null).objects).toEqual([]);
  });

  it("skraca tabelę do 25 wierszy i informuje o pełnej liście w pakiecie audytowym", () => {
    const base = HERITAGE_CASES.available;
    const many = Array.from({ length: 30 }, (_, index) => ({
      ...base.objects[0],
      feature_id: `ID.${index}`,
    }));
    render(<HeritageCard value={{ ...base, objects: many }} />);

    expect(within(screen.getByTestId("heritage-list")).getAllByRole("row")).toHaveLength(26);
    expect(screen.getByTestId("heritage-truncated")).toHaveTextContent("Pokazano 25 z 30");
  });

  it("do mapy trafiają wyłącznie obiekty z geometrią", () => {
    expect(heritageMapFeatures(HERITAGE_CASES.available)).toHaveLength(2);
    expect(heritageMapFeatures(HERITAGE_CASES.unavailable)).toEqual([]);
    expect(heritageMapFeatures(undefined)).toEqual([]);
  });
});
