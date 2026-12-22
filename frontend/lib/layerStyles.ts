/**
 * Konfiguracja kolorów, identyfikatorów źródeł/warstw i opisów legendy dla
 * warstw mapowych dodawanych przez ResultPanel, LayerToggle i PreviewOverlays.
 *
 * Kolory i identyfikatory są scentralizowane tutaj (nie jako inline hex w
 * JSX), żeby uniknąć rozjazdu między komponentem, który dodaje warstwę do
 * MapLibre, i komponentem, który renderuje jej legendę.
 */

import { label } from "@/lib/labels";

// --- Działka (obrys z ULDK) ---
// Kolor zbliżony do palety --accent z globals.css, ale z wyższym kontrastem
// na warstwie rastrowej OSM, żeby obrys był czytelny na różnych podłożach.
export const PARCEL_FILL_COLOR = "#176c4b";
export const PARCEL_LINE_COLOR = "#0d5137";
export const PARCEL_FILL_OPACITY = 0.12;
export const PARCEL_LINE_WIDTH = 2.5;

export const PARCEL_SOURCE_ID = "parcel-source";
export const PARCEL_FILL_LAYER_ID = "parcel-fill-layer";
export const PARCEL_LINE_LAYER_ID = "parcel-line-layer";

// --- Obszar zabudowy (techniczne przybliżenie po odsunięciu od granicy) ---
// Odrębny odcień (pomarańcz), żeby wizualnie odróżnić przybliżenie techniczne
// od pewnego obrysu działki — zgodne z zasadą rozróżniania danych
// pewnych/częściowych z context.md.
export const BUILDABLE_AREA_FILL_COLOR = "#c96a1f";
export const BUILDABLE_AREA_LINE_COLOR = "#8a4813";
export const BUILDABLE_AREA_FILL_OPACITY = 0.18;
export const BUILDABLE_AREA_LINE_WIDTH = 2;
export const BUILDABLE_AREA_LINE_DASH: [number, number] = [2, 1.5];

export const BUILDABLE_AREA_SOURCE_ID = "buildable-area-source";
export const BUILDABLE_AREA_FILL_LAYER_ID = "buildable-area-fill-layer";
export const BUILDABLE_AREA_LINE_LAYER_ID = "buildable-area-line-layer";

// --- Sieci uzbrojenia terenu ---
export const NETWORK_COLOR = "#1769aa";
export const NETWORK_LINE_WIDTH = 3;
export const NETWORK_SOURCE_ID = "network-source";
export const NETWORK_FILL_LAYER_ID = "network-fill-layer";
export const NETWORK_LINE_LAYER_ID = "network-line-layer";

// --- Techniczne strefy ochronne sieci ---
export const PROTECTION_ZONE_FILL_COLOR = "#c43d3d";
export const PROTECTION_ZONE_LINE_COLOR = "#8f2525";
export const PROTECTION_ZONE_FILL_OPACITY = 0.22;
export const PROTECTION_ZONE_LINE_WIDTH = 1.5;
export const PROTECTION_ZONE_SOURCE_ID = "protection-zone-source";
export const PROTECTION_ZONE_FILL_LAYER_ID = "protection-zone-fill-layer";
export const PROTECTION_ZONE_LINE_LAYER_ID = "protection-zone-line-layer";

// --- Strefy zalewowe (sekcja `flood`): morski (turkus), z etykietą typu i odległości od działki ---
export const FLOOD_FILL_COLOR = "#00677a";
export const FLOOD_LINE_COLOR = "#00424f";
export const FLOOD_FILL_OPACITY = 0.2;
export const FLOOD_LINE_WIDTH = 2;
export const FLOOD_SOURCE_ID = "flood-source";
export const FLOOD_FILL_LAYER_ID = "flood-fill-layer";
export const FLOOD_LINE_LAYER_ID = "flood-line-layer";
export const FLOOD_POINT_LAYER_ID = "flood-point-layer";
export const FLOOD_LABEL_LAYER_ID = "flood-label-layer";

// --- Formy ochrony przyrody (sekcja `nature`): fiolet, z etykietą nazwy formy ---
export const NATURE_FILL_COLOR = "#7b3fb3";
export const NATURE_LINE_COLOR = "#54277d";
export const NATURE_FILL_OPACITY = 0.2;
export const NATURE_LINE_WIDTH = 2;
export const NATURE_SOURCE_ID = "nature-source";
export const NATURE_FILL_LAYER_ID = "nature-fill-layer";
export const NATURE_LINE_LAYER_ID = "nature-line-layer";
export const NATURE_POINT_LAYER_ID = "nature-point-layer";
export const NATURE_LABEL_LAYER_ID = "nature-label-layer";
export const RISK_POINT_RADIUS = 6;

