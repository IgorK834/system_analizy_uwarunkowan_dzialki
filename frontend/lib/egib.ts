import { label } from "@/lib/labels";
import type { EgibResult, EgibStatus } from "@/lib/types";

const STATUS_LABELS: Record<EgibStatus, string> = {
  available: "dane odczytane",
  no_match: "usługa nie zwróciła rekordu działki",
  no_coverage: "brak pokrycia",
  unavailable: "usługa niedostępna",
  unknown: "nie ustalono",
};

const REASON_LABELS: Record<string, string> = {
  EGIB_CONTRACT_REQUIRED: "brak potwierdzonego kontraktu usługi WFS powiatu",
  EGIB_ATTRIBUTES_EMPTY: "usługa powiatu zna działkę, ale nie publikuje powierzchni ani klasoużytków",
  EGIB_PARCEL_NOT_IN_SERVICE: "usługa powiatu nie zwróciła rekordu tej działki",
  EGIB_POLYGON_NOT_A_PARCEL: "teren z wielokąta nie jest działką — brak identyfikatora do ewidencji",
  EGIB_SERVICE_TIMEOUT: "usługa powiatu nie odpowiedziała w limicie czasu",
  EGIB_SERVICE_ERROR: "usługa powiatu zwróciła błąd",
  EGIB_CONTRACT_MISMATCH: "odpowiedź usługi powiatu nie spełnia oczekiwanego kontraktu",
  SECTION_NOT_RECORDED: "zapis sprzed sekcji EGiB — brak informacji",
  SNAPSHOT_SCHEMA_INVALID: "zapis sekcji nie spełnia kontraktu",
  UNEXPECTED_ERROR: "nieoczekiwany błąd",
};

export function egibStatusLabel(status: EgibStatus | undefined, reason?: string | null): string {
  // Wielokąt użytkownika nie jest działką: sekcja „nie dotyczy”, a nie „brak kontraktu powiatu”.
  if (reason === "EGIB_POLYGON_NOT_A_PARCEL") return "nie dotyczy";
  return STATUS_LABELS[status ?? "unknown"];
}

export function egibReasonLabel(code: string | null | undefined): string | null {
  if (!code) return null;
  return REASON_LABELS[code] ?? label("reason", code);
}

/** Sekcja bez zapisu (starsza odpowiedź) jest „nie ustalono”, nigdy „brak użytku”. */
export function egibOrUnknown(value: EgibResult | null | undefined): Pick<EgibResult, "status" | "reason_code"> {
  return value ?? { status: "unknown", reason_code: "SECTION_NOT_RECORDED" };
}
