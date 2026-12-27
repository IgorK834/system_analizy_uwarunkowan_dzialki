import { SELECTION_WITHOUT_SYMBOL } from "@/test/mpzpSelectionFixtures";
import type { MpzpDocumentSelection, MpzpDominantAct } from "@/lib/types";

/** Reguła aktu dominującego (ADR-036): komunikat w brzmieniu backendu. */
export const DOMINANT_ACT: MpzpDominantAct = {
  rule_version: "mpzp-dominant-act/1.0",
  threshold_pct: 95,
  act: "XLI/366/09",
  share_pct: 98.26,
  remaining_pct: 1.74,
  other_acts: [{ act: "XV/151/11", share_pct: 1.74 }],
  message:
    "Parametry MPZP dotyczą wyłącznie części działki objętej aktem XLI/366/09 (98,26% działki). Nie dotyczą pozostałych 1,74% działki. Inne akty na działce: XV/151/11 (1,74% działki) — sprawdź je dla ich części.",
};

export const SELECTION_DOMINANT: MpzpDocumentSelection = {
  ...SELECTION_WITHOUT_SYMBOL,
  outcome: "ready",
  reason_code: null,
  reason_codes: ["MPZP_DOMINANT_ACT_PARTIAL_COVERAGE"],
  chain_outcome: "complementary_parts",
  text_act: "XLI/366/09",
  dominant_act: DOMINANT_ACT,
};