/** Właściwość cechy GeoJSON z tekstem etykiety na mapie (wypełnia ją `riskMapFeatures`). */
export const MAP_LABEL_PROPERTY = "map_label";
/** Krój pisma dostępny w `public/map-fonts` (te same glify co etykiety POG). */
export const MAP_LABEL_FONT = "Open Sans Semibold";
export const MAP_LABEL_TEXT_COLOR = "#1b1b1b";
export const MAP_LABEL_HALO_COLOR = "#ffffff";

// --- Akty MPZP z Rejestru Urbanistycznego (AU-101): część działki objęta aktem i granica aktu ---
// Akt nie jest strefą, więc kolor różni się od stref/ryzyk; granica jest przerywana (kontekst), a część
// działki objęta aktem wypełniona.
export const MPZP_ACT_FILL_COLOR = "#2a5db0";
export const MPZP_ACT_LINE_COLOR = "#1c4180";
export const MPZP_ACT_FILL_OPACITY = 0.18;
export const MPZP_ACT_LINE_WIDTH = 1.5;
export const MPZP_ACT_SOURCE_ID = "mpzp-act-source";
export const MPZP_ACT_FILL_LAYER_ID = "mpzp-act-fill-layer";
export const MPZP_ACT_LINE_LAYER_ID = "mpzp-act-line-layer";
export const MPZP_ACT_BOUNDARY_COLOR = "#1c4180";
export const MPZP_ACT_BOUNDARY_WIDTH = 2;
export const MPZP_ACT_BOUNDARY_DASH: [number, number] = [3, 2];
export const MPZP_ACT_BOUNDARY_SOURCE_ID = "mpzp-act-boundary-source";
export const MPZP_ACT_BOUNDARY_LAYER_ID = "mpzp-act-boundary-layer";

// --- Droga i zabudowa sąsiednia z lokalnego wydania BDOT10k (Task 23.2–23.3) ---
// Oś najbliższej drogi jest linią (brąz), odcinek działka → oś — cienką linią przerywaną, a obrysy budynków —
// szarym wypełnieniem. Kolory różnią się od stref planistycznych i ryzyk.
export const ROAD_LINE_COLOR = "#8a5a00";
export const ROAD_LINE_WIDTH = 3.5;
export const ROAD_SOURCE_ID = "road-context-source";
export const ROAD_FILL_LAYER_ID = "road-context-unused-fill";
export const ROAD_LINE_LAYER_ID = "road-context-line-layer";
export const ROAD_LINK_LINE_COLOR = "#8a5a00";
export const ROAD_LINK_LINE_WIDTH = 1.5;
export const ROAD_LINK_LINE_DASH: [number, number] = [2, 2];

/** Granice działek składowych terenu złożonego (AU-211): linia przerywana na tle obrysu sumy. */
export const AREA_PARTS_SOURCE_ID = "area-parts-source";
export const AREA_PARTS_LINE_LAYER_ID = "area-parts-line";
export const AREA_PARTS_LINE_COLOR = "#5b3a9d";
export const AREA_PARTS_LINE_WIDTH = 1.6;
export const AREA_PARTS_LINE_DASH: [number, number] = [3, 2];
export const ROAD_LINK_SOURCE_ID = "road-link-source";
export const ROAD_LINK_FILL_LAYER_ID = "road-link-unused-fill";
export const ROAD_LINK_LINE_LAYER_ID = "road-link-line-layer";
export const BUILDINGS_FILL_COLOR = "#6b7280";
export const BUILDINGS_LINE_COLOR = "#374151";
export const BUILDINGS_FILL_OPACITY = 0.45;
export const BUILDINGS_LINE_WIDTH = 1;
export const BUILDINGS_SOURCE_ID = "neighbour-buildings-source";
export const BUILDINGS_FILL_LAYER_ID = "neighbour-buildings-fill-layer";
export const BUILDINGS_LINE_LAYER_ID = "neighbour-buildings-line-layer";

