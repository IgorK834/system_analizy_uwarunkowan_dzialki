import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CompareView } from "@/components/CompareView";
import { buildComparison } from "@/lib/compare";
import { NO_COVERAGE_TERRAIN, fullResult } from "@/test/summaryFixtures";

afterEach(cleanup);

describe("CompareView", () => {
  it("pokazuje działki obok siebie, różnice tekstem i „brak danych” z powodem", () => {
    const a = fullResult();
    const b = { ...fullResult(), analysis_id: 43, terrain: NO_COVERAGE_TERRAIN };
    render(<CompareView model={buildComparison([a, b])} />);
    expect(screen.getAllByRole("columnheader", { name: "126101_1.0001.2417/5" }).length).toBeGreaterThan(0);
    const row = screen.getByTestId("compare-row-terrain-difference");
    expect(row).toHaveAttribute("data-verdict", "incomplete");
    expect(within(row).getByText("brak danych dla części działek")).toBeInTheDocument();
    expect(within(row).getAllByText("brak danych").length).toBeGreaterThan(0);
    expect(within(row).getByText(/to nie oznacza terenu płaskiego/)).toBeInTheDocument();
    expect(screen.getByTestId("compare-delta-terrain-difference-1")).toHaveTextContent("względem pierwszej: brak danych");
    expect(screen.getByText(/nie jest oceną punktową/)).toBeInTheDocument();
    expect(screen.getByTestId("compare-difference-count")).toHaveTextContent(/Wierszy z różnicami lub brakiem danych: \d+ z \d+/);
  });

  it("filtr „tylko różnice” ukrywa wiersze bez różnic", async () => {
    const model = buildComparison([fullResult(), { ...fullResult(), analysis_id: 9 }]);
    render(<CompareView model={model} />);
    expect(screen.getByTestId("compare-row-parcel-area")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("checkbox", { name: "Pokaż tylko różnice" }));
    expect(screen.queryByTestId("compare-row-parcel-area")).not.toBeInTheDocument();
    expect(screen.queryByTestId("compare-group-parcel")).not.toBeInTheDocument();
  });

  it("drukowanie wywołuje okno drukowania przeglądarki (PDF)", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    render(<CompareView model={buildComparison([fullResult(), fullResult()])} />);
    await userEvent.setup().click(screen.getByRole("button", { name: "Drukuj / zapisz jako PDF" }));
    expect(print).toHaveBeenCalledOnce();
    print.mockRestore();
  });

  it("komunikat o braku różnic, gdy filtr nic nie zostawia", async () => {
    const same = buildComparison([fullResult(), fullResult()]);
    const noDiff = { ...same, rows: same.rows.filter((row) => row.verdict === "same") };
    render(<CompareView model={noDiff} />);
    await userEvent.setup().click(screen.getByRole("checkbox", { name: "Pokaż tylko różnice" }));
    expect(screen.getByText("Brak różnic do pokazania.")).toBeInTheDocument();
  });

  it("dane częściowe są oznaczone", () => {
    const base = fullResult();
    const partial = { ...base, mpzp_zones: [], mpzp_status: { ...(base.mpzp_status ?? ({} as never)), status: "available" } } as typeof base;
    render(<CompareView model={buildComparison([base, partial])} />);
    expect(screen.getByTestId("compare-row-mpzp-summary")).toBeInTheDocument();
  });
});
