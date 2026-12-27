/**
 * Porównanie 2–3 zapisanych analiz działek obok siebie (#350, AU-504).
 *
 * Wszystko jest wyprowadzane z istniejących odpowiedzi `AnalyzeResponse` — bez zmiany kontraktu API i bez oceny
 * punktowej („która działka lepsza” nie jest rozstrzygane). Reguły czytania (zasady domenowe projektu):
 *  - brak danych ≠ brak ograniczenia: sekcja bez wyniku (`no_coverage`, `unavailable`, `unknown`, brak pola w zapisie,
 *    sekcja uznana za brakującą przez status nagłówkowy) jest komórką „brak danych” z powodem — nigdy „brak ograniczeń”;
 *  - `null` ≠ 0: nieustalona wartość liczbowa jest „brak danych”, nie zerem; zero wyświetlamy tylko, gdy źródło je podało;
 *  - różnica między wartością a brakiem wartości NIE jest liczona liczbowo: wiersz pokazuje „brak danych”, a nie
 *    „+X” ani „−X”; różnice liczbowe powstają tylko między dwiema wartościami podanymi przez źródła;
 *  - wynik źródła „nie znaleziono” (`no_match`) jest wynikiem (stan „none”), ale też nie jest liczbą — nie wchodzi do
 *    różnicy liczbowej z wartością.
 */
import { buildResultSummary, type SummaryTopic } from "@/lib/resultSummary";
import { label as codeLabel } from "@/lib/labels";
import type {
  AnalyzeResponse,
  BdotContextStatus,
  MpzpZoneResult,
  RiskSectionName,
  SectionQualityKey,
} from "@/lib/types";

/** Najmniej i najwięcej porównywanych działek. */
export const MIN_COMPARED = 2;
export const MAX_COMPARED = 3;

/**
 * value — wartość ze źródła; partial — część ustalona, część nie (np. akt jest znany, symbol strefy nie);
 * none — źródło odpowiedziało, że nie znalazło obiektów (nie liczba, nie „brak danych”); missing — brak danych.
 */
export type CellState = "value" | "partial" | "none" | "missing";

export type CompareCell = {
  state: CellState;
  /** Tekst do pokazania; dla `missing` — powód braku danych. */
  text: string;
  /** Wartość liczbowa do różnicy; tylko dla `value`. null ≠ 0. */
  num: number | null;
  unit: string | null;
};

export type RowKind = "text" | "number" | "info";

/**
 * same — wszystkie komórki ustalone i równe; different — ustalone i różne; incomplete — część komórek bez danych
 * (różnica jest „brak danych”, nie liczbą); no_data — żadna komórka nie ma danych; info — wiersz opisowy bez oceny.
 */
export type RowVerdict = "same" | "different" | "incomplete" | "no_data" | "info";

export type CompareRow = {
  id: string;
  group: CompareGroupId;
  label: string;
  kind: RowKind;
  cells: CompareCell[];
  verdict: RowVerdict;
  /** Różnica względem pierwszej działki (komórka 0 jest pusta): tekst „+1,5 m” albo „brak danych”; tylko dla `number`. */
  deltas: (string | null)[];
};

export type CompareGroupId = "parcel" | "mpzp" | "pog" | "risks" | "terrain" | "road" | "surroundings";

export const GROUP_TITLES: Record<CompareGroupId, string> = {
  parcel: "Działka",
  mpzp: "Plan miejscowy (MPZP)",
  pog: "Plan ogólny gminy (POG)",
  risks: "Ryzyka",
  terrain: "Teren",
  road: "Droga",
  surroundings: "Otoczenie i rejestry",
};

export const GROUP_ORDER: CompareGroupId[] = ["parcel", "mpzp", "pog", "risks", "terrain", "road", "surroundings"];

export type CompareModel = {
  headings: string[];
  rows: CompareRow[];
  /** Liczba wierszy, w których działki się różnią albo któraś nie ma danych — pomoc w nawigacji, nie ocena. */
  differenceCount: number;
};

const NUMBER = new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 2 });
const SIGNED = new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 2, signDisplay: "exceptZero" });
const EPSILON = 1e-6;

export const MISSING_TEXT = "brak danych";

const NOT_RESTRICTION_NOTE = "brak wyniku nie oznacza braku ograniczeń";

function missing(reason: string): CompareCell {
  return { state: "missing", text: reason || MISSING_TEXT, num: null, unit: null };
}

