import type { AreaPartLayer, PolygonGeometry } from "@/lib/types";

/** Limity terenu złożonego (AU-211) — te same co w backendzie (`app/schemas/area.py`). */
export const AREA_LIMITS = {
  minParcels: 2,
  maxParcels: 20,
  maxVertices: 500,
  maxAreaHa: 100,
} as const;

/** Wzorzec identyfikatora wpisywanego w panelu wyszukiwania (spójny z zakładką pojedynczej działki). */
export const PARCEL_IDENTIFIER_PATTERN = /^[0-9._/]+$/;

export type LonLat = [number, number];

/** Komunikat błędu dla nowego identyfikatora dodawanego do terenu albo `null`, gdy można go dodać. */
export function validateNewParcel(value: string, existing: readonly string[]): string | null {
  const identifier = value.trim();
  if (identifier.length < 5 || !PARCEL_IDENTIFIER_PATTERN.test(identifier)) {
    return "Wpisz co najmniej 5 znaków. Dozwolone są cyfry oraz znaki: kropka, podkreślenie i ukośnik.";
  }
  if (existing.includes(identifier)) return "Ta działka jest już na liście.";
  if (existing.length >= AREA_LIMITS.maxParcels) {
    return `Teren może składać się z najwyżej ${AREA_LIMITS.maxParcels} działek.`;
  }
  return null;
}

/** Wielokąt GeoJSON (WGS84, lon/lat) z kolejnych punktów rysowania; pierścień jest zamykany. */
export function polygonFromPoints(points: readonly LonLat[]): PolygonGeometry {
  return { type: "Polygon", coordinates: [[...points, points[0]].map(([lon, lat]) => [lon, lat] as LonLat)] };
}

type Plane = [number, number];

/** Rzut równoodległościowy wokół środka — wystarczający do wstępnej kontroli pola i samoprzecięć w skali działek. */
function toPlane(points: readonly LonLat[]): Plane[] {
  const lat0 = points.reduce((sum, [, lat]) => sum + lat, 0) / points.length;
  const lon0 = points.reduce((sum, [lon]) => sum + lon, 0) / points.length;
  const kx = 111_320 * Math.cos((lat0 * Math.PI) / 180);
  const ky = 110_574;
  return points.map(([lon, lat]) => [(lon - lon0) * kx, (lat - lat0) * ky]);
}

/** Przybliżone pole wielokąta w hektarach (do wczesnego ostrzeżenia; rozstrzyga backend w EPSG:2180). */
export function approximateAreaHa(points: readonly LonLat[]): number {
  if (points.length < 3) return 0;
  const plane = toPlane(points);
  let twice = 0;
  for (let i = 0; i < plane.length; i += 1) {
    const [x1, y1] = plane[i];
    const [x2, y2] = plane[(i + 1) % plane.length];
    twice += x1 * y2 - x2 * y1;
  }
  return Math.abs(twice) / 2 / 10_000;
}

function orientation(a: Plane, b: Plane, c: Plane): number {
  const value = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  return Math.abs(value) < 1e-9 ? 0 : value > 0 ? 1 : -1;
}

function onSegment(a: Plane, b: Plane, p: Plane): boolean {
  return (
    Math.min(a[0], b[0]) - 1e-9 <= p[0] && p[0] <= Math.max(a[0], b[0]) + 1e-9 &&
    Math.min(a[1], b[1]) - 1e-9 <= p[1] && p[1] <= Math.max(a[1], b[1]) + 1e-9
  );
}

function segmentsIntersect(p1: Plane, p2: Plane, p3: Plane, p4: Plane): boolean {
  const o1 = orientation(p1, p2, p3);
  const o2 = orientation(p1, p2, p4);
  const o3 = orientation(p3, p4, p1);
  const o4 = orientation(p3, p4, p2);
  if (o1 !== o2 && o3 !== o4) return true;
  return (
    (o1 === 0 && onSegment(p1, p2, p3)) || (o2 === 0 && onSegment(p1, p2, p4)) ||
    (o3 === 0 && onSegment(p3, p4, p1)) || (o4 === 0 && onSegment(p3, p4, p2))
  );
}

/** Czy obrys (zamykany) przecina sam siebie — krawędzie sąsiednie stykają się tylko w wspólnym wierzchołku. */
export function hasSelfIntersection(points: readonly LonLat[]): boolean {
  const plane = toPlane(points);
  const count = plane.length;
  for (let i = 0; i < count; i += 1) {
    const a1 = plane[i];
    const a2 = plane[(i + 1) % count];
    for (let j = i + 1; j < count; j += 1) {
      const adjacent = j === i + 1 || (i === 0 && j === count - 1);
      if (adjacent) continue;
      if (segmentsIntersect(a1, a2, plane[j], plane[(j + 1) % count])) return true;
    }
  }
  return false;
}

/** Komunikat, dlaczego narysowany obrys nie może jeszcze zostać przeanalizowany, albo `null`, gdy może. */
export function validateDraft(points: readonly LonLat[]): string | null {
  if (points.length < 3) return "Narysuj co najmniej 3 wierzchołki.";
  if (points.length > AREA_LIMITS.maxVertices) {
    return `Wielokąt ma ${points.length} wierzchołków; limit to ${AREA_LIMITS.maxVertices}.`;
  }
  if (hasSelfIntersection(points)) {
    return "Obrys przecina sam siebie — cofnij punkt albo narysuj go od nowa.";
  }
  const area = approximateAreaHa(points);
  if (area > AREA_LIMITS.maxAreaHa) {
    return `Obszar ma około ${area.toLocaleString("pl-PL", { maximumFractionDigits: 1 })} ha; limit to ${AREA_LIMITS.maxAreaHa} ha.`;
  }
  return null;
}

const LAYER_REASONS: Record<string, string> = {
  ZONES_NOT_ESTABLISHED: "stref nie ustalono",
  ZONES_WITHOUT_GEOMETRY: "strefy bez geometrii wektorowej — rozbicia nie wyznaczono",
  SECTION_NOT_AVAILABLE: "sekcja niedostępna",
  BREAKDOWN_FAILED: "obliczenie rozbicia nie powiodło się",
  BREAKDOWN_NOT_COMPUTED: "rozbicia nie wyliczono",
};

/** Tekst rozbicia warstwy na część terenu; brak rozbicia nigdy nie jest pokazany jako zerowy udział. */
export function partLayerText(layer: AreaPartLayer): string {
  if (layer.status === "available") {
    return layer.zones
      .map((zone) => `${zone.symbol ?? "bez symbolu"} ${zone.share_pct.toLocaleString("pl-PL", { maximumFractionDigits: 2 })}%`)
      .join("; ");
  }
  if (layer.status === "no_match") return "żadna ustalona strefa nie obejmuje części";
  const reason = layer.reason_code ? (LAYER_REASONS[layer.reason_code] ?? layer.reason_code) : "brak powodu";
  return `nie ustalono — ${reason}`;
}
