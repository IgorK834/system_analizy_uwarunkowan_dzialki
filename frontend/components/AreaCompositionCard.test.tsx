import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { AreaCompositionCard } from "@/components/AreaCompositionCard";
import fixtures from "@/test/areaFixtures.json";
import type { AreaComposition } from "@/lib/types";

afterEach(cleanup);
const real = fixtures.parcels.area_composition as unknown as AreaComposition;
const polygon = fixtures.polygon.area_composition as unknown as AreaComposition;

describe("AreaCompositionCard (rzeczywisty wynik 23/7 + 23/8)", () => {
  it("pokazuje pole sumy, działki składowe i rozbicie POG z jawnym brakiem rozbicia MPZP", () => {
    render(<AreaCompositionCard composition={real} />);
    const card = screen.getByRole("region", { name: "Skład terenu" });
    expect(within(card).getByText(/Teren z 2 działek: 23\/7 \(obr\. 0701\) \+ 23\/8 \(obr\. 0701\)/)).toBeInTheDocument();
    // Pole sumy i suma pól części (wartość z ULDK; w locale pl-PL liczby czterocyfrowe nie mają separatora tysięcy).
    expect(within(card).getAllByText("2398,12 m²")).toHaveLength(2);
    expect(within(card).getByText("0,00 m²")).toBeInTheDocument(); // części się nie nakładają
    const rows = within(card).getAllByRole("row");
    expect(rows).toHaveLength(1 + 2);
    expect(rows[1]).toHaveTextContent("141801_4.0701.23/7");
    expect(rows[1]).toHaveTextContent("żadna ustalona strefa nie obejmuje części"); // POG: 23/7 poza strefą
    expect(rows[2]).toHaveTextContent("SJ 100%"); // POG: 23/8 w całości
    expect(rows[2]).toHaveTextContent("nie ustalono — stref nie ustalono"); // MPZP nieustalone ≠ brak stref
    expect(rows[1]).toHaveTextContent("50,00%");
    expect(within(card).getByRole("note")).toHaveTextContent(real.geometry_sha256);
    expect(within(card).getByRole("note")).toHaveTextContent("20 działek");
  });

  it("opisuje wielokąt użytkownika i jego ostrzeżenie", () => {
    render(<AreaCompositionCard composition={polygon} />);
    expect(screen.getByText(/wielokąt narysowany przez użytkownika/)).toBeInTheDocument();
    expect(screen.getByText(/nie jest działką ewidencyjną/)).toBeInTheDocument();
  });

  it("nic nie rysuje dla pojedynczej działki", () => {
    const { container } = render(<AreaCompositionCard composition={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
