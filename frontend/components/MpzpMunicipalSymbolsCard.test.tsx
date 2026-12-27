import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MpzpMunicipalSymbolsCard } from "@/components/MpzpMunicipalSymbolsCard";
import type { MpzpMunicipalSymbols } from "@/lib/types";

const section = {
  status: "plan_mismatch",
  message: "Plan w usłudze miasta ma inny numer uchwały.",
  notice: "Źródło: usługa miasta. Pozyskano 01.02.2026.",
  symbols: [
    { symbol: "1MW", share_pct: 62.5, resolution_number: "XII/1/20", used_for_reading: false, legend: null },
    { symbol: "2KD", share_pct: 37.5, resolution_number: null, used_for_reading: false, legend: "droga" },
  ],
} as unknown as MpzpMunicipalSymbols;

describe("MpzpMunicipalSymbolsCard", () => {
  it("lists every symbol with its share, the reservation and the source", () => {
    render(<MpzpMunicipalSymbolsCard section={section} />);
    expect(screen.getByRole("note")).toHaveTextContent("inny numer uchwały");
    const [first, second] = screen.getAllByRole("listitem");
    expect(first).toHaveTextContent("1MW — 62,50% działki; uchwała wg usługi: XII/1/20; nieużyty do odczytu");
    expect(second).toHaveTextContent("brak numeru");
    expect(screen.getByText(section.notice)).toBeInTheDocument();
  });

  it("renders nothing for municipalities without a city service", () => {
    const { container } = render(<MpzpMunicipalSymbolsCard section={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