function textCell(text: string): CompareCell {
  return { state: "value", text, num: null, unit: null };
}

function none(text: string): CompareCell {
  return { state: "none", text, num: null, unit: null };
}

function numberCell(value: number | null | undefined, unit: string, reasonWhenNull: string): CompareCell {
  if (value == null || !Number.isFinite(value)) return missing(reasonWhenNull);
  return { state: "value", text: `${NUMBER.format(value)} ${unit}`.trim(), num: value, unit };
}

function reasonText(code: string | null | undefined): string {
  return code ? codeLabel("reason", code) : "przyczyna nieustalona";
}

/** Sekcja uznana przez status nagłówkowy (AU-104) za brakującą — jej wynik nie może być pokazany jako ustalony. */
function gateReason(result: AnalyzeResponse, section: SectionQualityKey): string | null {
  const row = result.completeness?.sections.find((item) => item.section === section);
  if (row?.state !== "missing") return null;
  const reasons = row.reason_codes.map((code) => codeLabel("reason", code));
  return `${reasons.length > 0 ? reasons.join("; ") : "przyczyna nieustalona"} (status nagłówkowy analizy)`;
}

// --- Etykiety działek ---

export function parcelHeading(result: AnalyzeResponse, index: number): string {
  const id = result.parcel?.parcel_identifier;
  return id ? id : `Działka ${String.fromCharCode(65 + index)} (identyfikator nieustalony)`;
}

// --- Wiersze tekstowe z karty podsumowania (AU-301): jedna logika statusów dla widoku wyniku i porównania ---

const SUMMARIES = new WeakMap<AnalyzeResponse, ReturnType<typeof buildResultSummary>>();

function summaryOf(result: AnalyzeResponse): ReturnType<typeof buildResultSummary> {
  let model = SUMMARIES.get(result);
  if (!model) {
    model = buildResultSummary(result);
    SUMMARIES.set(result, model);
  }
  return model;
}

function summaryCell(result: AnalyzeResponse, topic: SummaryTopic): CompareCell {
  const model = summaryOf(result);
  const known = model.known.find((line) => line.topic === topic);
  const unknown = model.unknown.filter((item) => item.id === topic || item.id === `${topic}-unknown`);
  const unknownText = unknown.map((item) => item.reason).join("; ");
  if (known && unknown.length > 0) {
    return { state: "partial", text: `${known.text}; nie ustalono: ${unknownText}`, num: null, unit: null };
  }
  if (known) return textCell(known.text);
  return missing(unknownText || MISSING_TEXT);
}

// --- MPZP ---

function dominantZone(result: AnalyzeResponse): { zone: MpzpZoneResult | null; count: number } {
  const zones = result.mpzp_zones.filter((zone) => !zone.touches_boundary);
  if (zones.length === 0) return { zone: null, count: 0 };
  const flagged = zones.find((zone) => zone.is_dominant);
  if (flagged) return { zone: flagged, count: zones.length };
  // Bez ustalonych udziałów (np. symbol ręczny) nie wybieramy „dominującej” strefy z kilku — to byłby domysł.
  return { zone: zones.length === 1 ? zones[0] : null, count: zones.length };
}

/** Powód, dla którego parametrów strefy nie wolno pokazać jako ustalonych (albo null, gdy strefa jest ustalona). */
function mpzpGap(result: AnalyzeResponse): string | null {
  const gate = gateReason(result, "mpzp");
  if (gate) return gate;
  const { zone, count } = dominantZone(result);
  if (zone) return null;
  if (count > 1) return "kilka stref bez ustalonego udziału — strefa dominująca nieustalona";
  const cell = summaryCell(result, "mpzp");
  return cell.state === "missing" ? cell.text : "strefa MPZP nieustalona";
}

function zoneParameterCell(
  result: AnalyzeResponse,
  pick: (zone: MpzpZoneResult) => number | null,
  unit: string,
): CompareCell {
  const gap = mpzpGap(result);
  if (gap) return missing(gap);
  const zone = dominantZone(result).zone as MpzpZoneResult;
  return partialParcel(result, numberCell(pick(zone), unit, "parametr nieustalony w planie (null, nie 0)"));
}

