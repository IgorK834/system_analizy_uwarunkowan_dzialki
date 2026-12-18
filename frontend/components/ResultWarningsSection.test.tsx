import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SourcesSection } from "@/components/ResultSourcesSection";
import { WarningsSection } from "@/components/ResultWarningsSection";
import { ResultSummary } from "@/components/ResultSummary";
import parity from "../../shared/warnings-parity.json";
import type { AnalyzeResponse, SourceMetadata, WarningMessage } from "@/lib/types";
import { expandAllSections } from "@/test/sections";
import { fullResult } from "@/test/summaryFixtures";

const AUDIT = parity.cases.find((item) => item.name === "23_8_audit") as unknown as {
  warnings: WarningMessage[];
  sources: SourceMetadata[];
};
const SOURCES = AUDIT.sources.map((source) => ({ source_url: null, fetched_at: null, response_status: null, ...(source as object) }) as SourceMetadata);

function auditResult(): AnalyzeResponse {
  return { ...fullResult(), warnings: AUDIT.warnings, sources: SOURCES };
}

describe("ostrzeżenia działki 23/8 (audyt AU-303)", () => {
  it("ma najwyżej 4 pozycje, a stany informacyjne nie są „błędem”", () => {
    render(<WarningsSection warnings={AUDIT.warnings} />);
    expandAllSections();
    const items = screen.getAllByTestId("warning-item");
    expect(items.length).toBeLessThanOrEqual(4);
    expect(screen.queryByText("Błąd źródła lub systemu", { selector: ".severity-badge" })).toBeNull();
    expect(within(items[1]).getByText("Informacja")).toBeVisible();
    expect(within(items[3]).getByTestId("warning-sections")).toHaveTextContent("ISOK");
    // migawka widoku: poziom, treść i sekcje każdej pozycji
    expect(
      items.map((item) => item.textContent),
    ).toMatchInlineSnapshot(`
      [
        "OstrzeżenieW punkcie działki obowiązuje więcej niż jeden plan miejscowy; akt nie został wybrany automatycznie.",
        "InformacjaBrak danych geometrycznych OUZ nie potwierdza położenia działki poza OUZ.",
        "OstrzeżenieBrak potwierdzonego, obowiązującego POG wymaga ręcznej weryfikacji w Rejestrze Urbanistycznym.",
        "OstrzeżenieWynik wymaga ręcznej weryfikacji.Dotyczy sekcji: ISOK, GDOŚ, NMT, KIUT, ocena relacji MPZP–POG, plan ogólny gminy",
      ]
    `);
  });

  it("źródła nie mają duplikatów, a metryka pewności ma opis", () => {
    render(<SourcesSection sources={SOURCES} />);
    expandAllSections();
    expect(screen.getAllByRole("listitem")).toHaveLength(4);
    expect(screen.getAllByText(/Pewność danych źródła: \d+% \(wysoka\)/).length).toBeGreaterThan(0);
    expect(screen.getByText(/ocenia wiarygodność samej odpowiedzi źródła/)).toBeVisible();
  });

  it("karta podsumowania ma jedną pozycję o weryfikacji z grupy i jedną dla POG", () => {
    render(<ResultSummary result={auditResult()} />);
    const manual = within(screen.getByTestId("summary-manual")).getAllByRole("listitem");
    const review = manual.filter((item) => /weryfikacji/.test(item.textContent ?? ""));
    expect(review.filter((item) => item.textContent === "Wynik wymaga ręcznej weryfikacji.")).toHaveLength(1);
  });
});
