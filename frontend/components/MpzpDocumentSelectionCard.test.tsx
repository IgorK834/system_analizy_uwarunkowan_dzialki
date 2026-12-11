import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { MpzpActsList } from "@/components/MpzpActsList";
import { MpzpDocumentSelectionCard } from "@/components/MpzpDocumentSelectionCard";
import { ResultPanel } from "@/components/ResultPanel";
import { buildAnalyzeResponse } from "@/test/fixtures";
import { MPZP_ACTS_CASES } from "@/test/mpzpActsFixtures";
import {
  SELECTION_CHAIN_UNRESOLVED,
  SELECTION_COMPLEMENTARY,
  SELECTION_KIMPZP_CHANNEL,
  SELECTION_READY_AMENDED,
  SELECTION_WITHOUT_SYMBOL,
} from "@/test/mpzpSelectionFixtures";
import type { MpzpActResult } from "@/lib/types";

describe("MpzpDocumentSelectionCard (ADR-036)", () => {
  it("nic nie renderuje bez pola (zapis sprzed MP-05)", () => {
    const { container } = render(<MpzpDocumentSelectionCard selection={undefined} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("wybrany akt: kanał Rejestru Urbanistycznego, symbole z KIMPZP, link tylko dla adresu zweryfikowanego", () => {
    const act = { ...MPZP_ACTS_CASES.available.mpzp_acts[0] } as MpzpActResult;
    act.document_url = "https://ru.example.pl/IV_30_2024.pdf";
    act.verified_links = ["document_url"];
    render(<MpzpDocumentSelectionCard selection={SELECTION_READY_AMENDED} acts={[act]} />);

    expect(screen.getByTestId("document-selection-text-act")).toHaveTextContent("Uchwała IV/30/2024");
    expect(screen.getByTestId("document-selection-channel")).toHaveTextContent("Rejestr Urbanistyczny");
    expect(screen.getByTestId("document-selection-symbols")).toHaveTextContent("MN.1 (KIMPZP)");
    expect(screen.getByRole("link", { name: /Otwórz tekst uchwały \(Rejestr Urbanistyczny\)/ })).toHaveAttribute(
      "href",
      "https://ru.example.pl/IV_30_2024.pdf",
    );
  });

  it("adres bez weryfikacji z backendu jest tekstem, a kanał KIMPZP jest nazwany", () => {
    render(<MpzpDocumentSelectionCard selection={SELECTION_KIMPZP_CHANNEL} />);
    expect(screen.getByTestId("document-selection-channel")).toHaveTextContent("KIMPZP");
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByTestId("document-selection-link")).toHaveTextContent("http://mpzp.example.pl/uch.pdf");
  });

  it("łańcuch z obowiązującymi zmianami: tekst bazowy może być nieaktualny, kroki mają stan na dzień analizy", () => {
    render(<MpzpDocumentSelectionCard selection={SELECTION_READY_AMENDED} />);

    expect(screen.getByTestId("document-selection-amended")).toHaveTextContent("wartości mogą być nieaktualne");
    expect(screen.getByTestId("document-selection-notes")).not.toHaveTextContent("MPZP_ACT_TEXT_MAY_BE_AMENDED");
    expect(screen.getByTestId("document-selection-notes").querySelector('[data-reason-code="MPZP_ACT_TEXT_MAY_BE_AMENDED"]')).not.toBeNull();
    const act = screen.getByTestId("mpzp-chain-act");
    expect(within(act).getByTestId("chain-text-act")).toHaveTextContent("tekst właściwy");
    expect(within(act).getByTestId("chain-act-amended")).toHaveTextContent("Obowiązujące zmiany planu: 1");
    const steps = within(act).getAllByTestId("mpzp-chain-step");
    expect(steps.map((step) => step.getAttribute("data-state"))).toEqual([
      "in_force",
      "in_force",
      "not_yet_in_force",
      "date_unknown",
    ]);
    expect(steps[1]).toHaveTextContent("Zmiana planu LIV/467/2021 — obowiązuje na dzień analizy (od 17.07.2021)");
    expect(steps[2]).toHaveTextContent("jeszcze nie obowiązuje");
    expect(steps[3]).toHaveTextContent("Uchylenie II/2/2020 — data wejścia w życie nieznana");
    expect(screen.queryByTestId("document-selection-symbols")).toBeInTheDocument();
  });

  it("łańcuch nierozstrzygnięty: żaden tekst nie jest wybrany, lista aktów jest rozwinięta", () => {
    render(<MpzpDocumentSelectionCard selection={SELECTION_CHAIN_UNRESOLVED} />);

    expect(screen.getByTestId("mpzp-document-selection")).toHaveAttribute("data-outcome", "chain_unresolved");
    expect(screen.getByTestId("document-selection-message")).toHaveTextContent("Łańcuch aktów nierozstrzygnięty");
    expect(screen.getByTestId("document-selection-message")).toHaveTextContent("Żaden tekst nie został wybrany po cichu");
    expect(screen.getByTestId("document-selection-text-act")).toHaveTextContent("nie wybrano");
    expect(screen.getByTestId("document-selection-channel")).toHaveTextContent("brak adresu tekstu");
    expect(screen.getByTestId("document-selection-backend-message")).toHaveTextContent("mogą się nakładać");
    expect(screen.getByTestId("document-selection-notes")).not.toHaveTextContent("MPZP_ACT_CHAIN_UNRESOLVED");
    expect(screen.getByTestId("document-selection-notes").querySelector('[data-reason-code="MPZP_ACT_CHAIN_UNRESOLVED"]')).not.toBeNull();
    expect(screen.getByTestId("mpzp-chain")).toHaveAttribute("open");
    expect(screen.getAllByTestId("mpzp-chain-act")).toHaveLength(2);
    expect(screen.queryByTestId("chain-text-act")).toBeNull();
    expect(screen.queryByTestId("document-selection-link")).toBeNull();
  });

  it("akty obejmujące różne części działki: brak jednego tekstu", () => {
    render(<MpzpDocumentSelectionCard selection={SELECTION_COMPLEMENTARY} />);
    expect(screen.getByTestId("document-selection-message")).toHaveTextContent("nie ma jednego tekstu dla całej działki");
    expect(screen.getByTestId("document-selection-notes")).not.toHaveTextContent("MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS");
    expect(screen.getByTestId("document-selection-notes").querySelector('[data-reason-code="MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS"]')).not.toBeNull();
  });

  it("dokument bez symbolu: uchwała znana, strefy działki nie ustalono", () => {
    render(<MpzpDocumentSelectionCard selection={SELECTION_WITHOUT_SYMBOL} />);

    expect(screen.getByTestId("document-selection-message")).toHaveTextContent(
      "Uchwała planu dla działki jest znana i podlinkowana, ale symbolu strefy działki nie ustalono",
    );
    expect(screen.getByTestId("document-selection-symbols")).toHaveTextContent("nie ustalono");
    expect(screen.getByTestId("document-selection-notes")).not.toHaveTextContent("MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL");
    expect(screen.getByTestId("document-selection-notes").querySelector('[data-reason-code="MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL"]')).not.toBeNull();
    expect(screen.getByTestId("document-selection-channel")).toHaveTextContent("Rejestr Urbanistyczny");
  });

  it("sekcja ma nazwę dla czytnika ekranu, a rozwinięcie łańcucha jest natywnym <details>", async () => {
    const user = userEvent.setup();
    render(<MpzpDocumentSelectionCard selection={SELECTION_READY_AMENDED} />);

    expect(screen.getByRole("region", { name: "Wybór dokumentu uchwały" })).toBeInTheDocument();
    const details = screen.getByTestId("mpzp-chain");
    expect(details).not.toHaveAttribute("open");
    const summary = within(details).getByText(/Akty w łańcuchu/);
    expect(summary.tagName).toBe("SUMMARY"); // natywne rozwinięcie: Tab + Enter/Spacja w przeglądarce
    await user.click(summary);
    expect(details).toHaveAttribute("open");
  });

  it("w sekcji MPZP wyniku: wybór dokumentu leży pod stanem i nie znika przy braku stref", () => {
    const value = MPZP_ACTS_CASES.ambiguous;
    render(
      <ResultPanel
        result={buildAnalyzeResponse({
          ...value,
          mpzp_status: { ...value.mpzp_status, document_selection: SELECTION_CHAIN_UNRESOLVED },
        })}
        map={null}
      />,
    );
    const section = screen.getByRole("region", { name: "Strefy MPZP" });
    expect(within(section).getByTestId("mpzp-document-selection")).toHaveAttribute("data-outcome", "chain_unresolved");
  });

  it("lista aktów pokazuje kanał adresu tekstu i uwagi z kodów aktu", () => {
    const act = {
      ...MPZP_ACTS_CASES.available.mpzp_acts[0],
      document_channel: "mpzp_ru",
      reason_codes: ["MPZP_ACT_NOT_IN_RU"],
    } as MpzpActResult;
    render(<MpzpActsList acts={[act]} />);
    expect(screen.getByTestId("mpzp-act-document-channel")).toHaveTextContent("Adres tekstu: Rejestr Urbanistyczny");
    expect(screen.getByTestId("mpzp-act-notes")).toHaveTextContent("gmina mogła go nie zasilić");
  });
});
