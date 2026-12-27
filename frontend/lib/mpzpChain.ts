import { hasLabel, label } from "@/lib/labels";
import type {
  MpzpActChannel, MpzpSymbolChannel,
  MpzpActResult,
  MpzpChainStep,
  MpzpDocumentSelection,
} from "@/lib/types";

/**
 * Prezentacja wyboru dokumentu MPZP (ADR-036): który akt jest tekstem właściwym, z jakiego kanału pochodzi
 * adres tekstu, łańcuch aktów (plan, zmiany, uchylenia) ze stanem na dzień analizy oraz komunikaty zatrzymania
 * toru. Komunikaty są stałe po stronie UI i mówią wprost, czego nie ustalono — brak wyboru nie jest „brakiem planu”.
 */
export const CHANNEL_LABELS: Record<MpzpActChannel | MpzpSymbolChannel, string> = {
  mpzp_ru: "Rejestr Urbanistyczny",
  kimpzp: "KIMPZP",
  municipal_wfs: "usługa planów miasta",
};

export function channelName(channel: MpzpActChannel | MpzpSymbolChannel | null | undefined): string | null {
  return channel ? (CHANNEL_LABELS[channel] ?? channel) : null;
}

export const OUTCOME_LABELS: Record<MpzpDocumentSelection["outcome"], string> = {
  ready: "Dokument i symbol strefy ustalone",
  document_without_symbol: "Uchwała znana, strefy działki nie ustalono",
  no_document: "Brak adresu tekstu uchwały",
  chain_unresolved: "Łańcuch aktów nierozstrzygnięty",
  complementary_parts: "Akty obejmują różne części działki",
  no_act: "Brak aktu MPZP na działce",
};

export const OUTCOME_MESSAGES: Record<MpzpDocumentSelection["outcome"], string> = {
  ready: "Wybrano akt, którego tekst jest właściwy na dzień analizy.",
  document_without_symbol:
    "Uchwała planu dla działki jest znana i podlinkowana, ale symbolu strefy działki nie ustalono (żadne źródło go nie podało). Parametrów nie odczytano — wskaż strefę na rysunku planu albo sprawdź uchwałę samodzielnie.",
  no_document:
    "Źródła wskazały plan, ale żadne nie podało adresu tekstu uchwały — parametrów nie odczytano.",
  chain_unresolved:
    "Na działce występuje kilka aktów, które mogą się nakładać, a dane nie rozstrzygają, który obowiązuje. Żaden tekst nie został wybrany po cichu — rozstrzygnij w uchwałach z listy poniżej.",
  complementary_parts:
    "Akty obejmują różne części działki, więc nie ma jednego tekstu dla całej działki. Parametrów nie odczytano — sprawdź uchwałę właściwą dla interesującej Cię części.",
  no_act: "Żaden kanał nie wskazał aktu MPZP, który mógłby obowiązywać na działce.",
};

export const DOMINANT_TEXT_ACT_LABEL = "Akt, którego tekst odczytano (tylko część działki)";
export const DOMINANT_READY_MESSAGE =
  "Wybrano tekst aktu obejmującego przeważającą część działki — nie całą działkę.";

/** Zastrzeżenie aktu dominującego dla każdego miejsca, które pokazuje parametry MPZP; `null` = nie dotyczy. */
export function dominantNote(status: { document_selection?: MpzpDocumentSelection | null } | null | undefined): string | null {
  return status?.document_selection?.dominant_act?.message ?? null;
}

/** Ton komunikatu: `ok` — informacja, `warn` — wymaga uwagi użytkownika. */
export function outcomeTone(outcome: MpzpDocumentSelection["outcome"]): "ok" | "warn" {
  return outcome === "ready" ? "ok" : "warn";
}

export function reasonCodeNote(code: string): string | null {
  return hasLabel("reason", code) ? label("reason", code) : null;
}

const ROLE_LABELS: Record<MpzpChainStep["role"], string> = {
  plan: "Plan",
  amendment: "Zmiana planu",
  repeal: "Uchylenie",
};

const STEP_STATE_LABELS: Record<MpzpChainStep["state"], string> = {
  in_force: "obowiązuje na dzień analizy",
  not_yet_in_force: "jeszcze nie obowiązuje",
  ended: "utracił moc",
  date_unknown: "data wejścia w życie nieznana",
};

export function stepRoleLabel(role: MpzpChainStep["role"]): string {
  return ROLE_LABELS[role] ?? role;
}

export function stepStateLabel(step: MpzpChainStep): string {
  if (step.role === "repeal" && step.state === "in_force") return "obowiązuje na dzień analizy";
  return STEP_STATE_LABELS[step.state] ?? step.state;
}

/** Zmiany planu, które obowiązują albo mają nieznaną datę — tekst bazowy może być przez nie zmieniony. */
export function activeAmendments(steps: MpzpChainStep[]): MpzpChainStep[] {
  return steps.filter(
    (step) => step.role === "amendment" && (step.state === "in_force" || step.state === "date_unknown"),
  );
}

/** Akt z tekstem właściwym ma obowiązujące zmiany albo kod `MPZP_ACT_TEXT_MAY_BE_AMENDED`. */
export function textMayBeAmended(selection: MpzpDocumentSelection): boolean {
  if (selection.reason_codes.includes("MPZP_ACT_TEXT_MAY_BE_AMENDED")) return true;
  return selection.chain.some(
    (act) =>
      act.is_text_act &&
      (act.reason_codes.includes("MPZP_ACT_TEXT_MAY_BE_AMENDED") || activeAmendments(act.steps).length > 0),
  );
}

/** Kanał adresu tekstu aktu z listy aktów (`document_channel`) jako tekst do wyświetlenia. */
export function documentChannelText(act: Pick<MpzpActResult, "document_channel" | "document_url">): string | null {
  if (!act.document_url) return null;
  const name = channelName(act.document_channel);
  return name ? `Adres tekstu: ${name}` : null;
}
