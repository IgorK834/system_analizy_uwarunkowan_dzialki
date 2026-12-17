import { label } from "@/lib/labels";
import type { PermitItem, PermitsResult, PermitsStatus } from "@/lib/types";

const STATUS_LABELS: Record<PermitsStatus, string> = {
  available: "dokumenty odczytane",
  no_match: "brak dokumentów działki w plikach GUNB",
  no_coverage: "nie dotyczy",
  unavailable: "źródło niedostępne",
  unknown: "nie ustalono",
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
  return label("reason", code);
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
