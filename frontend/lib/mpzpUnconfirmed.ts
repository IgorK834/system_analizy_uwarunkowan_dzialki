import { label } from "@/lib/labels";
import { legalStatusLabel, precedenceLabel } from "@/lib/mpzpActs";
import { stepStateLabel } from "@/lib/mpzpChain";
import type { MpzpActLegalStatus, MpzpActPrecedence, MpzpChainStep } from "@/lib/types";

/**
 * Rejestr Urbanistyczny nie odpowiedział (albo odpowiedział niepełnie), więc nie sprawdzono, czy plan nie został
 * uchylony lub zastąpiony: akt, strefy i parametry są widoczne, ale nigdy jako potwierdzone. Te same brzmienia ma
 * raport PDF (`mpzp_texts.py`).
 */
export const UNCONFIRMED_CODE = "MPZP_RU_IN_FORCE_UNCONFIRMED";
export const UNCONFIRMED_NOTE = label("reason", UNCONFIRMED_CODE);
export const UNCONFIRMED_PRECEDENCE_LABEL = "wskazany przez źródła — obowiązywanie niepotwierdzone";
export const UNCONFIRMED_BINDING_LABEL =
  "obowiązujący według źródła — niepotwierdzone w Rejestrze Urbanistycznym";
export const UNCONFIRMED_STEP_STATE_LABEL = "data wejścia w życie minęła — obowiązywanie niepotwierdzone";
export const UNCONFIRMED_READY_LABEL = "Dokument i symbol strefy wskazane — obowiązywanie niepotwierdzone";
export const UNCONFIRMED_READY_MESSAGE =
  "Wybrano tekst aktu wskazanego przez źródła, ale nie potwierdzono, że obowiązuje na dzień analizy: Rejestr Urbanistyczny nie odpowiedział w pełni.";

export function isInForceUnconfirmed(codes: readonly string[] | null | undefined): boolean {
  return codes?.includes(UNCONFIRMED_CODE) ?? false;
}

export function legalStatusText(status: MpzpActLegalStatus, unconfirmed: boolean): string {
  return unconfirmed && status === "binding" ? UNCONFIRMED_BINDING_LABEL : legalStatusLabel(status);
}

export function precedenceText(precedence: MpzpActPrecedence, unconfirmed: boolean): string {
  return unconfirmed && precedence === "applies" ? UNCONFIRMED_PRECEDENCE_LABEL : precedenceLabel(precedence);
}

export function stepStateText(step: MpzpChainStep, unconfirmed: boolean): string {
  return unconfirmed && step.state === "in_force" ? UNCONFIRMED_STEP_STATE_LABEL : stepStateLabel(step);
}
