import { fallbackLabel, label } from "@/lib/labels";
import type { MarketResult, MarketStatus } from "@/lib/types";

const STATUS_LABELS: Record<MarketStatus, string> = {
  available: "dane odczytane",
  no_match: "brak transakcji w zakresie zapytania",
  no_coverage: "brak pokrycia rejestru",
  unavailable: "usługa niedostępna",
  unknown: "nie ustalono",
};

const NON_MARKET_LABELS: Record<string, string> = {
  sprzedazBezprzetargowa: "sprzedaż bezprzetargowa",
  sprzedazPrzetargowa: "sprzedaż przetargowa",
  sprzedazWPostepowaniuEgzekucyjnym: "sprzedaż w postępowaniu egzekucyjnym",
  sprzedazNaCelPubliczny: "sprzedaż na cel publiczny",
  sprzedazZBonifikata: "sprzedaż z bonifikatą",
};

export function marketStatusLabel(status: MarketStatus | undefined): string {
  return STATUS_LABELS[status ?? "unknown"];
}

export function marketReasonLabel(code: string | null | undefined): string | null {
  if (!code) return null;
  return label("reason", code);
}

export function exclusionLabel(code: string): string {
  return label("reason", code);
}

export function nonMarketLabel(code: string): string {
  return NON_MARKET_LABELS[code] ?? fallbackLabel("default");
}

/** Sekcja bez zapisu (starsza odpowiedź) jest „nie ustalono”, nigdy „brak transakcji”. */
export function marketOrUnknown(value: MarketResult | null | undefined): Pick<MarketResult, "status" | "reason_code"> {
  return value ?? { status: "unknown", reason_code: "SECTION_NOT_RECORDED" };
}

/** Cena jednostkowa w PLN/m² bez miejsc po przecinku; brak wartości to „nie określono”, nigdy 0. */
export function formatUnitPrice(value: number | null | undefined): string {
  if (value === null || value === undefined) return "nie określono";
  return `${Math.round(value).toLocaleString("pl-PL")} PLN/m²`;
}

/** Powierzchnia zawsze w m² (jedna jednostka wyniku); brak wartości to „nie określono”, nigdy 0. */
export function formatAreaSqm(value: number | null | undefined): string {
  if (value === null || value === undefined) return "nie określono";
  return `${Math.round(value).toLocaleString("pl-PL")} m²`;
}

export function formatPeriod(start: string | null, end: string | null): string {
  if (!start || !end) return "nie określono";
  return start === end ? start : `${start} – ${end}`;
}

export function formatRadius(radiusM: number): string {
  return radiusM >= 1000 ? `${(radiusM / 1000).toLocaleString("pl-PL", { maximumFractionDigits: 1 })} km` : `${Math.round(radiusM)} m`;
}