// --- Linie energetyczne z lokalnego wydania BDOT10k (#391) ---
// Oś linii (przycięta do promienia wyszukiwania) jest cienką linią przerywaną w kolorze magenty — inną niż drogi (brąz),
// sieci uzbrojenia (niebieski) i ryzyka. Kolor nie koduje klasy napięcia (ta jest w tabeli).
export const POWER_LINES_COLOR = "#c2185b";
export const POWER_LINES_LINE_WIDTH = 3;
export const POWER_LINES_LINE_DASH: [number, number] = [5, 2];
export const POWER_LINES_SOURCE_ID = "power-lines-source";
export const POWER_LINES_FILL_LAYER_ID = "power-lines-unused-fill";
export const POWER_LINES_LINE_LAYER_ID = "power-lines-line-layer";

// --- Osuwiska i tereny zagrożone (SOPO10k, #315) ---
export const LANDSLIDES_COLOR = "#8a5a1e";
export const LANDSLIDES_FILL_COLOR = "#c8a06a";
export const LANDSLIDES_FILL_OPACITY = 0.35;
export const LANDSLIDES_LINE_WIDTH = 2;
export const LANDSLIDES_SOURCE_ID = "landslides-source";
export const LANDSLIDES_FILL_LAYER_ID = "landslides-fill-layer";
export const LANDSLIDES_LINE_LAYER_ID = "landslides-line-layer";

// --- Zabytki z rejestrów NID (#314): Pomniki Historii i UNESCO z WFS, geometria przycięta do promienia ---
export const HERITAGE_COLOR = "#827717";
export const HERITAGE_FILL_OPACITY = 0.1;
export const HERITAGE_LINE_WIDTH = 2;
export const HERITAGE_SOURCE_ID = "heritage-source";
export const HERITAGE_FILL_LAYER_ID = "heritage-fill-layer";
export const HERITAGE_LINE_LAYER_ID = "heritage-line-layer";

// --- Obiekty hydrogeologiczne CBDH i otwory CBDG (#320): punkty w promieniu wyszukiwania ---
export const GEOLOGY_COLOR = "#1f78b4";
export const GEOLOGY_OUTLINE_COLOR = "#0b3c66";
export const GEOLOGY_POINT_RADIUS = 5;
export const GEOLOGY_SOURCE_ID = "geology-source";
export const GEOLOGY_FILL_LAYER_ID = "geology-unused-fill";
export const GEOLOGY_LINE_LAYER_ID = "geology-unused-line";
export const GEOLOGY_POINT_LAYER_ID = "geology-point-layer";

// --- Strefy ochronne (#322): obszary CPK i cmentarze BDOT10k, przycięte do promienia wyszukiwania ---
export const SPECIAL_ZONES_CPK_COLOR = "#8a1c1c";
export const SPECIAL_ZONES_CPK_FILL_COLOR = "#e07b7b";
export const SPECIAL_ZONES_CPK_FILL_OPACITY = 0.25;
export const SPECIAL_ZONES_CPK_LINE_WIDTH = 2;
export const SPECIAL_ZONES_CPK_SOURCE_ID = "special-zones-cpk-source";
export const SPECIAL_ZONES_CPK_FILL_LAYER_ID = "special-zones-cpk-fill-layer";
export const SPECIAL_ZONES_CPK_LINE_LAYER_ID = "special-zones-cpk-line-layer";
export const SPECIAL_ZONES_CEMETERIES_COLOR = "#3d3d3d";
export const SPECIAL_ZONES_CEMETERIES_FILL_COLOR = "#9a9a9a";
export const SPECIAL_ZONES_CEMETERIES_FILL_OPACITY = 0.35;
export const SPECIAL_ZONES_CEMETERIES_LINE_WIDTH = 2;
export const SPECIAL_ZONES_CEMETERIES_SOURCE_ID = "special-zones-cemeteries-source";
export const SPECIAL_ZONES_CEMETERIES_FILL_LAYER_ID = "special-zones-cemeteries-fill-layer";
export const SPECIAL_ZONES_CEMETERIES_LINE_LAYER_ID = "special-zones-cemeteries-line-layer";
export const NUISANCES_ASBESTOS_COLOR = "#7a5200";
export const NUISANCES_ASBESTOS_FILL_COLOR = "#e0b030";
export const NUISANCES_ASBESTOS_FILL_OPACITY = 0.4;
export const NUISANCES_ASBESTOS_LINE_WIDTH = 2;
export const NUISANCES_ASBESTOS_SOURCE_ID = "nuisances-asbestos-source";
export const NUISANCES_ASBESTOS_FILL_LAYER_ID = "nuisances-asbestos-fill-layer";
export const NUISANCES_ASBESTOS_LINE_LAYER_ID = "nuisances-asbestos-line-layer";

