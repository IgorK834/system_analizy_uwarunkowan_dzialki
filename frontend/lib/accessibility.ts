import { label } from "@/lib/labels";
import type { AccessibilityResult, AccessibilityStatus } from "@/lib/types";

const STATUS_LABELS: Record<AccessibilityStatus, string> = {
  available: "obliczono po sieci",
  no_match: "brak wyniku w zakresie",
  no_coverage: "brak sieci w otoczeniu startu",
  unavailable: "niedostępne",
  unknown: "nie ustalono",
};

export function accessibilityStatusLabel(status: AccessibilityStatus | undefined): string {
  return STATUS_LABELS[status ?? "unknown"];
}

export function accessibilityReasonLabel(code: string | null | undefined): string | null {
  if (!code) return null;
  return label("reason", code);
}

export function accessibilityOrUnknown(
  value: AccessibilityResult | null | undefined,
): Pick<AccessibilityResult, "status" | "reason_code"> {
  return value ?? { status: "unknown", reason_code: "SECTION_NOT_RECORDED" };
}

/** Czas trasy w minutach; brak połączenia to „brak połączenia”, nigdy 0 min. */
export function formatDuration(seconds: number | null | undefined, reachable: boolean): string {
  if (!reachable || seconds === null || seconds === undefined) return "brak połączenia";
  return `${(seconds / 60).toFixed(1).replace(".", ",")} min`;
}

export function formatMeters(value: number | null | undefined): string {
  if (value === null || value === undefined) return "nie określono";
  return `${Math.round(value).toLocaleString("pl-PL")} m`;
}

export function formatSquareMeters(value: number): string {
  return `${Math.round(value).toLocaleString("pl-PL")} m²`;
}

const POI_CATEGORY_LABELS: Record<string, string> = {
  school: "szkoły i przedszkola",
  health: "opieka zdrowotna",
  shop: "handel i usługi",
  stop: "przystanki",
};

/** Cel trasy: nazwa, gdy źródło ją niesie; inaczej kategoria z podtypem (np. „szkoły i przedszkola — przedszkole”). */
export function poiLabel(route: { name: string | null; category: string; kind?: string | null }): string {
  if (route.name) return route.name;
  const category = POI_CATEGORY_LABELS[route.category] ?? route.category;
  return route.kind ? `${category} — ${route.kind}` : category;
}
