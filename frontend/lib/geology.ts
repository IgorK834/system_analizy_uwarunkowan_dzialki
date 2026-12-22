import { label } from "@/lib/labels";
import type { BdotContextStatus, GeologyResult } from "@/lib/types";

/**
 * Prezentacja sekcji geologii i wód podziemnych z PIG-PIB (#320), spójna z raportem PDF. Statusy są rozłączne: brak poligonu
 * mapy to brak pokrycia (nie „dobre warunki”), brak obiektów w promieniu nie dowodzi braku wody, a awaria usługi i zapis sprzed
 * sekcji nigdy nie są opisywane jako „brak ograniczeń”. Nieznana wielkość to „—”, nie 0.
 */
export const GEOLOGY_DISCLAIMER =
  "Warunki budowlane pochodzą z Przeglądowej mapy geologiczno-inżynierskiej Polski w skali 1:300 000 (arkusze z lat 1955–1958) — to wskazówka regionalna, nie opis gruntu działki. Obiekty hydrogeologiczne (CBDH) i otwory (CBDG) są punktami archiwalnymi: nie zawierają głębokości zwierciadła wody ani profilu litologicznego, a ich brak w promieniu nie dowodzi braku wody. Sekcja nie zastępuje dokumentacji geologiczno-inżynierskiej, badań podłoża ani opinii geotechnicznej.";

export const GEOLOGY_STATUS_LABELS: Record<BdotContextStatus, string> = {
  available: "znaleziono wydzielenia warunków budowlanych albo obiekty w promieniu",
  no_match: "nic nie znaleziono w promieniu (nie dowodzi braku wody)",
  no_coverage: "działka poza wydzieleniami mapy 1:300 000, bez obiektów w promieniu",
  unavailable: "źródło niedostępne",
  unknown: "zapis sprzed tej sekcji — brak informacji",
};

const STATUS_NOTES: Record<Exclude<BdotContextStatus, "available">, string> = {
  no_match: "W promieniu nie znaleziono obiektów hydrogeologicznych ani otworów. To nie dowodzi braku wody podziemnej.",
  no_coverage:
    "Działka leży poza wydzieleniami mapy geologiczno-inżynierskiej 1:300 000, więc warunków budowlanych nie opisano. Brak danych nie oznacza dobrych warunków gruntowych ani braku wody.",
  unavailable:
    "Nie udało się sprawdzić geologii (usługa PIG-PIB niedostępna albo odpowiedź niezgodna z kontraktem). Wynik nie oznacza dobrych warunków ani braku wody.",
  unknown: "Zapisany wynik pochodzi sprzed sekcji geologii. Brak informacji nie oznacza dobrych warunków gruntowych ani braku wody.",
};

export function geologyStatusNote(status: BdotContextStatus): string | null {
  return status === "available" ? null : (STATUS_NOTES[status] ?? STATUS_NOTES.unknown);
}

const FALLBACK_NOT_COVERED = [
  "smgp_surface_geology",
  "water_table_depth",
  "lithology_profile",
  "engineering_geology_large_scale",
];

/** Wynik zastępczy dla odpowiedzi bez sekcji geologii (zapis sprzed #320). */
export function geologyOrUnknown(value: GeologyResult | null | undefined): GeologyResult {
  return (
    value ?? {
      schema_version: "1.0",
      status: "unknown",
      reason_code: "SECTION_NOT_RECORDED",
      distance_reference: "parcel_polygon_to_point_object",
      radius_m: null,
      candidate_limit: null,
      conditions: null,
      objects: null,
      not_covered: FALLBACK_NOT_COVERED,
      interpretation_note: GEOLOGY_DISCLAIMER,
      source: null,
      warnings: [],
    }
  );
}

export function geologyNotCoveredLabels(value: GeologyResult): string[] {
  return value.not_covered.map((key) => label("geology_not_covered", key));
}

/** Punkty obiektów (GeoJSON Feature w WGS84) do warstwy mapy. */
export function geologyMapFeatures(value: GeologyResult | null | undefined): Array<Record<string, unknown>> {
  return (value?.objects?.items ?? [])
    .map((item) => item.geometry_geojson)
    .filter((feature): feature is Record<string, unknown> => Boolean(feature));
}