/** Wartość z tekstu aktu dominującego dotyczy tylko części działki — komórka porównania musi to mówić. */
function partialParcel(result: AnalyzeResponse, cell: CompareCell): CompareCell {
  const dominant = result.mpzp_status?.document_selection?.dominant_act;
  if (!dominant || cell.state !== "value") return cell;
  return { ...cell, text: `${cell.text} (tylko dla części działki objętej aktem ${dominant.act}: ${NUMBER.format(dominant.share_pct)}%)` };
}

function mpzpRows(): RowSpec[] {
  return [
    { id: "mpzp-summary", group: "mpzp", label: "Ustalenie MPZP", kind: "text", cell: (r) => summaryCell(r, "mpzp") },
    {
      id: "mpzp-zone",
      group: "mpzp",
      label: "Strefa dominująca",
      kind: "text",
      cell: (r) => {
        const gap = mpzpGap(r);
        return gap ? missing(gap) : partialParcel(r, textCell((dominantZone(r).zone as MpzpZoneResult).zone_symbol));
      },
    },
    {
      id: "mpzp-zone-count",
      group: "mpzp",
      label: "Liczba stref na działce",
      kind: "number",
      cell: (r) => {
        const gate = gateReason(r, "mpzp");
        if (gate) return missing(gate);
        const { count } = dominantZone(r);
        return count > 0 ? numberCell(count, "", "") : missing(mpzpGap(r) ?? MISSING_TEXT);
      },
    },
    {
      id: "mpzp-zone-share",
      group: "mpzp",
      label: "Udział strefy dominującej w działce",
      kind: "number",
      cell: (r) => zoneParameterCell(r, (zone) => zone.intersection_pct, "%"),
    },
    {
      id: "mpzp-height",
      group: "mpzp",
      label: "Maks. wysokość zabudowy",
      kind: "number",
      cell: (r) => zoneParameterCell(r, (zone) => zone.max_building_height_m, "m"),
    },
    {
      id: "mpzp-floors",
      group: "mpzp",
      label: "Maks. liczba kondygnacji",
      kind: "number",
      cell: (r) => zoneParameterCell(r, (zone) => zone.max_floors, ""),
    },
    {
      id: "mpzp-bio",
      group: "mpzp",
      label: "Min. powierzchnia biologicznie czynna",
      kind: "number",
      cell: (r) => zoneParameterCell(r, (zone) => zone.min_biologically_active_pct, "%"),
    },
    {
      id: "mpzp-far-max",
      group: "mpzp",
      label: "Maks. intensywność zabudowy",
      kind: "number",
      cell: (r) => zoneParameterCell(r, (zone) => zone.max_floor_area_ratio, ""),
    },
    {
      id: "mpzp-coverage",
      group: "mpzp",
      label: "Maks. powierzchnia zabudowy",
      kind: "number",
      cell: (r) => zoneParameterCell(r, (zone) => zone.max_building_coverage_pct, "%"),
    },
  ];
}

// --- Ryzyka ---

function riskShareCell(result: AnalyzeResponse, name: RiskSectionName): CompareCell {
  const gate = gateReason(result, name);
  if (gate) return missing(`${gate} — ${NOT_RESTRICTION_NOTE}`);
  const section = (result.risk_sections ?? []).find((item) => item.section === name);
  if (!section) return missing(`brak statusu sekcji w zapisie analizy — ${NOT_RESTRICTION_NOTE}`);
  if (section.status !== "available") {
    return missing(`${reasonText(section.reason_code)} — ${NOT_RESTRICTION_NOTE}`);
  }
  switch (section.relation) {
    case "intersection":
      return numberCell(section.union_intersection_pct, "%", "udział przecięcia nieustalony (null, nie 0)");
    case "none_within_radius":
    case "no_match":
      return none("brak przecięcia w sprawdzonych promieniach");
    case "boundary_only":
      return none("obiekt tylko styka się z granicą");
    case "near":
      return none("brak przecięcia; obiekt w pobliżu");
    default:
      return missing("relacja działki do obiektów warstwy nieustalona");
  }
}