// --- Pokrycie terenu BDOT10k ---
export const LAND_COVER_LEGEND_COLOR = "#4d7a2a";
export const LAND_COVER_SOURCE_ID = "land-cover-source";
export const LAND_COVER_FILL_LAYER_ID = "land-cover-fill";
export const LAND_COVER_LINE_LAYER_ID = "land-cover-line";

// --- Nakładka WMS MPZP (KIMPZP) ---
export const MPZP_WMS_SOURCE_ID = "mpzp-wms-source";
export const MPZP_WMS_LAYER_ID = "mpzp-wms-layer";

// --- Nakładka WMS POG (per gmina, adres z odpowiedzi analizy) ---
export const POG_WMS_SOURCE_ID = "pog-wms-source";
export const POG_WMS_LAYER_ID = "pog-wms-layer";

// --- Nakładka WMS uzbrojenia terenu (KIUT) ---
export const KIUT_WMS_SOURCE_ID = "kiut-wms-source";
export const KIUT_WMS_LAYER_ID = "kiut-wms-layer";
export const KIUT_DISPLAY_MIN_ZOOM = 17;

// Nakładki planistyczne są domyślnie włączone, ale MapLibre nie pobiera ich
// kafli przed osiągnięciem tej skali. Chroni to publiczne WMS-y przed serią
// zapytań dla widoku całej Polski, a użytkownik dostaje szczegóły dopiero przy
// skali, na której plan jest czytelny.
export const PLANNING_WMS_MIN_ZOOM = 11;
// Backend przechowuje natywne kafle do z18. Przy większym zbliżeniu MapLibre
// skaluje już pobrany kafel zamiast generować nowy wariant WMS dla każdego
// kolejnego zoomu, co istotnie poprawia współczynnik trafień cache.
export const MPZP_NATIVE_MAX_ZOOM = 18;
export const PLANNING_WMS_MAX_ZOOM = 22;

// Nakładki rastrowe WMS muszą być półprzezroczyste, żeby nie przykrywały
// całkowicie podkładu OSM i warstw wektorowych działki/obszaru zabudowy.
export const OVERLAY_OPACITY = 0.55;
// Cienkie linie sieci KIUT wymagają wysokiego krycia, aby nie zlewać się z tłem.
export const KIUT_OVERLAY_OPACITY = 0.95;

/** Warstwy wyniku analizy (GeoJSON z odpowiedzi API) — każda ma przełącznik, wpis legendy i stan „brak geometrii”. */
export const RESULT_LAYER_IDS = [
  "parcel",
  "buildable_area",
  "networks",
  "protection_zones",
  "risk_flood",
  "risk_nature",
  "mpzp_acts",
  "road_context",
  "neighbour_buildings",
  "power_lines",
  "landslides",
  "heritage",
  "geology_objects",
  "special_zones_cpk",
  "special_zones_cemeteries",
  "nuisances_asbestos",
  "land_cover",
] as const;
export type ResultLayerId = (typeof RESULT_LAYER_IDS)[number];

export type LayerId = ResultLayerId | "mpzp_wms" | "pog_wms" | "kiut_wms";

export type LayerLegendEntry = {
  id: LayerId;
  label: string;
  color: string;
};

/** Kolory legendy — jedyne miejsce, z którego korzystają i paint warstwy, i przełącznik (swatch). */
const LAYER_COLORS: Record<LayerId, string> = {
  parcel: PARCEL_FILL_COLOR,
  buildable_area: BUILDABLE_AREA_FILL_COLOR,
  networks: NETWORK_COLOR,
  protection_zones: PROTECTION_ZONE_FILL_COLOR,
  risk_flood: FLOOD_FILL_COLOR,
  risk_nature: NATURE_FILL_COLOR,
  mpzp_acts: MPZP_ACT_FILL_COLOR,
  road_context: ROAD_LINE_COLOR,
  neighbour_buildings: BUILDINGS_FILL_COLOR,
  power_lines: POWER_LINES_COLOR,
  landslides: LANDSLIDES_COLOR,
  heritage: HERITAGE_COLOR,
  geology_objects: GEOLOGY_COLOR,
  special_zones_cpk: SPECIAL_ZONES_CPK_COLOR,
  special_zones_cemeteries: SPECIAL_ZONES_CEMETERIES_COLOR,
  nuisances_asbestos: NUISANCES_ASBESTOS_COLOR,
  land_cover: LAND_COVER_LEGEND_COLOR,
  mpzp_wms: "#2a5db0",
  pog_wms: "#7a3fae",
  kiut_wms: "#147d86",
};

