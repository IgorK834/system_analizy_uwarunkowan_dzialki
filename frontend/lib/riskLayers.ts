/**
 * Warstwy mapy dla sekcji ryzyka (Task 24.11): strefy zalewowe (`flood`) i formy ochrony przyrody (`nature`).
 *
 * Geometrię niosą wyłącznie pozycje `risks[]` (przecięcie albo obiekt w promieniu wyszukiwania); sekcje
 * `risk_sections[]` mają tylko odległości bez geometrii. Etykieta cechy na mapie powstaje z pól strukturalnych
 * i wspólnego słownika (`shared/labels.pl.json`), a stan warstwy zachowuje rozłączność statusów: sekcja niedostępna
 * (`unavailable`/`error`/`unknown`) nigdy nie jest pokazywana jak „brak obiektów w promieniu”.
 */
import { capitalizeFirst, hasLabel, label, term } from "@/lib/labels";
import type { LayerState, RiskResult, RiskSectionName, RiskSectionResult } from "@/lib/types";

/** Tytuł pozycji ryzyka: etykieta typu ryzyka (albo formy ochrony) ze wspólnego słownika, nie surowy kod. */
export function riskTitle(item: RiskResult): string {
  const category = hasLabel("risk_type", item.risk_type) || !item.protection_type ? "risk_type" : "protection_type";
  return capitalizeFirst(label(category, category === "risk_type" ? item.risk_type : item.protection_type));
}

/** Sekcja pozycji: jawne pole `section`, a dla zapisów sprzed BK-303 typ ryzyka (powódź albo przyroda). */
export function riskSectionOf(item: RiskResult): RiskSectionName {
  if (item.section) return item.section;
  return item.risk_type === "flood" || item.risk_type === "flood_zone" ? "flood" : "nature";
}

/** Odległość od działki; dodatnia poniżej 5 cm nie jest drukowana jako „0 m”. */
export function gapText(distance: number): string {
  return `${gapNumber(distance)} m`;
}

function gapNumber(distance: number): string {
  if (distance > 0 && distance < 0.05) return "mniej niż 0,1";
  return distance.toLocaleString("pl-PL", { maximumFractionDigits: 1 });
}

function distanceText(distance: number | null | undefined): string | null {
  if (distance == null) return null;
  if (distance <= 0) return term("map_label_intersects");
  const text = distance < 10 ? gapNumber(distance) : distance.toLocaleString("pl-PL", { maximumFractionDigits: 0 });
  return `${text} ${term("map_label_distance_suffix")}`;
}

/** Tekst etykiety cechy: tytuł (+ nazwa formy ochrony) i odległość od działki albo „przecina działkę”. */
export function riskMapLabel(item: RiskResult): string {
  const title = item.name ? `${riskTitle(item)}: ${item.name}` : riskTitle(item);
  const distance = distanceText(item.proximity_status === "intersection" ? 0 : item.distance_m);
  return distance ? `${title} · ${distance}` : title;
}

function asFeature(item: RiskResult): Record<string, unknown> | null {
  const geometry = item.geometry_geojson;
  if (!geometry || geometry.type !== "Feature") return geometry ?? null;
  const properties = (geometry.properties as Record<string, unknown> | null | undefined) ?? {};
  return { ...geometry, properties: { ...properties, map_label: riskMapLabel(item) } };
}

/** Cechy GeoJSON jednej sekcji z etykietą w `properties.map_label`; pozycje bez geometrii są pomijane. */
export function riskMapFeatures(items: RiskResult[], section: RiskSectionName): Array<Record<string, unknown>> {
  return items
    .filter((item) => riskSectionOf(item) === section)
    .map(asFeature)
    .filter((feature): feature is Record<string, unknown> => Boolean(feature));
}

export type RiskLayerInfo = {
  hasGeometry: boolean;
  /** Kod w kategorii `map_layer_note`, gdy warstwy nie ma; `null`, gdy jest geometria. */
  noteCode: string | null;
  /** Stan warstwy (BK-406) pokazywany tekstem tylko wtedy, gdy sekcja jest niedostępna albo nieustalona. */
  state: LayerState | null;
};

/** Czy sekcja ma geometrię do narysowania i — jeśli nie — dlaczego (bez utożsamiania awarii z brakiem obiektów). */
export function riskLayerInfo(
  section: RiskSectionName,
  items: RiskResult[],
  sections: RiskSectionResult[],
): RiskLayerInfo {
  const own = items.filter((item) => riskSectionOf(item) === section);
  if (own.some((item) => item.geometry_geojson)) return { hasGeometry: true, noteCode: null, state: null };
  const result = sections.find((entry) => entry.section === section);
  if (!result) {
    return { hasGeometry: false, noteCode: own.length > 0 ? "risk_no_geometry" : "risk_not_checked", state: null };
  }
  if (result.status === "unavailable" || result.status === "error") {
    return { hasGeometry: false, noteCode: "risk_unavailable", state: "error" };
  }
  if (result.status === "unknown") return { hasGeometry: false, noteCode: "risk_unknown", state: "partial" };
  const none = result.relation === "none_within_radius" || result.relation === "no_match";
  return {
    hasGeometry: false,
    noteCode: none && own.length === 0 ? "risk_none_within_radius" : "risk_no_geometry",
    state: null,
  };
}