function riskDistanceCell(result: AnalyzeResponse, name: RiskSectionName): CompareCell {
  const gate = gateReason(result, name);
  if (gate) return missing(`${gate} — ${NOT_RESTRICTION_NOTE}`);
  const section = (result.risk_sections ?? []).find((item) => item.section === name);
  if (!section) return missing(`brak statusu sekcji w zapisie analizy — ${NOT_RESTRICTION_NOTE}`);
  if (section.status !== "available") {
    return missing(`${reasonText(section.reason_code)} — ${NOT_RESTRICTION_NOTE}`);
  }
  if (section.relation === "intersection") return numberCell(0, "m", "");
  if (section.nearest_distance_m == null) {
    return section.relation === "none_within_radius" || section.relation === "no_match"
      ? none("nie wykryto obiektów w sprawdzonych promieniach")
      : missing("odległość nieustalona (null, nie 0)");
  }
  return numberCell(section.nearest_distance_m, "m", "");
}

// --- Teren ---

function terrainCell(result: AnalyzeResponse, pick: (terrain: NonNullable<AnalyzeResponse["terrain"]>) => number | null | undefined, unit: string): CompareCell {
  const gate = gateReason(result, "terrain");
  if (gate) return missing(gate);
  const terrain = result.terrain;
  if (!terrain) return missing("brak sekcji terenu w zapisie analizy");
  if (terrain.status !== "available") {
    const flat = terrain.status === "no_coverage" ? " (to nie oznacza terenu płaskiego)" : "";
    return missing(`${reasonText(terrain.reason_code)}${flat}`);
  }
  return numberCell(pick(terrain), unit, "pomiar bez wartości liczbowej (null, nie 0)");
}

// --- Droga ---

function roadDistanceCell(result: AnalyzeResponse): CompareCell {
  const gate = gateReason(result, "transport");
  if (gate) return missing(gate);
  const road = result.road_context;
  if (!road) return missing("brak sekcji drogi w zapisie analizy");
  if (road.status === "available" && road.nearest) {
    return numberCell(road.nearest.distance_m, "m", "");
  }
  if (road.status === "no_match") {
    const radius = road.max_search_radius_m ?? road.search_radius_m;
    return none(radius != null ? `nie znaleziono dróg w promieniu ${NUMBER.format(radius)} m` : "nie znaleziono dróg w BDOT10k");
  }
  return missing(reasonText(road.reason_code));
}

function roadNameCell(result: AnalyzeResponse): CompareCell {
  const gate = gateReason(result, "transport");
  if (gate) return missing(gate);
  const road = result.road_context;
  if (!road) return missing("brak sekcji drogi w zapisie analizy");
  if (road.status === "available" && road.nearest) {
    const nearest = road.nearest;
    const name = nearest.street_name ?? nearest.road_number ?? nearest.category;
    return name ? textCell(name) : missing("źródło nie podaje nazwy ani kategorii drogi");
  }
  if (road.status === "no_match") return none("brak drogi w sprawdzonym obszarze");
  return missing(reasonText(road.reason_code));
}

// --- Sekcje informacyjne BDOT10k / SOPO10k / NID: liczba obiektów i najbliższa odległość ---

type CountedSection = {
  status: BdotContextStatus;
  reason_code: string | null;
  summary: { count: number; nearest_distance_m: number | null } | null;
};

function countedCell(section: CountedSection | null | undefined, field: "count" | "nearest", qualitySection?: SectionQualityKey, result?: AnalyzeResponse): CompareCell {
  const gate = qualitySection && result ? gateReason(result, qualitySection) : null;
  if (gate) return missing(gate);
  if (!section) return missing("brak sekcji w zapisie analizy — brak wyniku nie oznacza braku obiektów");
  if (section.status === "no_match") return none("nie znaleziono obiektów w sprawdzonym promieniu");
  if (section.status !== "available" || !section.summary) {
    return missing(`${reasonText(section.reason_code)} — brak wyniku nie oznacza braku obiektów`);
  }
  if (field === "count") return numberCell(section.summary.count, "", "");
  return section.summary.nearest_distance_m == null
    ? none("brak obiektów w sprawdzonym promieniu")
    : numberCell(section.summary.nearest_distance_m, "m", "");
}

// --- Specyfikacja wierszy ---

type RowSpec = {
  id: string;
  group: CompareGroupId;
  label: string;
  kind: RowKind;
  cell: (result: AnalyzeResponse) => CompareCell;
};

const GEOM_UNKNOWN = "brak geometrii działki w zapisie analizy";

