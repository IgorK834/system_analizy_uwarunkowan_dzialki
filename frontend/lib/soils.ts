import { label } from "@/lib/labels";
import type { BdotContextStatus, SoilsResult } from "@/lib/types";

/**
 * Prezentacja sekcji gleb z Mapy glebowo-rolniczej GUGiK (#321), spójna z raportem PDF. Statusy są rozłączne: brak konturu w zasięgu
 * opracowania nie dowodzi braku gleb, punkty poza zasięgiem to brak pokrycia, a awaria usługi i zapis sprzed sekcji nigdy nie są
 * opisywane jako „brak ograniczeń”. Sekcja jest punktowa: bez pola, udziału procentowego i odległości (dane archiwalne, mała skala).
 */
export const SOILS_DISCLAIMER =
  "Kontury glebowe pochodzą z Mapy glebowo-rolniczej GUGiK (usługa WMS Geoportalu). To dane archiwalne, w części wektoryzowane z map z lat 60.–70. (rok stanu w polu „aktualność”), sprawdzane w wybranych punktach działki: obecność konturu jest faktem, ale granice wydzieleń, pola ani udziały nie są podawane, a kontur leżący na działce poza punktami próbkowania mógł nie zostać wskazany. Kody kompleksu i typu gleby podano bez interpretacji (opis w legendzie usługi); sekcja nie ocenia żyzności ani klasy bonitacyjnej (EGiB) i nie zastępuje badania gruntu.";

export const SOILS_STATUS_LABELS: Record<BdotContextStatus, string> = {
  available: "znaleziono kontury glebowe pod punktami próbkowania działki",
  no_match: "punkty w zasięgu opracowania, ale bez konturu (nie dowodzi braku gleb)",
  no_coverage: "punkty działki poza zasięgiem opracowania mapy glebowo-rolniczej",
  unavailable: "źródło niedostępne",
  unknown: "zapis sprzed tej sekcji — brak informacji",
};

const STATUS_NOTES: Record<Exclude<BdotContextStatus, "available">, string> = {
  no_match: "W sprawdzonych punktach działki usługa nie wskazała konturu glebowego. To nie dowodzi braku gleb ani braku ograniczeń.",
  no_coverage:
    "Punkty działki leżą poza zasięgiem opracowania mapy glebowo-rolniczej, więc gleb nie opisano. Brak danych nie oznacza braku gleb.",
  unavailable:
    "Nie udało się sprawdzić gleb (usługa GUGiK niedostępna albo odpowiedź niezgodna z kontraktem). Wynik nie oznacza braku gleb ani braku ograniczeń.",
  unknown: "Zapisany wynik pochodzi sprzed sekcji gleb. Brak informacji nie oznacza braku gleb.",
};

export function soilsStatusNote(status: BdotContextStatus): string | null {
  return status === "available" ? null : (STATUS_NOTES[status] ?? STATUS_NOTES.unknown);
}

const FALLBACK_NOT_COVERED = ["fertility_assessment", "egib_soil_classes", "soil_profile", "complex_dictionary", "climate"];

/** Wynik zastępczy dla odpowiedzi bez sekcji gleb (zapis sprzed #321). */
export function soilsOrUnknown(value: SoilsResult | null | undefined): SoilsResult {
  return (
    value ?? {
      schema_version: "1.0",
      status: "unknown",
      reason_code: "SECTION_NOT_RECORDED",
      points_total: null,
      points_checked: null,
      probe_method: "wms_point_probe",
      contours: [],
      not_covered: FALLBACK_NOT_COVERED,
      interpretation_note: SOILS_DISCLAIMER,
      source: null,
      warnings: [],
    }
  );
}

export function soilsNotCoveredLabels(value: SoilsResult): string[] {
  return value.not_covered.map((key) => label("soils_not_covered", key));
}

export function soilCodes(values: string[]): string {
  return values.length > 0 ? values.join(", ") : "—";
}
