import { label } from "@/lib/labels";
import type { PermitItem, PermitsResult, PermitsStatus } from "@/lib/types";

const STATUS_LABELS: Record<PermitsStatus, string> = {
  available: "dokumenty odczytane",
  no_match: "brak dokumentów działki w plikach GUNB",
  no_coverage: "nie dotyczy",
  unavailable: "źródło niedostępne",
  unknown: "nie ustalono",
};

const REASON_LABELS: Record<string, string> = {
  PERMITS_CONTRACT_NOT_CONFIRMED:
    "kanał plików GUNB nie jest potwierdzony w katalogu źródeł — źródła nie odczytano; to nie jest brak pozwoleń",
  PERMITS_PARTITION_NOT_IMPORTED:
    "plik GUNB dla tego województwa nie został zaimportowany — pokrycie nieznane; to nie jest brak pozwoleń",
  PERMITS_NO_DOCUMENTS_FOR_PARCEL:
    "w zaimportowanych plikach GUNB nie ma dokumentów tej działki — to nie oznacza braku pozwoleń (zob. ograniczenia)",
  PERMITS_STORE_UNAVAILABLE: "baza zaimportowanych plików jest niedostępna — nie ustalono; to nie jest brak pozwoleń",
  FEATURE_DISABLED: "sekcja wyłączona w konfiguracji",
  PERMITS_NOT_APPLICABLE_NO_PARCEL: "teren z wielokąta nie ma identyfikatora działki — nie ma po czym szukać pozwoleń",
  SECTION_NOT_RECORDED: "zapis sprzed sekcji — brak informacji",
  SNAPSHOT_SCHEMA_INVALID: "zapis sekcji nie spełnia kontraktu",
  UNEXPECTED_ERROR: "nieoczekiwany błąd",
};

const METHOD_LABELS: Record<PermitItem["match_method"], string> = {
  parcel_id: "zgodny identyfikator działki (pewne)",
  address_candidate: "zgodny adres (kandydat, niepewne)",
  geometry_candidate: "lokalizacja przecina działkę (kandydat, niepewne)",
};

export function permitsStatusLabel(status: PermitsStatus | undefined, reason?: string | null): string {
  if (reason === "PERMITS_NOT_APPLICABLE_NO_PARCEL") return "nie dotyczy";
  return STATUS_LABELS[status ?? "unknown"];
}

export function permitsReasonLabel(code: string | null | undefined): string | null {
  if (!code) return null;
  return REASON_LABELS[code] ?? label("reason", code);
}

export function matchMethodLabel(method: PermitItem["match_method"]): string {
  return METHOD_LABELS[method];
}

export function permitsOrUnknown(value: PermitsResult | null | undefined): Pick<PermitsResult, "status" | "reason_code"> {
  return value ?? { status: "unknown", reason_code: "SECTION_NOT_RECORDED" };
}

/** Kubatura w m³; brak wartości to „nie określono”, nigdy 0. */
export function formatVolumeM3(value: number | null | undefined): string {
  if (value === null || value === undefined) return "nie określono";
  return `${Math.round(value).toLocaleString("pl-PL")} m³`;
}

/** Nazwa pliku zbiorczego z datą stanu (Last-Modified) — pokrycie wyniku jest jawne. */
export function coverageDate(stamp: string | null | undefined): string {
  return stamp ? stamp.slice(0, 10) : "nie określono";
}