function rowSpecs(): RowSpec[] {
  const specs: RowSpec[] = [
    {
      id: "parcel-area",
      group: "parcel",
      label: "Powierzchnia",
      kind: "number",
      cell: (r) => numberCell(r.parcel?.metrics.area_sqm, "m²", GEOM_UNKNOWN),
    },
    {
      id: "parcel-perimeter",
      group: "parcel",
      label: "Obwód",
      kind: "number",
      cell: (r) => numberCell(r.parcel?.metrics.perimeter_m, "m", GEOM_UNKNOWN),
    },
    {
      id: "parcel-length",
      group: "parcel",
      label: "Dłuższy bok obrysu",
      kind: "number",
      cell: (r) => numberCell(r.parcel?.metrics.length_m, "m", "wymiar nieustalony (zapis sprzed AU-210 albo geometria zdegenerowana)"),
    },
    {
      id: "parcel-width",
      group: "parcel",
      label: "Krótszy bok obrysu",
      kind: "number",
      cell: (r) => numberCell(r.parcel?.metrics.width_m, "m", "wymiar nieustalony (zapis sprzed AU-210 albo geometria zdegenerowana)"),
    },
    {
      id: "parcel-completeness",
      group: "parcel",
      label: "Kompletność analizy",
      kind: "info",
      cell: (r) =>
        r.headline
          ? textCell(r.headline)
          : r.completeness
            ? textCell(`sprawdzono ${r.completeness.checked} z ${r.completeness.total} sekcji`)
            : missing("zapis sprzed oceny kompletności"),
    },
    {
      id: "parcel-analyzed-at",
      group: "parcel",
      label: "Data analizy",
      kind: "info",
      cell: (r) => textCell(r.analyzed_at),
    },
    ...mpzpRows(),
    { id: "pog-summary", group: "pog", label: "Plan ogólny (POG)", kind: "text", cell: (r) => summaryCell(r, "pog") },
    { id: "flood-summary", group: "risks", label: "Zagrożenie powodziowe", kind: "text", cell: (r) => summaryCell(r, "flood") },
    {
      id: "flood-share",
      group: "risks",
      label: "Powódź — udział działki w obszarze",
      kind: "number",
      cell: (r) => riskShareCell(r, "flood"),
    },
    {
      id: "flood-distance",
      group: "risks",
      label: "Powódź — odległość od obszaru",
      kind: "number",
      cell: (r) => riskDistanceCell(r, "flood"),
    },
    { id: "nature-summary", group: "risks", label: "Ochrona przyrody", kind: "text", cell: (r) => summaryCell(r, "nature") },
    {
      id: "nature-share",
      group: "risks",
      label: "Przyroda — udział działki w obszarze",
      kind: "number",
      cell: (r) => riskShareCell(r, "nature"),
    },
    {
      id: "nature-distance",
      group: "risks",
      label: "Przyroda — odległość od obszaru",
      kind: "number",
      cell: (r) => riskDistanceCell(r, "nature"),
    },
    {
      id: "landslides-count",
      group: "risks",
      label: "Osuwiska — liczba stref w promieniu",
      kind: "number",
      cell: (r) => countedCell(r.landslides, "count", "landslides", r),
    },
    {
      id: "landslides-distance",
      group: "risks",
      label: "Osuwiska — najbliższa strefa",
      kind: "number",
      cell: (r) => countedCell(r.landslides, "nearest", "landslides", r),
    },
    { id: "terrain-summary", group: "terrain", label: "Teren (NMT)", kind: "text", cell: (r) => summaryCell(r, "terrain") },
    {
      id: "terrain-difference",
      group: "terrain",
      label: "Różnica wysokości",
      kind: "number",
      cell: (r) => terrainCell(r, (t) => t.height_difference_m, "m"),
    },
    {
      id: "terrain-min",
      group: "terrain",
      label: "Wysokość minimalna",
      kind: "number",
      cell: (r) => terrainCell(r, (t) => t.min_height_m, "m n.p.m."),
    },
    {
      id: "terrain-max",
      group: "terrain",
      label: "Wysokość maksymalna",
      kind: "number",
      cell: (r) => terrainCell(r, (t) => t.max_height_m, "m n.p.m."),
    },
    {
      id: "terrain-slope",
      group: "terrain",
      label: "Średnie nachylenie",
      kind: "number",
      cell: (r) => terrainCell(r, (t) => t.relief?.slope?.mean_deg, "°"),
    },
    { id: "road-summary", group: "road", label: "Dostęp do drogi (BDOT10k)", kind: "text", cell: (r) => summaryCell(r, "road") },
    { id: "road-distance", group: "road", label: "Odległość do najbliższej drogi", kind: "number", cell: roadDistanceCell },
    { id: "road-name", group: "road", label: "Najbliższa droga", kind: "text", cell: roadNameCell },
    {
      id: "power-count",
      group: "surroundings",
      label: "Linie energetyczne — liczba w promieniu",
      kind: "number",
      cell: (r) => countedCell(r.power_lines, "count"),
    },
    {
      id: "power-distance",
      group: "surroundings",
      label: "Linie energetyczne — najbliższa",
      kind: "number",
      cell: (r) => countedCell(r.power_lines, "nearest"),
    },
    {
      id: "heritage-count",
      group: "surroundings",
      label: "Zabytki — liczba obiektów w promieniu",
      kind: "number",
      cell: (r) => countedCell(r.heritage, "count"),
    },
    {
      id: "heritage-distance",
      group: "surroundings",
      label: "Zabytki — najbliższy obiekt",
      kind: "number",
      cell: (r) => countedCell(r.heritage, "nearest"),
    },
  ];
  return specs;
}

