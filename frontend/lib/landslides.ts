import type { BdotContextStatus, LandslidesResult } from "@/lib/types";

const STATUS_NOTES: Record<Exclude<BdotContextStatus, "available">, string> = {
  no_match:
    "W gminie objętej opracowaniem SOPO nie znaleziono stref osuwisk ani terenów zagrożonych w sprawdzonym promieniu. To nie dowodzi braku osuwiska.",
  no_coverage:
    "Gmina działki nie ma opracowania SOPO na liście usługi, więc osuwisk nie sprawdzono. Brak danych nie oznacza braku osuwiska.",
  unavailable:
    "Nie udało się sprawdzić osuwisk (usługa PIG-PIB niedostępna albo odpowiedź niezgodna z kontraktem). Wynik nie oznacza braku osuwiska.",
  unknown: "Zapisany wynik pochodzi sprzed sekcji osuwisk. Brak informacji nie oznacza braku osuwisk.",
};

export const LANDSLIDES_DISCLAIMER =
  "Dane SOPO10k (PIG-PIB) mają skalę opracowania 1:10 000 (dokładność graficzna ok. 10 m w terenie) i charakter orientacyjny. Obrys działki pochodzi z EGiB i jest wielokrotnie dokładniejszy, a opis usługi PIG-PIB odradza łączenie SOPO z danymi o znacznie większej dokładności — dlatego nie podajemy pola ani udziału przecięcia, a położenie jest pasmem: „w zasięgu lub w pasie niepewności mapy (±10 m)” albo „poza pasmem”, z odległością zaokrągloną do 10 m. Wynik nie jest oceną stateczności zbocza ani zagrożenia osuwiskowego działki i nie zastępuje dokumentacji geologiczno-inżynierskiej ani opinii geotechnicznej. Brak strefy w promieniu nie dowodzi braku osuwiska. Wykorzystanie danych wymaga zacytowania autorów opracowań (geoportal.pgi.gov.pl/SOPO/cytowanie).";

export const LANDSLIDES_STATUS_LABELS: Record<BdotContextStatus, string> = {
  available: "w promieniu znaleziono strefy osuwisk lub tereny zagrożone",
  no_match: "nic nie znaleziono w promieniu (nie dowodzi braku osuwiska)",
  no_coverage: "gmina poza opracowaniem SOPO",
  unavailable: "źródło niedostępne",
  unknown: "zapis sprzed tej sekcji — brak informacji",
};

export function landslidesStatusNote(status: BdotContextStatus): string | null {
  return status === "available" ? null : (STATUS_NOTES[status] ?? STATUS_NOTES.unknown);
}

/** Wynik zastępczy dla odpowiedzi bez sekcji osuwisk (zapis sprzed #315). */
export function landslidesOrUnknown(value: LandslidesResult | null | undefined): LandslidesResult {
  return (
    value ?? {
      schema_version: "1.1",
      status: "unknown",
      reason_code: "SECTION_NOT_RECORDED",
      distance_reference: "parcel_polygon_to_landslide_zone_boundary",
      radius_m: null,
      candidate_limit: null,
      summary: null,
      items: [],
      items_truncated: false,
      parcel_in_register: null,
      search_area_within_coverage: null,
      communes: [],
      interpretation_note: LANDSLIDES_DISCLAIMER,
      source: null,
      warnings: [],
    }
  );
}

/** Strefy do warstwy mapy (GeoJSON w WGS84). */
export function landslideMapFeatures(value: LandslidesResult | null | undefined): Array<Record<string, unknown>> {
  return (value?.items ?? [])
    .map((item) => item.geometry_geojson)
    .filter((feature): feature is Record<string, unknown> => Boolean(feature));
}
