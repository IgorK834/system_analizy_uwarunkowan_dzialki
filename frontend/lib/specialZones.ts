import { label } from "@/lib/labels";
import type { BdotContextStatus, SpecialZonesResult } from "@/lib/types";

/**
 * Prezentacja sekcji stref ochronnych i ograniczeń specjalnych (#322), spójna z raportem PDF. Cztery podwarstwy mają osobne,
 * rozłączne statusy; brak wpisu, brak pokrycia, awaria źródła i zapis sprzed sekcji nigdy nie są opisywane jako „brak
 * ograniczenia”. Położenie to pasmo tolerancji ±10 m, odległości są zaokrąglone do 10 m (nigdy 0), a pola ani udziału
 * przecięcia nie ma — mapy źródłowe są w skali 1:10 000 lub mniejszej. Nieznana wielkość to „—”, nie 0.
 */
export const SPECIAL_ZONES_DISCLAIMER =
  "Sekcja ma charakter informacyjny i nie jest opinią prawną, decyzją ani zaświadczeniem. Granice obszarów CPK pochodzą z załączników aktów prawnych (skala załączników nie jest podana w usłudze), a cmentarze z BDOT10k (szczegółowość mapy 1:10 000); obrys działki z EGiB jest wielokrotnie dokładniejszy, więc położenie jest pasmem tolerancji ±10 m, odległości są zaokrąglone do 10 m, a pola ani udziału przecięcia nie podajemy. Rejestr uzdrowisk Ministra Zdrowia wskazuje gminy, nie granice stref A, B i C. Terenów zamkniętych nie sprawdzono (oficjalna warstwa Geoportalu została wycofana). Brak wpisu w którejkolwiek podwarstwie nie dowodzi braku ograniczenia.";

export const SPECIAL_ZONES_STATUS_LABELS: Record<BdotContextStatus, string> = {
  available: "znaleziono obszar CPK, cmentarz albo wpis rejestru uzdrowisk",
  no_match: "nic nie znaleziono (nie dowodzi braku ograniczenia)",
  no_coverage: "brak pokrycia źródłem",
  unavailable: "źródło niedostępne",
  unknown: "zapis sprzed tej sekcji albo nie ustalono — brak informacji",
};

export const SPECIAL_ZONES_BLOCK_STATUS_LABELS: Record<BdotContextStatus, string> = {
  available: "znaleziono",
  no_match: "nie znaleziono w promieniu",
  no_coverage: "nie sprawdzono (brak pokrycia źródłem)",
  unavailable: "nie sprawdzono (źródło niedostępne)",
  unknown: "nie ustalono",
};

const STATUS_NOTES: Record<Exclude<BdotContextStatus, "available">, string> = {
  no_match: "W sprawdzonych podwarstwach nic nie znaleziono. To nie dowodzi braku ograniczenia.",
  no_coverage: "Źródło nie pokrywa działki — brak danych nie oznacza braku ograniczenia.",
  unavailable:
    "Nie udało się sprawdzić stref ochronnych (źródło niedostępne albo odpowiedź niezgodna z kontraktem). Wynik nie oznacza braku ograniczeń.",
  unknown: "Zapisany wynik pochodzi sprzed sekcji stref ochronnych. Brak informacji nie oznacza braku ograniczeń.",
};

export function specialZonesStatusNote(status: BdotContextStatus): string | null {
  return status === "available" ? null : (STATUS_NOTES[status] ?? STATUS_NOTES.unknown);
}

const FALLBACK_NOT_COVERED = [
  "closed_areas",
  "spa_zone_boundaries",
  "aviation_zones",
  "cemetery_sanitary_zones_from_plans",
  "water_intake_protection_zones",
];

/** Wynik zastępczy dla odpowiedzi bez sekcji stref ochronnych (zapis sprzed #322). */
export function specialZonesOrUnknown(value: SpecialZonesResult | null | undefined): SpecialZonesResult {
  return (
    value ?? {
      schema_version: "1.0",
      status: "unknown",
      reason_code: "SECTION_NOT_RECORDED",
      distance_reference: "parcel_polygon_to_zone_boundary",
      positional_tolerance_m: 10,
      distance_rounding_m: 10,
      cpk: null,
      cemeteries: null,
      spa: null,
      closed_areas: null,
      not_covered: FALLBACK_NOT_COVERED,
      interpretation_note: SPECIAL_ZONES_DISCLAIMER,
      warnings: [],
    }
  );
}

export function specialZonesNotCoveredLabels(value: SpecialZonesResult): string[] {
  return value.not_covered.map((key) => label("special_zones_not_covered", key));
}

/** Odległość poza pasem tolerancji (zaokrąglona do 10 m); w pasie „w pasie ±10 m”, brak wartości to „—”. */
export function specialZoneDistanceText(relation: "within_or_near" | "outside", distance: number | null): string {
  if (distance == null) return relation === "within_or_near" ? "w pasie ±10 m" : "—";
  return `ok. ${Math.round(distance)} m`;
}

type Feature = Record<string, unknown>;

function featuresOf(items: Array<{ geometry_geojson: Record<string, unknown> | null }> | undefined): Feature[] {
  return (items ?? [])
    .map((item) => item.geometry_geojson)
    .filter((feature): feature is Feature => Boolean(feature));
}

/** Obszary CPK przycięte do promienia (GeoJSON Feature w WGS84) do warstwy mapy. */
export function specialZonesCpkFeatures(value: SpecialZonesResult | null | undefined): Feature[] {
  return featuresOf(value?.cpk?.items);
}

/** Cmentarze BDOT10k przycięte do promienia (GeoJSON Feature w WGS84) do warstwy mapy. */
export function specialZonesCemeteryFeatures(value: SpecialZonesResult | null | undefined): Feature[] {
  return featuresOf(value?.cemeteries?.items);
}

/** Warstwa WFS CPK -> rodzaj obszaru; nazwa techniczna warstwy nie trafia do interfejsu. */
const CPK_LAYER_KIND: Record<string, string> = {
  Zakazy_inwestycyjne_sz: "pre_emption",
  Zakazy_inwestycyjne: "investment_ban",
  Prawo_wykonywania_badan: "survey_right",
  Plany_Rezerwacji_Terenu: "reservation_plan",
};

export function cpkLayerKind(layer: string): string | null {
  return CPK_LAYER_KIND[layer] ?? null;
}
