import { label } from "@/lib/labels";
import type { AccessibilityResult, AccessibilityStatus } from "@/lib/types";

const STATUS_LABELS: Record<AccessibilityStatus, string> = {
  available: "obliczono po sieci",
  no_match: "brak wyniku w zakresie",
  no_coverage: "brak sieci w otoczeniu startu",
  unavailable: "niedostępne",
  unknown: "nie ustalono",
};

const REASON_LABELS: Record<string, string> = {
  ACCESSIBILITY_CONTRACT_NOT_CONFIRMED:
    "źródło sieci (BDOT10k) nie jest potwierdzone w katalogu źródeł — nie uruchomiono żadnego modelu",
  ACCESSIBILITY_NO_NETWORK_COVERAGE:
    "brak aktywnego wydania BDOT10k w otoczeniu punktu startu — dostępności nie policzono (to nie jest brak usług)",
  ACCESSIBILITY_STOPS_NOT_IMPORTED: "przystanki nie są importowane (klasa BDOT10k) — kategoria niepoliczona, to nie jest brak przystanków",
  FEATURE_DISABLED: "sekcja wyłączona w konfiguracji",
  ACCESSIBILITY_NOT_APPLICABLE_NO_PARCEL: "brak punktu startu dla tego terenu",
  ACCESSIBILITY_START_NOT_SNAPPABLE: "punkt startu nie leży w zasięgu sieci dostępnej dla trybu",
  ACCESSIBILITY_NO_ROUTE: "brak połączenia po sieci z celem",
  ACCESSIBILITY_PROVIDER_ERROR: "źródło sieci nie odpowiedziało poprawnie albo wyczerpano limit zapytań",
  SECTION_NOT_RECORDED: "zapis sprzed sekcji — brak informacji",
  SNAPSHOT_SCHEMA_INVALID: "zapis sekcji nie spełnia kontraktu",
  UNEXPECTED_ERROR: "nieoczekiwany błąd",
};

export function accessibilityStatusLabel(status: AccessibilityStatus | undefined): string {
  return STATUS_LABELS[status ?? "unknown"];
}

export function accessibilityReasonLabel(code: string | null | undefined): string | null {
  if (!code) return null;
  return REASON_LABELS[code] ?? label("reason", code);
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
