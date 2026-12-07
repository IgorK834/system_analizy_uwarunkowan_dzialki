import type { MpzpChainAct, MpzpDocumentSelection, MpzpIndexRef, MpzpReferenceTrace } from "@/lib/types";

/** Stany wyboru dokumentu MPZP (ADR-036) w kształcie odpowiedzi API 3.3. */
function chainAct(overrides: Partial<MpzpChainAct> = {}): MpzpChainAct {
  return {
    label: "Uchwała IV/30/2024",
    resolution_number: "IV/30/2024",
    act_identifier: null,
    legal_status: "binding",
    precedence: "applies",
    effective_from: "2024-06-26",
    effective_to: null,
    sources: ["mpzp_ru"],
    text_document_url: "https://ru.example.pl/IV_30_2024.pdf",
    text_channel: "mpzp_ru",
    steps: [],
    reason_codes: [],
    is_text_act: false,
    ...overrides,
  };
}

function selection(overrides: Partial<MpzpDocumentSelection> = {}): MpzpDocumentSelection {
  return {
    chain_rule_version: "mpzp-act-chain/1.0",
    as_of: "2026-11-25",
    outcome: "ready",
    reason_code: null,
    reason_codes: [],
    message: null,
    chain_outcome: "single",
    text_act: "Uchwała IV/30/2024",
    document_url: "https://ru.example.pl/IV_30_2024.pdf",
    document_channel: "mpzp_ru",
    zone_symbols: ["MN.1"],
    zone_symbols_channel: "kimpzp",
    chain: [],
    ...overrides,
  };
}

export const SELECTION_READY_AMENDED: MpzpDocumentSelection = selection({
  reason_codes: ["MPZP_ACT_TEXT_MAY_BE_AMENDED"],
  chain: [
    chainAct({
      is_text_act: true,
      reason_codes: ["MPZP_ACT_TEXT_MAY_BE_AMENDED"],
      steps: [
        { role: "plan", resolution_number: "IV/30/2024", name: null, document_url: "https://ru.example.pl/IV_30_2024.pdf", effective_from: "2024-06-26", state: "in_force", channel: "mpzp_ru" },
        { role: "amendment", resolution_number: "LIV/467/2021", name: "Zmiana planu – etap I", document_url: "https://ru.example.pl/LIV_467_2021.pdf", effective_from: "2021-07-17", state: "in_force", channel: "mpzp_ru" },
        { role: "amendment", resolution_number: "XL/1/2030", name: null, document_url: null, effective_from: "2030-01-01", state: "not_yet_in_force", channel: "mpzp_ru" },
        { role: "repeal", resolution_number: "II/2/2020", name: null, document_url: null, effective_from: null, state: "date_unknown", channel: "mpzp_ru" },
      ],
    }),
  ],
});

export const SELECTION_KIMPZP_CHANNEL: MpzpDocumentSelection = selection({
  document_url: "http://mpzp.example.pl/uch.pdf",
  document_channel: "kimpzp",
  chain: [chainAct({ is_text_act: true, sources: ["kimpzp"], text_channel: "kimpzp", text_document_url: "http://mpzp.example.pl/uch.pdf" })],
});

export const SELECTION_CHAIN_UNRESOLVED: MpzpDocumentSelection = selection({
  outcome: "chain_unresolved",
  reason_code: "MPZP_ACT_CHAIN_UNRESOLVED",
  reason_codes: ["MPZP_ACT_CHAIN_UNRESOLVED"],
  chain_outcome: "unresolved",
  text_act: null,
  document_url: null,
  document_channel: null,
  zone_symbols: [],
  zone_symbols_channel: null,
  message: "Akty IV/30/2024 i 576/XLVII/2010 mogą się nakładać.",
  chain: [
    chainAct({ precedence: "unresolved", reason_codes: ["MPZP_ACT_OVERLAP_UNRESOLVED"] }),
    chainAct({ label: "Uchwała 576/XLVII/2010", resolution_number: "576/XLVII/2010", precedence: "unresolved", effective_from: "2010-08-24", sources: ["kimpzp"], text_channel: "kimpzp", text_document_url: "http://mpzp.example.pl/576.pdf" }),
  ],
});

export const SELECTION_COMPLEMENTARY: MpzpDocumentSelection = selection({
  outcome: "complementary_parts",
  reason_code: "MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS",
  reason_codes: ["MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS"],
  chain_outcome: "complementary_parts",
  text_act: null,
  document_url: null,
  document_channel: null,
  chain: [chainAct({ precedence: "complementary" }), chainAct({ label: "Uchwała 5/2001", precedence: "complementary" })],
});

export const SELECTION_WITHOUT_SYMBOL: MpzpDocumentSelection = selection({
  outcome: "document_without_symbol",
  reason_code: "MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL",
  reason_codes: ["MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL"],
  zone_symbols: [],
  zone_symbols_channel: null,
  chain: [chainAct({ is_text_act: true })],
});

export function indexRef(overrides: Partial<MpzpIndexRef> = {}): MpzpIndexRef {
  return {
    version_id: 17,
    value_id: 903,
    read_at: "2026-11-20T08:30:00Z",
    review_status: "auto",
    review_label: "odczyt automatyczny",
    document_sha256: "a".repeat(64),
    ...overrides,
  };
}

export const REFERENCE_TRACE: MpzpReferenceTrace = {
  role: "value_at_target",
  depth: 1,
  hops: [
    {
      address: "§ 11 ust. 2 pkt 8",
      from_quote: "wysokość zabudowy zgodnie z § 11 ust. 2 pkt 8",
      from_page: 14,
      to_quote: "maksymalna wysokość budynków mieszkalnych 9 m",
      to_page: 17,
    },
  ],
};
