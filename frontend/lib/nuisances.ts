import { label } from "@/lib/labels";
import type { BdotContextStatus, NuisancesResult } from "@/lib/types";

/**
 * Prezentacja sekcji zagrożeń i uciążliwości (#319), spójna z raportem PDF. Sześć podsekcji ma osobne, rozłączne statusy;
 * brak wpisu, brak pokrycia, awaria źródła i zapis sprzed sekcji nigdy nie są opisywane jako „brak zagrożenia”. Azbest
 * pochodzi z bazy zasilanej przez gminy, więc brak wpisu nie dowodzi braku azbestu; odległości są zaokrąglone do 1 m
 * (obrysy kadastralne). Nieznana wielkość to „—”, nie 0.
 */
export const NUISANCES_DISCLAIMER =
  "Sekcja ma charakter informacyjny i nie jest opinią prawną, ekspertyzą ani zaświadczeniem. Hałas i jakość powietrza pochodzą z klas sekcji „Dodatkowe uwarunkowania” (mapy akustyczne 2017 obejmują tylko główne źródła i aglomeracje; stacje GIOŚ są punktami, a indeks jest stanem z chwili odczytu). Baza Azbestowa jest zasilana przez gminy: brak wpisu nie dowodzi braku azbestu, a wpis dotyczy całej działki albo budynku, nie wskazuje miejsca na działce. Obiektów uciążliwych, osiadania terenu i stagnacji wody nie sprawdzono (brak potwierdzonego kontraktu źródła). Żadna podsekcja nie oznacza braku zagrożenia, gdy nie ma wyniku.";

export const NUISANCES_STATUS_LABELS: Record<BdotContextStatus, string> = {
  available: "znaleziono hałas, stację powietrza albo wpis azbestu",
  no_match: "nic nie znaleziono (nie dowodzi braku zagrożenia)",
  no_coverage: "brak pokrycia źródłem",
  unavailable: "źródło niedostępne",
  unknown: "zapis sprzed tej sekcji albo nie ustalono — brak informacji",
};

export const NUISANCES_BLOCK_STATUS_LABELS: Record<BdotContextStatus, string> = {
  available: "znaleziono",
  no_match: "nie znaleziono w promieniu",
  no_coverage: "nie sprawdzono (brak pokrycia źródłem)",
  unavailable: "nie sprawdzono (źródło niedostępne)",
  unknown: "nie ustalono",
};

const STATUS_NOTES: Record<Exclude<BdotContextStatus, "available">, string> = {
  no_match: "W sprawdzonych podsekcjach nic nie znaleziono. To nie dowodzi braku zagrożenia.",
  no_coverage: "Źródła nie pokrywają działki — brak danych nie oznacza braku zagrożenia.",
  unavailable:
    "Nie udało się sprawdzić zagrożeń i uciążliwości (źródło niedostępne albo odpowiedź niezgodna z kontraktem). Wynik nie oznacza braku zagrożeń.",
  unknown: "Zapisany wynik pochodzi sprzed sekcji zagrożeń i uciążliwości. Brak informacji nie oznacza braku zagrożeń.",
};

export function nuisancesStatusNote(status: BdotContextStatus): string | null {
  return status === "available" ? null : (STATUS_NOTES[status] ?? STATUS_NOTES.unknown);
}

const FALLBACK_NOT_COVERED = ["pipes", "annual_air_model", "noise_local_sources"];

/** Wynik zastępczy dla odpowiedzi bez sekcji zagrożeń (zapis sprzed #319). */
export function nuisancesOrUnknown(value: NuisancesResult | null | undefined): NuisancesResult {
  return (
    value ?? {
      schema_version: "1.0",
      status: "unknown",
      reason_code: "SECTION_NOT_RECORDED",
      distance_reference: "parcel_polygon_to_record_polygon",
      distance_rounding_m: 1,
      noise: null,
      air_quality: null,
      asbestos: null,
      nuisance_objects: null,
      subsidence: null,
      water_stagnation: null,
      not_covered: FALLBACK_NOT_COVERED,
      interpretation_note: NUISANCES_DISCLAIMER,
      warnings: [],
    }
  );
}

export function nuisancesNotCoveredLabels(value: NuisancesResult): string[] {
  return value.not_covered.map((key) => label("nuisances_not_covered", key));
}

/** Odległość wpisu poza działką (zaokrąglona do 1 m); na działce „na działce”, brak wartości to „—”. */
export function asbestosDistanceText(relation: "on_parcel" | "nearby", distance: number | null): string {
  if (distance == null) return relation === "on_parcel" ? "na działce" : "—";
  return `ok. ${Math.round(distance)} m`;
}

/** Obrysy wpisów Bazy Azbestowej przycięte do promienia (GeoJSON Feature w WGS84) do warstwy mapy. */
export function nuisancesAsbestosFeatures(value: NuisancesResult | null | undefined): Array<Record<string, unknown>> {
  return (value?.asbestos?.items ?? [])
    .map((item) => item.geometry_geojson)
    .filter((feature): feature is Record<string, unknown> => Boolean(feature));
}
