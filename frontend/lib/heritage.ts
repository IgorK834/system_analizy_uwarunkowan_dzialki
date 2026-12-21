import { label } from "@/lib/labels";
import type { BdotContextStatus, HeritageResult } from "@/lib/types";

/**
 * Prezentacja sekcji zabytków z rejestrów NID (#314), spójna z raportem PDF. Statusy są rozłączne: brak wyniku, awaria
 * usługi i zapis sprzed sekcji nigdy nie są opisywane jako „brak zabytków”; rejestr sprawdzany punktowo (WMS) jest zawsze
 * oznaczony jako orientacyjny.
 */
export const HERITAGE_DISCLAIMER =
  "Zestawienie obejmuje rejestry Narodowego Instytutu Dziedzictwa: Pomniki Historii i Światowe Dziedzictwo UNESCO (geometria z usługi WFS) oraz rejestr zabytków nieruchomych i archeologicznych (usługa WMS bez geometrii — sprawdzono wyłącznie wybrane punkty działki). Brak wyniku nie dowodzi braku ochrony. Gminna Ewidencja Zabytków, strefy ochrony konserwatorskiej w planie miejscowym i decyzje wojewódzkiego konserwatora zabytków mogą wprowadzać dodatkową ochronę — wymagają weryfikacji u właściwego konserwatora.";

export const HERITAGE_PROBE_NOTE =
  "Rejestry zabytków nieruchomych i archeologicznych są dostępne tylko jako usługa WMS: sprawdzono obiekty pod wybranymi punktami działki, więc obiekt leżący na działce poza tymi punktami mógł nie zostać znaleziony.";

export const HERITAGE_STATUS_LABELS: Record<BdotContextStatus, string> = {
  available: "znaleziono obiekty w rejestrach NID",
  no_match: "nic nie znaleziono w sprawdzonych rejestrach",
  no_coverage: "brak pokrycia",
  unavailable: "rejestry niedostępne",
  unknown: "zapis sprzed tej sekcji — brak informacji",
};

const HERITAGE_STATUS_NOTES: Record<Exclude<BdotContextStatus, "available">, string> = {
  no_match:
    "W sprawdzonych rejestrach nic nie znaleziono. Rejestr zabytków nieruchomych i archeologicznych sprawdzono tylko w wybranych punktach działki — wynik nie dowodzi braku ochrony.",
  no_coverage: "Brak pokrycia usługi — brak danych nie oznacza braku zabytków.",
  unavailable:
    "Przynajmniej jeden rejestr NID nie został sprawdzony (usługa niedostępna). Brak danych nie oznacza braku ochrony zabytków ani stanowisk archeologicznych.",
  unknown: "Analiza została zapisana przed dodaniem tej sekcji — brak informacji o zabytkach i ochronie archeologicznej.",
};

export function heritageStatusLabel(status: BdotContextStatus): string {
  return HERITAGE_STATUS_LABELS[status] ?? HERITAGE_STATUS_LABELS.unknown;
}

export function heritageStatusNote(status: BdotContextStatus): string | null {
  return status === "available" ? null : (HERITAGE_STATUS_NOTES[status] ?? HERITAGE_STATUS_NOTES.unknown);
}

export function heritageReasonLabel(code: string | null | undefined): string | null {
  return code ? label("reason", code) : null;
}

/** Wynik zastępczy dla odpowiedzi bez sekcji zabytków (zapis sprzed #314). */
export function heritageOrUnknown(value: HeritageResult | null | undefined): HeritageResult {
  return (
    value ?? {
      schema_version: "1.0",
      status: "unknown",
      reason_code: "SECTION_NOT_RECORDED",
      distance_reference: "parcel_polygon_to_heritage_geometry",
      radius_m: null,
      summary: null,
      objects: [],
      objects_truncated: false,
      registers: [],
      interpretation_note: HERITAGE_DISCLAIMER,
      probe_note: HERITAGE_PROBE_NOTE,
      source: null,
      probe_source: null,
      warnings: [],
    }
  );
}

/** Geometrie obiektów (GeoJSON Feature w WGS84) do warstwy mapy; rejestry WMS nie mają geometrii. */
export function heritageMapFeatures(value: HeritageResult | null | undefined): Array<Record<string, unknown>> {
  return (value?.objects ?? [])
    .map((item) => item.geometry_geojson)
    .filter((feature): feature is Record<string, unknown> => Boolean(feature));
}
