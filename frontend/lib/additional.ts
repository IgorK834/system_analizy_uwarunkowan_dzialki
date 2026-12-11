import { label } from "@/lib/labels";
import type { AdditionalConstraintsResult, AdditionalStatus } from "@/lib/types";

const STATUS_LABELS: Record<AdditionalStatus, string> = {
  available: "dane odczytane lub obliczone",
  no_match: "brak przecięcia",
  no_coverage: "brak pokrycia",
  unavailable: "usługa niedostępna",
  unknown: "nie ustalono",
  research: "research — poza wnioskami",
};

const REASON_LABELS: Record<string, string> = {
  ADDITIONAL_CATEGORY_RESEARCH_ONLY: "brak potwierdzonego kontraktu źródła — klasy nie oceniano; brak oceny nie oznacza braku ograniczenia",
  ADDITIONAL_SOURCE_NOT_RUNNABLE: "źródło nie ma potwierdzonego kontraktu w katalogu — danych nie pobrano",
  ADDITIONAL_SERVICE_TIMEOUT: "usługa nie odpowiedziała w limicie czasu",
  ADDITIONAL_SERVICE_ERROR: "usługa zwróciła błąd",
  ADDITIONAL_CONTRACT_MISMATCH: "odpowiedź usługi nie spełnia oczekiwanego kontraktu",
  ADDITIONAL_NOT_APPLICABLE: "brak danych wejściowych do obliczenia klasy",
  ADDITIONAL_NO_COVERAGE: "działka leży poza zasięgiem źródła (np. atlasu geologiczno-inżynierskiego) — brak danych, nie „brak warunków”",
  ADDITIONAL_NO_STATION_IN_RADIUS: "brak stacji pomiarowej w promieniu — to nie oznacza czystego powietrza",
  ADDITIONAL_PARTIAL_COVERAGE: "źródło pokrywa tylko część działki",
  SUNLIGHT_SLOPE_UNAVAILABLE: "brak spadku i ekspozycji z NMT — bez współczynnika nachylenia (nie znaczy: teren płaski)",
  SUNLIGHT_ASPECT_DISPERSED: "ekspozycja rozproszona — bez współczynnika nachylenia",
  FEATURE_DISABLED: "funkcja wyłączona na serwerze",
  SECTION_NOT_RECORDED: "zapis sprzed sekcji — brak informacji",
  SNAPSHOT_SCHEMA_INVALID: "zapis sekcji nie spełnia kontraktu",
  UNEXPECTED_ERROR: "nieoczekiwany błąd",
};

export function additionalStatusLabel(status: AdditionalStatus | undefined): string {
  return STATUS_LABELS[status ?? "unknown"];
}

export function additionalReasonLabel(code: string | null | undefined): string | null {
  if (!code) return null;
  return REASON_LABELS[code] ?? label("reason", code);
}

export function additionalOrUnknown(value: AdditionalConstraintsResult | null | undefined): { categories: AdditionalConstraintsResult["categories"]; unknown: boolean } {
  return { categories: value?.categories ?? [], unknown: !value };
}

/** Godziny z minutami, np. 16,38 h → „16 h 23 min”; brak wartości to „nie określono”, nigdy 0. */
export function formatHours(hours: number | null | undefined): string {
  if (hours === null || hours === undefined) return "nie określono";
  let whole = Math.floor(hours);
  let minutes = Math.round((hours - whole) * 60);
  if (minutes === 60) {
    whole += 1;
    minutes = 0;
  }
  return `${whole} h ${String(minutes).padStart(2, "0")} min`;
}

export function formatRatio(value: number | null | undefined): string {
  if (value === null || value === undefined) return "nie określono";
  return value.toFixed(2).replace(".", ",");
}

export function formatSqm(value: number | null | undefined): string {
  if (value === null || value === undefined) return "nie określono";
  return `${value.toLocaleString("pl-PL", { maximumFractionDigits: 1 })} m²`;
}

const NOISE_INDICATORS: Record<string, string> = { Lden: "Lden (doba)", Lnight: "Lnight (noc)" };

/** Klasa hałasu, np. „70–74 dB”; brak granicy to „nie określono”, nigdy 0 dB. */
export function formatDbClass(low: number | null | undefined, high: number | null | undefined): string {
  if (low === null || low === undefined) return high !== null && high !== undefined ? `do ${high} dB` : "nie określono";
  return high !== null && high !== undefined ? `${low}–${high} dB` : `od ${low} dB`;
}

export function noiseIndicatorLabel(indicator: string): string {
  return NOISE_INDICATORS[indicator] ?? indicator;
}

/** Udział działki w procentach z jednym miejscem po przecinku. */
export function formatSharePct(value: number): string {
  return `${value.toFixed(1).replace(".", ",")}%`;
}
