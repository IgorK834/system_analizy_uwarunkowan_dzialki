import { fallbackLabel, label } from "@/lib/labels";
import type { MarketResult, MarketStatus } from "@/lib/types";

const STATUS_LABELS: Record<MarketStatus, string> = {
  available: "dane odczytane",
  no_match: "brak transakcji w zakresie zapytania",
  no_coverage: "brak pokrycia rejestru",
  unavailable: "usługa niedostępna",
  unknown: "nie ustalono",
};

const REASON_LABELS: Record<string, string> = {
  MARKET_CONTRACT_REQUIRED: "brak potwierdzonego kontraktu źródła w katalogu",
  MARKET_NO_COVERAGE: "usługa nie ma transakcji tego powiatu",
  MARKET_NOT_APPLICABLE_NO_PARCEL: "teren z wielokąta nie ma identyfikatora działki — nie wiadomo, którego powiatu dotyczy",
  MARKET_NO_TRANSACTIONS_IN_SCOPE: "w jawnym oknie czasu i promieniu rejestr nie zawiera transakcji tego rodzaju",
  MARKET_SAMPLE_TOO_SMALL: "próba jest za mała, by pokazać statystyki",
  MARKET_RESULT_LIMIT_EXCEEDED: "zbyt wiele transakcji w zakresie — zawęź promień; nie liczono statystyk z uciętej próby",
  MARKET_SERVICE_TIMEOUT: "usługa nie odpowiedziała w limicie czasu",
  MARKET_SERVICE_ERROR: "usługa zwróciła błąd",
  MARKET_CONTRACT_MISMATCH: "odpowiedź usługi nie spełnia oczekiwanego kontraktu",
  MARKET_AREA_UNIT_MISMATCH: "jednostka powierzchni w odpowiedzi nie zgadza się z geometrią — nie liczono cen",
  FEATURE_DISABLED: "funkcja wyłączona na serwerze",
  SECTION_NOT_RECORDED: "zapis sprzed sekcji rynku — brak informacji",
  SNAPSHOT_SCHEMA_INVALID: "zapis sekcji nie spełnia kontraktu",
  UNEXPECTED_ERROR: "nieoczekiwany błąd",
};

const EXCLUSION_LABELS: Record<string, string> = {
  MARKET_PARTIAL_SHARE: "udział ułamkowy (cena nie dotyczy całej nieruchomości)",
  MARKET_NO_DENOMINATOR_AREA: "brak powierzchni właściwej dla rodzaju",
  MARKET_NO_PROPERTY_PRICE: "brak ceny nieruchomości",
  MARKET_RIGHT_NOT_OWNERSHIP: "prawo inne niż własność (np. użytkowanie wieczyste)",
  MARKET_UNIT_WITH_APPURTENANT_PREMISES: "lokal z pomieszczeniami przynależnymi (cena obejmuje także je)",
  MARKET_NOT_FREE_MARKET: "transakcja poza wolnym rynkiem",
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
  return REASON_LABELS[code] ?? label("reason", code);
}

export function exclusionLabel(code: string): string {
  return EXCLUSION_LABELS[code] ?? fallbackLabel("default");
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