// --- Rozstrzygnięcie wiersza ---

function sameCells(a: CompareCell, b: CompareCell, kind: RowKind): boolean {
  if (a.state !== b.state) return false;
  if (kind === "number" && a.num != null && b.num != null) return Math.abs(a.num - b.num) < EPSILON;
  return a.text === b.text;
}

function verdictFor(kind: RowKind, cells: CompareCell[]): RowVerdict {
  if (kind === "info") return "info";
  const gaps = cells.filter((cell) => cell.state === "missing").length;
  if (gaps === cells.length) return "no_data";
  if (gaps > 0) return "incomplete";
  return cells.every((cell) => sameCells(cell, cells[0], kind)) ? "same" : "different";
}

/** Różnica liczbowa względem pierwszej działki — tylko dla dwóch wartości podanych przez źródła, w przeciwnym razie „brak danych”. */
function deltaFor(kind: RowKind, first: CompareCell, other: CompareCell): string | null {
  if (kind !== "number") return null;
  if (first.state === "value" && other.state === "value" && first.num != null && other.num != null) {
    const diff = other.num - first.num;
    if (Math.abs(diff) < EPSILON) return "bez różnicy";
    return `${SIGNED.format(diff)}${other.unit ? ` ${other.unit}` : ""}`;
  }
  // Wartość kontra brak wartości (albo „nie znaleziono”): nie ma różnicy liczbowej do pokazania.
  if (first.state === "missing" || other.state === "missing") return MISSING_TEXT;
  return null;
}

export function buildComparison(results: AnalyzeResponse[]): CompareModel {
  const headings = results.map((result, index) => parcelHeading(result, index));
  const rows: CompareRow[] = rowSpecs().map((spec) => {
    const cells = results.map((result) => spec.cell(result));
    return {
      id: spec.id,
      group: spec.group,
      label: spec.label,
      kind: spec.kind,
      cells,
      verdict: verdictFor(spec.kind, cells),
      deltas: cells.map((cell, index) => (index === 0 ? null : deltaFor(spec.kind, cells[0], cell))),
    };
  });
  const differenceCount = rows.filter((row) => row.verdict === "different" || row.verdict === "incomplete").length;
  return { headings, rows, differenceCount };
}

export const VERDICT_LABELS: Record<RowVerdict, string> = {
  same: "bez różnic",
  different: "różnią się",
  incomplete: "brak danych dla części działek",
  no_data: "brak danych dla wszystkich",
  info: "",
};

// --- Linki do zapisanych analiz ---

export type SavedLink = { analysisId: number; token: string };

/**
 * Rozpoznaje link udostępnienia `…/a/{id}?t=<token>` (#332). Zwraca null dla czegokolwiek innego — także dla linku
 * bez tokenu: dostęp do analizy zawsze wymaga tokenu (AU-005), porównanie go nie omija.
 */
export function parseShareLink(input: string): SavedLink | null {
  const text = input.trim();
  if (!text) return null;
  let url: URL;
  try {
    url = new URL(text, "http://placeholder.invalid");
  } catch {
    return null;
  }
  const match = /^\/a\/([1-9][0-9]{0,17})\/?$/.exec(url.pathname);
  const token = url.searchParams.get("t");
  if (!match || !token) return null;
  return { analysisId: Number(match[1]), token };
}
