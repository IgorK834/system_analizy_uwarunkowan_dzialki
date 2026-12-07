import type {
  MpzpDescriptiveProvision,
  MpzpParameterStatus,
  MpzpParameterStatusCode,
  MpzpStatedValue,
  MpzpZoneResult,
} from "@/lib/types";

/**
 * Prezentacja kontraktu stanu parametrów strefy MPZP (ADR-035): każda para (strefa, parametr) ma status
 * i powód; ustalenia opisowe są listą z cytatem i stroną. Etykiety są spójne z raportem PDF.
 * Odpowiedzi sprzed kontraktu nie mają pól `parameter_statuses`/`descriptive_provisions` — wtedy nic
 * nie jest pokazywane ponad dotychczasową tabelę parametrów.
 */
export const STATUS_LABELS: Record<MpzpParameterStatusCode, string> = {
  stated: "podano w uchwale",
  not_stated_in_text: "nie podano w tekście sekcji strefy",
  on_drawing: "do sprawdzenia na rysunku planu",
  unresolved: "nierozstrzygnięte",
  not_checked: "nie sprawdzono",
};

export const PARAMETER_LABELS: Record<string, string> = {
  max_building_height_m: "Maksymalna wysokość zabudowy",
  max_storeys: "Maksymalna liczba kondygnacji",
  max_building_coverage_percent: "Maksymalny udział powierzchni zabudowy",
  min_biologically_active_percent: "Minimalny udział powierzchni biologicznie czynnej",
  min_intensity: "Minimalny wskaźnik intensywności zabudowy",
  max_intensity: "Maksymalny wskaźnik intensywności zabudowy",
  roof_angle_min_deg: "Minimalny kąt nachylenia dachu",
  roof_angle_max_deg: "Maksymalny kąt nachylenia dachu",
  setback_m: "Nieprzekraczalna linia zabudowy",
  parking_minimum: "Minimalna liczba miejsc postojowych",
  min_building_coverage_percent: "Minimalny udział powierzchni zabudowy",
  min_plot_area_m2: "Minimalna powierzchnia działki",
  max_retail_sales_area_m2: "Maksymalna powierzchnia sprzedaży",
};

export const PROVISION_LABELS: Record<string, string> = {
  primary_use: "Przeznaczenie podstawowe",
  supplementary_use: "Przeznaczenie uzupełniające",
  prohibition: "Zakaz",
  permission: "Dopuszczenie",
  environmental_restriction: "Ograniczenie środowiskowe",
  parking_requirement_descriptive: "Wymóg miejsc postojowych (opis)",
  roof_geometry: "Geometria dachu",
  large_retail_restriction: "Ograniczenie obiektów handlowych",
};

export function parameterLabel(name: string): string {
  return PARAMETER_LABELS[name] ?? name;
}

export function provisionLabel(kind: string): string {
  return PROVISION_LABELS[kind] ?? kind;
}

/** Wartość parametru z jednostką; liczby w zapisie polskim. */
export function statedValueText(value: MpzpStatedValue): string {
  const shown =
    typeof value.value === "number" ? value.value.toLocaleString("pl-PL") : (value.value ?? "brak");
  return value.unit ? `${shown} ${value.unit}` : String(shown);
}

/** Strefa niesie kontrakt stanu (odpowiedzi sprzed ADR-035 nie). */
export function hasContract(zone: MpzpZoneResult): boolean {
  return zone.parameter_statuses != null && zone.parameter_statuses.length > 0;
}

export type StatusSummary = Record<MpzpParameterStatusCode, number>;

export function summarizeStatuses(statuses: MpzpParameterStatus[]): StatusSummary {
  const summary: StatusSummary = {
    stated: 0,
    not_stated_in_text: 0,
    on_drawing: 0,
    unresolved: 0,
    not_checked: 0,
  };
  for (const item of statuses) summary[item.status] += 1;
  return summary;
}

/** Ustalenia opisowe posortowane wg strony (stabilnie: kolejność z parsera przy tej samej stronie). */
export function provisionsByPage(provisions: MpzpDescriptiveProvision[]): MpzpDescriptiveProvision[] {
  return provisions
    .map((item, index) => ({ item, index }))
    .sort(
      (a, b) =>
        (a.item.page_number ?? Number.MAX_SAFE_INTEGER) - (b.item.page_number ?? Number.MAX_SAFE_INTEGER) ||
        a.index - b.index,
    )
    .map(({ item }) => item);
}