/**
 * Identyfikatory warstw MapLibre każdego wpisu legendy: przełącznik ukrywa dokładnie te warstwy, które rysuje
 * dany wpis (jedno źródło prawdy zamiast list w hooku). Nakładki WMS zarządza PreviewOverlays.
 */
export const RESULT_MAP_LAYER_IDS: Record<ResultLayerId, readonly string[]> = {
  parcel: [PARCEL_FILL_LAYER_ID, PARCEL_LINE_LAYER_ID],
  buildable_area: [BUILDABLE_AREA_FILL_LAYER_ID, BUILDABLE_AREA_LINE_LAYER_ID],
  networks: [NETWORK_LINE_LAYER_ID],
  protection_zones: [PROTECTION_ZONE_FILL_LAYER_ID, PROTECTION_ZONE_LINE_LAYER_ID],
  risk_flood: [FLOOD_FILL_LAYER_ID, FLOOD_LINE_LAYER_ID, FLOOD_POINT_LAYER_ID, FLOOD_LABEL_LAYER_ID],
  risk_nature: [NATURE_FILL_LAYER_ID, NATURE_LINE_LAYER_ID, NATURE_POINT_LAYER_ID, NATURE_LABEL_LAYER_ID],
  mpzp_acts: [MPZP_ACT_FILL_LAYER_ID, MPZP_ACT_LINE_LAYER_ID, MPZP_ACT_BOUNDARY_LAYER_ID],
  road_context: [ROAD_LINE_LAYER_ID, ROAD_LINK_LINE_LAYER_ID],
  neighbour_buildings: [BUILDINGS_FILL_LAYER_ID, BUILDINGS_LINE_LAYER_ID],
  power_lines: [POWER_LINES_LINE_LAYER_ID],
  landslides: [LANDSLIDES_FILL_LAYER_ID, LANDSLIDES_LINE_LAYER_ID],
  heritage: [HERITAGE_FILL_LAYER_ID, HERITAGE_LINE_LAYER_ID],
  geology_objects: [GEOLOGY_LINE_LAYER_ID, GEOLOGY_POINT_LAYER_ID],
  special_zones_cpk: [SPECIAL_ZONES_CPK_FILL_LAYER_ID, SPECIAL_ZONES_CPK_LINE_LAYER_ID],
  special_zones_cemeteries: [SPECIAL_ZONES_CEMETERIES_FILL_LAYER_ID, SPECIAL_ZONES_CEMETERIES_LINE_LAYER_ID],
  nuisances_asbestos: [NUISANCES_ASBESTOS_FILL_LAYER_ID, NUISANCES_ASBESTOS_LINE_LAYER_ID],
  land_cover: [LAND_COVER_FILL_LAYER_ID, LAND_COVER_LINE_LAYER_ID],
};

// Legenda pokazywana obok przełączników w LayerToggle — nazwy domenowe pochodzą ze wspólnego słownika
// (`shared/labels.pl.json`, kategoria `map_layer`), kolory z `LAYER_COLORS`.
export const LAYER_LEGEND = Object.fromEntries(
  (Object.keys(LAYER_COLORS) as LayerId[]).map((id) => [
    id,
    { id, label: label("map_layer", id), color: LAYER_COLORS[id] } satisfies LayerLegendEntry,
  ]),
) as Record<LayerId, LayerLegendEntry>;

/** Tekst stanu „brak geometrii” warstwy (kategoria `map_layer_note` wspólnego słownika). */
export function layerNote(code: string): string {
  return label("map_layer_note", code);
}

export const LAND_COVER_COLORS: Record<string, string> = {
  OT_PTWP_A: "#61a5d8", OT_PTZB_A: "#b78274", OT_PTLZ_A: "#387c45", OT_PTRK_A: "#91ad69",
  OT_PTUT_A: "#b7a34c", OT_PTTR_A: "#c5cf81", OT_PTKM_A: "#99999b", OT_PTGN_A: "#d7bf98",
  OT_PTPL_A: "#c9beb3", OT_PTSO_A: "#ad829e", OT_PTWZ_A: "#bc915f", OT_PTNZ_A: "#b5a8cb",
};
