import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MpzpSection } from "@/components/ResultMpzpSection";
import { UNCONFIRMED_CODE, UNCONFIRMED_NOTE } from "@/lib/mpzpUnconfirmed";
import { buildResultSummary } from "@/lib/resultSummary";
import { buildAnalyzeResponse } from "@/test/fixtures";
import { MPZP_ACTS_CASES } from "@/test/mpzpActsFixtures";
import { GORA_KALWARIA_DISCOVERY } from "@/test/mpzpDiscoveryFixtures";
import { SELECTION_READY_AMENDED } from "@/test/mpzpSelectionFixtures";
import type { MpzpActResult, MpzpStatus, MpzpZoneResult } from "@/lib/types";

/** Rejestr Urbanistyczny nie odpowiedział (#359): akt i strefa zostają, ale nie jako potwierdzone. Dane syntetyczne. */
const base = MPZP_ACTS_CASES.available;

function scenario(codes: string[]) {
  const act: MpzpActResult = {
    ...base.mpzp_acts[0],
    legal_status: "binding",
    precedence: "applies",
    reason_codes: codes,
  };
  const selection = {
    ...SELECTION_READY_AMENDED,
    reason_codes: codes,
    chain: SELECTION_READY_AMENDED.chain.map((item) => ({ ...item, reason_codes: codes })),
  };
  const status: MpzpStatus = {
    ...base.mpzp_status,
    status: "available",
    reason_codes: codes,
    document_selection: selection,
  };
  const zone = {
    zone_symbol: "1MN",
    assignment_method: "document_candidate",
    intersection_pct: null,
    intersection_area_sqm: null,
    touches_boundary: false,
    is_dominant: false,
    manual_review_required: true,
    parameters: [],
    source: base.mpzp_status.channels[0].source,
  } as unknown as MpzpZoneResult;
  return { act, status, zone };
}

function view(codes: string[]) {
  const { act, status, zone } = scenario(codes);
  const discovery = GORA_KALWARIA_DISCOVERY;
  render(<MpzpSection zones={[zone]} acts={[act]} status={status} discovery={discovery} />);
}

describe("MPZP przy awarii Rejestru Urbanistycznego", () => {
  it("zastrzeżenie stoi przy stanie, strefie, akcie, wyborze dokumentu i akcie z KIMPZP", () => {
    view([UNCONFIRMED_CODE]);

    expect(screen.getByTestId("mpzp-status")).toHaveClass("mpzp-status-warn");
    expect(screen.getByTestId("zone-unconfirmed")).toHaveTextContent(UNCONFIRMED_NOTE);
    expect(screen.getByTestId("mpzp-discovery-unconfirmed")).toHaveTextContent(UNCONFIRMED_NOTE);
    const act = screen.getByTestId("mpzp-act");
    expect(act).toHaveTextContent("obowiązywanie niepotwierdzone");
    expect(act).not.toHaveTextContent("obowiązuje na działce");
    const card = screen.getByTestId("mpzp-document-selection");
    expect(card).toHaveTextContent("Dokument i symbol strefy wskazane — obowiązywanie niepotwierdzone");
    expect(card).not.toHaveTextContent("Wybrano akt, którego tekst jest właściwy");
    expect(card).not.toHaveTextContent("tekst właściwy");
    expect(card).not.toHaveTextContent("obowiązuje na dzień analizy (od");
    expect(screen.getByTestId("chain-text-act")).toHaveTextContent("odczytany tekst");
  });

  it("odpowiedź RU bez awarii nie dostaje zastrzeżenia", () => {
    view([]);

    expect(screen.queryByTestId("zone-unconfirmed")).toBeNull();
    expect(screen.queryByTestId("mpzp-discovery-unconfirmed")).toBeNull();
    expect(screen.getByTestId("mpzp-status")).toHaveClass("mpzp-status-ok");
    expect(screen.getByTestId("mpzp-act")).toHaveTextContent("obowiązuje na działce");
    expect(screen.getByTestId("mpzp-document-selection")).toHaveTextContent("tekst właściwy");
  });

  it("podsumowanie wyniku mówi o niepotwierdzeniu obok strefy i obok samego aktu", () => {
    const { act, status, zone } = scenario([UNCONFIRMED_CODE]);
    const mpzpText = (zones: MpzpZoneResult[]) =>
      JSON.stringify(
        buildResultSummary(buildAnalyzeResponse({ mpzp_zones: zones, mpzp_acts: [act], mpzp_status: status })),
      );

    // Podsumowanie zaczyna zdanie wielką literą.
    expect(mpzpText([zone]).toLowerCase()).toContain(UNCONFIRMED_NOTE.toLowerCase());
    expect(mpzpText([]).toLowerCase()).toContain(UNCONFIRMED_NOTE.toLowerCase());
  });
});
