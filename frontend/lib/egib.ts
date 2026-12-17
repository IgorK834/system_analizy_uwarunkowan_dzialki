import { label } from "@/lib/labels";
import type { EgibResult, EgibStatus } from "@/lib/types";

const STATUS_LABELS: Record<EgibStatus, string> = {
  available: "dane odczytane",
  no_match: "usługa nie zwróciła rekordu działki",
  no_coverage: "brak pokrycia",
  unavailable: "usługa niedostępna",
  unknown: "nie ustalono",
};

export function egibStatusLabel(status: EgibStatus | undefined, reason?: string | null): string {
  // Wielokąt użytkownika nie jest działką: sekcja „nie dotyczy”, a nie „brak kontraktu powiatu”.
  if (reason === "EGIB_POLYGON_NOT_A_PARCEL") return "nie dotyczy";
  return STATUS_LABELS[status ?? "unknown"];
}

export function egibReasonLabel(code: string | null | undefined): string | null {
  if (!code) return null;
  return label("reason", code);
}

/** Sekcja bez zapisu (starsza odpowiedź) jest „nie ustalono”, nigdy „brak użytku”. */
export function egibOrUnknown(value: EgibResult | null | undefined): Pick<EgibResult, "status" | "reason_code"> {
  return value ?? { status: "unknown", reason_code: "SECTION_NOT_RECORDED" };
}
