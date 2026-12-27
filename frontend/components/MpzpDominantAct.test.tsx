import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MpzpDocumentSelectionCard } from "@/components/MpzpDocumentSelectionCard";
import { MpzpSection } from "@/components/ResultMpzpSection";
import { buildComparison } from "@/lib/compare";
import { buildResultSummary } from "@/lib/resultSummary";
import type { AnalyzeResponse } from "@/lib/types";
import { DOMINANT_ACT, SELECTION_DOMINANT } from "@/test/mpzpDominantFixtures";
import { fullResult } from "@/test/summaryFixtures";

/** Wynik ze strefą z dokumentu (bez udziału) i wyborem aktu dominującego. */
function dominantResult(): AnalyzeResponse {
  const base = fullResult();
  return {
    ...base,
    completeness: null,
    mpzp_zones: [
      {
        ...base.mpzp_zones[0],
        assignment_method: "document_candidate",
        intersection_pct: null,
        intersection_area_sqm: null,
        is_dominant: false,
        max_building_height_m: 12,
      },
    ],
    mpzp_status: { ...base.mpzp_status!, channels: [], rejected_acts: [], document_selection: SELECTION_DOMINANT },
  };
}

describe("akt dominujący (ADR-036)", () => {
  it("karta wyboru pokazuje zastrzeżenie i nie nazywa aktu właściwym dla całej działki", () => {
    render(<MpzpDocumentSelectionCard selection={SELECTION_DOMINANT} />);

    expect(screen.getByTestId("document-selection-dominant")).toHaveTextContent(DOMINANT_ACT.message);
    expect(screen.getByTestId("document-selection-message")).toHaveTextContent("nie całą działkę");
    expect(screen.getByTestId("mpzp-document-selection")).toHaveTextContent("Akt, którego tekst odczytano (tylko część działki)");
    expect(screen.queryByText("Akt z tekstem właściwym")).toBeNull();
    expect(within(screen.getByTestId("mpzp-chain")).getByTestId("chain-text-act")).toHaveTextContent("odczytany tekst");
    expect(screen.getByTestId("mpzp-chain")).toHaveAttribute("open");
  });

  it("przy strefach jest to samo zastrzeżenie", () => {
    const result = dominantResult();
    render(<MpzpSection zones={result.mpzp_zones} discovery={null} acts={[]} status={result.mpzp_status!} />);

    expect(screen.getByTestId("mpzp-zones-dominant")).toHaveTextContent("Nie dotyczą pozostałych 1,74% działki");
  });

  it("podsumowanie i porównanie mówią, której części działki dotyczą wartości", () => {
    const result = dominantResult();
    const summary = buildResultSummary(result);
    expect(summary.unknown.map((item) => item.reason).join(" ")).toContain(DOMINANT_ACT.message);

    const model = buildComparison([result, { ...result, analysis_id: 99 }]);
    const height = model.rows.find((row) => row.id === "mpzp-height")!.cells[0];
    expect(height.text).toContain("tylko dla części działki objętej aktem XLI/366/09: 98,26%");
    expect(height.num).toBe(12);
  });

  it("bez reguły nic się nie zmienia", () => {
    const result = fullResult();
    render(<MpzpSection zones={result.mpzp_zones} discovery={null} acts={[]} status={result.mpzp_status ?? null} />);
    expect(screen.queryByTestId("mpzp-zones-dominant")).toBeNull();
  });
});
