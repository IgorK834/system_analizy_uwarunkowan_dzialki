"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type * as maplibregl from "maplibre-gl";

import type { LayerToggleItem } from "@/components/LayerToggle";
import {
  AREA_PARTS_LINE_COLOR,
  AREA_PARTS_LINE_DASH,
  AREA_PARTS_LINE_LAYER_ID,
  AREA_PARTS_LINE_WIDTH,
  AREA_PARTS_SOURCE_ID,
  BUILDINGS_FILL_COLOR,
  BUILDINGS_FILL_LAYER_ID,
  BUILDINGS_FILL_OPACITY,
  BUILDINGS_LINE_COLOR,
  BUILDINGS_LINE_LAYER_ID,
  BUILDINGS_LINE_WIDTH,
  BUILDINGS_SOURCE_ID,
  BUILDABLE_AREA_FILL_COLOR,
  BUILDABLE_AREA_FILL_LAYER_ID,
  BUILDABLE_AREA_FILL_OPACITY,
  BUILDABLE_AREA_LINE_COLOR,
  BUILDABLE_AREA_LINE_DASH,
  BUILDABLE_AREA_LINE_LAYER_ID,
  BUILDABLE_AREA_LINE_WIDTH,
  BUILDABLE_AREA_SOURCE_ID,
  FLOOD_FILL_COLOR,
  FLOOD_FILL_LAYER_ID,
  FLOOD_FILL_OPACITY,
  FLOOD_LABEL_LAYER_ID,
  FLOOD_LINE_COLOR,
  FLOOD_LINE_LAYER_ID,
  FLOOD_LINE_WIDTH,
  FLOOD_POINT_LAYER_ID,
  FLOOD_SOURCE_ID,
  LAND_COVER_FILL_LAYER_ID,
  LAND_COVER_LINE_LAYER_ID,
  LAND_COVER_SOURCE_ID,
  LAYER_LEGEND,
  LAND_COVER_COLORS,
  MAP_LABEL_FONT,
  MAP_LABEL_HALO_COLOR,
  MAP_LABEL_PROPERTY,
  MAP_LABEL_TEXT_COLOR,
  MPZP_ACT_BOUNDARY_COLOR,
  MPZP_ACT_BOUNDARY_DASH,
  MPZP_ACT_BOUNDARY_LAYER_ID,
  MPZP_ACT_BOUNDARY_SOURCE_ID,
  MPZP_ACT_BOUNDARY_WIDTH,
  MPZP_ACT_FILL_COLOR,
  MPZP_ACT_FILL_LAYER_ID,
  MPZP_ACT_FILL_OPACITY,
  MPZP_ACT_LINE_COLOR,
  MPZP_ACT_LINE_LAYER_ID,
  MPZP_ACT_LINE_WIDTH,
  MPZP_ACT_SOURCE_ID,
  NATURE_FILL_COLOR,
  NATURE_FILL_LAYER_ID,
  NATURE_FILL_OPACITY,
  NATURE_LABEL_LAYER_ID,
  NATURE_LINE_COLOR,
  NATURE_LINE_LAYER_ID,
  NATURE_LINE_WIDTH,
  NATURE_POINT_LAYER_ID,
  NATURE_SOURCE_ID,
  NETWORK_COLOR,
  NETWORK_FILL_LAYER_ID,
  NETWORK_LINE_LAYER_ID,
  NETWORK_LINE_WIDTH,
  NETWORK_SOURCE_ID,
  PARCEL_FILL_COLOR,
  PARCEL_FILL_LAYER_ID,
  PARCEL_FILL_OPACITY,
  PARCEL_LINE_COLOR,
  LANDSLIDES_COLOR,
  LANDSLIDES_FILL_COLOR,
  LANDSLIDES_FILL_LAYER_ID,
  LANDSLIDES_FILL_OPACITY,
  LANDSLIDES_LINE_LAYER_ID,
  LANDSLIDES_LINE_WIDTH,
  LANDSLIDES_SOURCE_ID,
  PARCEL_LINE_LAYER_ID,
  PARCEL_LINE_WIDTH,
  PARCEL_SOURCE_ID,
  NUISANCES_ASBESTOS_COLOR,
  NUISANCES_ASBESTOS_FILL_COLOR,
  NUISANCES_ASBESTOS_FILL_LAYER_ID,
  NUISANCES_ASBESTOS_FILL_OPACITY,
  NUISANCES_ASBESTOS_LINE_LAYER_ID,
  NUISANCES_ASBESTOS_LINE_WIDTH,
  NUISANCES_ASBESTOS_SOURCE_ID,
  SPECIAL_ZONES_CEMETERIES_COLOR,
  SPECIAL_ZONES_CEMETERIES_FILL_COLOR,
  SPECIAL_ZONES_CEMETERIES_FILL_LAYER_ID,
  SPECIAL_ZONES_CEMETERIES_FILL_OPACITY,
  SPECIAL_ZONES_CEMETERIES_LINE_LAYER_ID,
  SPECIAL_ZONES_CEMETERIES_LINE_WIDTH,
  SPECIAL_ZONES_CEMETERIES_SOURCE_ID,
  SPECIAL_ZONES_CPK_COLOR,
  SPECIAL_ZONES_CPK_FILL_COLOR,
  SPECIAL_ZONES_CPK_FILL_LAYER_ID,
  SPECIAL_ZONES_CPK_FILL_OPACITY,
  SPECIAL_ZONES_CPK_LINE_LAYER_ID,
  SPECIAL_ZONES_CPK_LINE_WIDTH,
  SPECIAL_ZONES_CPK_SOURCE_ID,
  GEOLOGY_COLOR,
  GEOLOGY_FILL_LAYER_ID,
  GEOLOGY_LINE_LAYER_ID,
  GEOLOGY_OUTLINE_COLOR,
  GEOLOGY_POINT_LAYER_ID,
  GEOLOGY_POINT_RADIUS,
  GEOLOGY_SOURCE_ID,
  HERITAGE_COLOR,
  HERITAGE_FILL_LAYER_ID,
  HERITAGE_FILL_OPACITY,
  HERITAGE_LINE_LAYER_ID,
  HERITAGE_LINE_WIDTH,
  HERITAGE_SOURCE_ID,
  POWER_LINES_COLOR,
  POWER_LINES_FILL_LAYER_ID,
  POWER_LINES_LINE_DASH,
  POWER_LINES_LINE_LAYER_ID,
  POWER_LINES_LINE_WIDTH,
  POWER_LINES_SOURCE_ID,
  PROTECTION_ZONE_FILL_COLOR,
  PROTECTION_ZONE_FILL_LAYER_ID,
  PROTECTION_ZONE_FILL_OPACITY,
  PROTECTION_ZONE_LINE_COLOR,
  PROTECTION_ZONE_LINE_LAYER_ID,
  PROTECTION_ZONE_LINE_WIDTH,
  PROTECTION_ZONE_SOURCE_ID,
  RESULT_LAYER_IDS,
  RESULT_MAP_LAYER_IDS,
  RISK_POINT_RADIUS,
  ROAD_FILL_LAYER_ID,
  ROAD_LINE_COLOR,
  ROAD_LINE_LAYER_ID,
  ROAD_LINE_WIDTH,
  ROAD_LINK_FILL_LAYER_ID,
  ROAD_LINK_LINE_COLOR,
  ROAD_LINK_LINE_DASH,
  ROAD_LINK_LINE_LAYER_ID,
  ROAD_LINK_LINE_WIDTH,
  ROAD_LINK_SOURCE_ID,
  ROAD_SOURCE_ID,
  type ResultLayerId,
  layerNote,
} from "@/lib/layerStyles";
import { buildingMapFeatures, powerLineMapFeatures, roadMapLayers } from "@/lib/bdot";
import { landslideMapFeatures } from "@/lib/landslides";
import { heritageMapFeatures } from "@/lib/heritage";
import { geologyMapFeatures } from "@/lib/geology";
import { nuisancesAsbestosFeatures } from "@/lib/nuisances";
import { specialZonesCemeteryFeatures, specialZonesCpkFeatures } from "@/lib/specialZones";
import { actMapLayers } from "@/lib/mpzpActs";
import {
  addOrUpdateGeojsonLayer,
  geojsonBounds,
  removeGeojsonLayer,
  setLayerVisibility,
  toFeatureCollection,
} from "@/lib/resultMapLayers";
import { riskLayerInfo, riskMapFeatures } from "@/lib/riskLayers";
import type { AnalyzeResponse, LayerState } from "@/lib/types";

type LayerAvailability = { present: boolean; noteCode: string; state?: LayerState };

const MAP_LABEL_OPTIONS = {
  labelField: MAP_LABEL_PROPERTY,
  labelFont: MAP_LABEL_FONT,
  labelColor: MAP_LABEL_TEXT_COLOR,
  labelHaloColor: MAP_LABEL_HALO_COLOR,
};

/**
 * Warstwy wyniku analizy na mapie: dodawanie/usuwanie źródeł GeoJSON, dopasowanie widoku do działki i stan
 * przełączników warstw. Zwraca pozycje legendy przełączników i obsługę ich zmiany. Legenda, kolory i identyfikatory
 * warstw MapLibre pochodzą z `lib/layerStyles.ts` (jedno źródło stylu), a teksty ze wspólnego słownika etykiet.
 */
export function useResultMapLayers(
  result: AnalyzeResponse,
  map: maplibregl.Map | null,
): { toggleItems: LayerToggleItem[]; handleToggleChange: (id: string, checked: boolean) => void } {
  const [visible, setVisible] = useState<Record<ResultLayerId, boolean>>(
    () => Object.fromEntries(RESULT_LAYER_IDS.map((id) => [id, true])) as Record<ResultLayerId, boolean>,
  );
  const layersReadyRef = useRef(false);
  const fittedResultRef = useRef<{
    map: maplibregl.Map;
    resultKey: number | string;
  } | null>(null);

  const parcelGeojson = result.parcel?.geometry_geojson ?? null;
  const buildableAreaGeojson = result.parcel?.buildable_area_geojson ?? null;
  const networksGeojson = useMemo(
    () =>
      toFeatureCollection(
        result.infrastructure.map((item) => item.network_geometry_geojson),
      ),
    [result.infrastructure],
  );
  const protectionZonesGeojson = useMemo(
    () =>
      toFeatureCollection(
        result.infrastructure.map((item) => item.protection_zone_geojson),
      ),
    [result.infrastructure],
  );
  // Ryzyka: strefy zalewowe i formy ochrony przyrody to osobne warstwy z etykietami (typ/nazwa i odległość).
  const floodGeojson = useMemo(
    () => toFeatureCollection(riskMapFeatures(result.risks, "flood")),
    [result.risks],
  );
  const natureGeojson = useMemo(
    () => toFeatureCollection(riskMapFeatures(result.risks, "nature")),
    [result.risks],
  );
  const floodInfo = useMemo(
    () => riskLayerInfo("flood", result.risks, result.risk_sections ?? []),
    [result.risks, result.risk_sections],
  );
  const natureInfo = useMemo(
    () => riskLayerInfo("nature", result.risks, result.risk_sections ?? []),
    [result.risks, result.risk_sections],
  );
  // Akty MPZP (AU-101): granica aktu w oknie wokół działki (kontekst) i część działki objęta aktem.
  const mpzpActLayers = useMemo(() => actMapLayers(result.mpzp_acts ?? []), [result.mpzp_acts]);
  const mpzpActBoundaryGeojson = useMemo(
    () => toFeatureCollection(mpzpActLayers.boundaries),
    [mpzpActLayers],
  );
  const mpzpActGeojson = useMemo(
    () => toFeatureCollection(mpzpActLayers.intersections),
    [mpzpActLayers],
  );

  // Droga i zabudowa sąsiednia z BDOT10k (Task 23.2–23.3): oś najbliższej drogi, odcinek działka → oś i obrysy budynków.
  const coverGeojson = useMemo(() => toFeatureCollection([
    ...(result.land_cover?.features_geojson ?? []),
    ...(result.land_cover?.forest.buffers.map(b => b.geometry_geojson) ?? []),
  ]), [result.land_cover]);
  // Granice działek składowych terenu (AU-211): linie na tle obrysu sumy; null dla pojedynczej działki.
  const areaPartsGeojson = useMemo(
    () =>
      result.area_composition
        ? toFeatureCollection(result.area_composition.parts.map((part) => part.geometry_geojson))
        : null,
    [result.area_composition],
  );
  const roadLayers = useMemo(() => roadMapLayers(result.road_context), [result.road_context]);
  const roadAxisGeojson = useMemo(() => toFeatureCollection(roadLayers.axes), [roadLayers]);
  const roadLinkGeojson = useMemo(() => toFeatureCollection(roadLayers.links), [roadLayers]);
  const buildingsGeojson = useMemo(
    () => toFeatureCollection(buildingMapFeatures(result.neighbour_buildings)),
    [result.neighbour_buildings],
  );
  // Linie energetyczne z BDOT10k (#391): osie przycięte do promienia wyszukiwania.
  const powerLinesGeojson = useMemo(
    () => toFeatureCollection(powerLineMapFeatures(result.power_lines)),
    [result.power_lines],
  );
  // Zabytki z rejestrów NID (#314): geometrie Pomników Historii i UNESCO przycięte do promienia wyszukiwania.
  const heritageGeojson = useMemo(
    () => toFeatureCollection(heritageMapFeatures(result.heritage)),
    [result.heritage],
  );

  // Obiekty hydrogeologiczne CBDH i otwory CBDG (#320): punkty w promieniu wyszukiwania.
  const geologyGeojson = useMemo(
    () => toFeatureCollection(geologyMapFeatures(result.geology)),
    [result.geology],
  );

  // Strefy ochronne (#322): obszary CPK i cmentarze BDOT10k przycięte do promienia wyszukiwania.
  const specialZonesCpkGeojson = useMemo(
    () => toFeatureCollection(specialZonesCpkFeatures(result.special_zones)),
    [result.special_zones],
  );
  const nuisancesAsbestosGeojson = useMemo(
    () => toFeatureCollection(nuisancesAsbestosFeatures(result.nuisances)),
    [result.nuisances],
  );
  const specialZonesCemeteriesGeojson = useMemo(
    () => toFeatureCollection(specialZonesCemeteryFeatures(result.special_zones)),
    [result.special_zones],
  );

  // Osuwiska i tereny zagrożone z SOPO10k (#315): strefy przycięte do promienia wyszukiwania.
  const landslidesGeojson = useMemo(
    () => toFeatureCollection(landslideMapFeatures(result.landslides)),
    [result.landslides],
  );

  // Warstwy GeoJSON (obrys działki, obszar zabudowy) są dodawane/usuwane na
  // istniejącej instancji mapy przekazanej z page.tsx — nigdy nie tworzymy
  // tu drugiej instancji MapLibre, zgodnie ze wzorcem z MapView.tsx.
  useEffect(() => {
    if (!map) return;

    // Kolejność dodawania jest równocześnie kolejnością renderowania. WMS-y są
    // dodawane wcześniej przez PreviewOverlays, a warstwy wynikowe układamy od
    // powierzchniowych ryzyk do najważniejszego obrysu działki na samej górze.
    addOrUpdateGeojsonLayer(map, {
      sourceId: LAND_COVER_SOURCE_ID, fillLayerId: LAND_COVER_FILL_LAYER_ID, lineLayerId: LAND_COVER_LINE_LAYER_ID,
      geojson: coverGeojson, fillColor: ["match", ["get", "class_code"],
        ...Object.entries(LAND_COVER_COLORS).flat(), "#34732d"] as unknown as maplibregl.ExpressionSpecification, fillOpacity: 0.25, lineColor: "#426529", lineWidth: 1,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: FLOOD_SOURCE_ID,
      fillLayerId: FLOOD_FILL_LAYER_ID,
      lineLayerId: FLOOD_LINE_LAYER_ID,
      circleLayerId: FLOOD_POINT_LAYER_ID,
      labelLayerId: FLOOD_LABEL_LAYER_ID,
      ...MAP_LABEL_OPTIONS,
      geojson: floodGeojson,
      fillColor: FLOOD_FILL_COLOR,
      fillOpacity: FLOOD_FILL_OPACITY,
      lineColor: FLOOD_LINE_COLOR,
      lineWidth: FLOOD_LINE_WIDTH,
      circleColor: FLOOD_FILL_COLOR,
      circleRadius: RISK_POINT_RADIUS,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: NATURE_SOURCE_ID,
      fillLayerId: NATURE_FILL_LAYER_ID,
      lineLayerId: NATURE_LINE_LAYER_ID,
      circleLayerId: NATURE_POINT_LAYER_ID,
      labelLayerId: NATURE_LABEL_LAYER_ID,
      ...MAP_LABEL_OPTIONS,
      geojson: natureGeojson,
      fillColor: NATURE_FILL_COLOR,
      fillOpacity: NATURE_FILL_OPACITY,
      lineColor: NATURE_LINE_COLOR,
      lineWidth: NATURE_LINE_WIDTH,
      circleColor: NATURE_FILL_COLOR,
      circleRadius: RISK_POINT_RADIUS,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: BUILDINGS_SOURCE_ID,
      fillLayerId: BUILDINGS_FILL_LAYER_ID,
      lineLayerId: BUILDINGS_LINE_LAYER_ID,
      geojson: buildingsGeojson,
      fillColor: BUILDINGS_FILL_COLOR,
      fillOpacity: BUILDINGS_FILL_OPACITY,
      lineColor: BUILDINGS_LINE_COLOR,
      lineWidth: BUILDINGS_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: POWER_LINES_SOURCE_ID,
      fillLayerId: POWER_LINES_FILL_LAYER_ID,
      lineLayerId: POWER_LINES_LINE_LAYER_ID,
      geojson: powerLinesGeojson,
      lineColor: POWER_LINES_COLOR,
      lineWidth: POWER_LINES_LINE_WIDTH,
      lineDasharray: POWER_LINES_LINE_DASH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: LANDSLIDES_SOURCE_ID,
      fillLayerId: LANDSLIDES_FILL_LAYER_ID,
      lineLayerId: LANDSLIDES_LINE_LAYER_ID,
      geojson: landslidesGeojson,
      fillColor: LANDSLIDES_FILL_COLOR,
      fillOpacity: LANDSLIDES_FILL_OPACITY,
      lineColor: LANDSLIDES_COLOR,
      lineWidth: LANDSLIDES_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: GEOLOGY_SOURCE_ID,
      fillLayerId: GEOLOGY_FILL_LAYER_ID,
      lineLayerId: GEOLOGY_LINE_LAYER_ID,
      circleLayerId: GEOLOGY_POINT_LAYER_ID,
      geojson: geologyGeojson,
      lineColor: GEOLOGY_OUTLINE_COLOR,
      lineWidth: 1,
      circleColor: GEOLOGY_COLOR,
      circleRadius: GEOLOGY_POINT_RADIUS,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: SPECIAL_ZONES_CPK_SOURCE_ID,
      fillLayerId: SPECIAL_ZONES_CPK_FILL_LAYER_ID,
      lineLayerId: SPECIAL_ZONES_CPK_LINE_LAYER_ID,
      geojson: specialZonesCpkGeojson,
      fillColor: SPECIAL_ZONES_CPK_FILL_COLOR,
      fillOpacity: SPECIAL_ZONES_CPK_FILL_OPACITY,
      lineColor: SPECIAL_ZONES_CPK_COLOR,
      lineWidth: SPECIAL_ZONES_CPK_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: SPECIAL_ZONES_CEMETERIES_SOURCE_ID,
      fillLayerId: SPECIAL_ZONES_CEMETERIES_FILL_LAYER_ID,
      lineLayerId: SPECIAL_ZONES_CEMETERIES_LINE_LAYER_ID,
      geojson: specialZonesCemeteriesGeojson,
      fillColor: SPECIAL_ZONES_CEMETERIES_FILL_COLOR,
      fillOpacity: SPECIAL_ZONES_CEMETERIES_FILL_OPACITY,
      lineColor: SPECIAL_ZONES_CEMETERIES_COLOR,
      lineWidth: SPECIAL_ZONES_CEMETERIES_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: NUISANCES_ASBESTOS_SOURCE_ID,
      fillLayerId: NUISANCES_ASBESTOS_FILL_LAYER_ID,
      lineLayerId: NUISANCES_ASBESTOS_LINE_LAYER_ID,
      geojson: nuisancesAsbestosGeojson,
      fillColor: NUISANCES_ASBESTOS_FILL_COLOR,
      fillOpacity: NUISANCES_ASBESTOS_FILL_OPACITY,
      lineColor: NUISANCES_ASBESTOS_COLOR,
      lineWidth: NUISANCES_ASBESTOS_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: HERITAGE_SOURCE_ID,
      fillLayerId: HERITAGE_FILL_LAYER_ID,
      lineLayerId: HERITAGE_LINE_LAYER_ID,
      geojson: heritageGeojson,
      fillColor: HERITAGE_COLOR,
      fillOpacity: HERITAGE_FILL_OPACITY,
      lineColor: HERITAGE_COLOR,
      lineWidth: HERITAGE_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: ROAD_LINK_SOURCE_ID,
      fillLayerId: ROAD_LINK_FILL_LAYER_ID,
      lineLayerId: ROAD_LINK_LINE_LAYER_ID,
      geojson: roadLinkGeojson,
      lineColor: ROAD_LINK_LINE_COLOR,
      lineWidth: ROAD_LINK_LINE_WIDTH,
      lineDasharray: ROAD_LINK_LINE_DASH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: ROAD_SOURCE_ID,
      fillLayerId: ROAD_FILL_LAYER_ID,
      lineLayerId: ROAD_LINE_LAYER_ID,
      geojson: roadAxisGeojson,
      lineColor: ROAD_LINE_COLOR,
      lineWidth: ROAD_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: MPZP_ACT_BOUNDARY_SOURCE_ID,
      fillLayerId: `${MPZP_ACT_BOUNDARY_LAYER_ID}-unused-fill`,
      lineLayerId: MPZP_ACT_BOUNDARY_LAYER_ID,
      geojson: mpzpActBoundaryGeojson,
      lineColor: MPZP_ACT_BOUNDARY_COLOR,
      lineWidth: MPZP_ACT_BOUNDARY_WIDTH,
      lineDasharray: MPZP_ACT_BOUNDARY_DASH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: MPZP_ACT_SOURCE_ID,
      fillLayerId: MPZP_ACT_FILL_LAYER_ID,
      lineLayerId: MPZP_ACT_LINE_LAYER_ID,
      geojson: mpzpActGeojson,
      fillColor: MPZP_ACT_FILL_COLOR,
      fillOpacity: MPZP_ACT_FILL_OPACITY,
      lineColor: MPZP_ACT_LINE_COLOR,
      lineWidth: MPZP_ACT_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: PROTECTION_ZONE_SOURCE_ID,
      fillLayerId: PROTECTION_ZONE_FILL_LAYER_ID,
      lineLayerId: PROTECTION_ZONE_LINE_LAYER_ID,
      geojson: protectionZonesGeojson,
      fillColor: PROTECTION_ZONE_FILL_COLOR,
      fillOpacity: PROTECTION_ZONE_FILL_OPACITY,
      lineColor: PROTECTION_ZONE_LINE_COLOR,
      lineWidth: PROTECTION_ZONE_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: NETWORK_SOURCE_ID,
      fillLayerId: NETWORK_FILL_LAYER_ID,
      lineLayerId: NETWORK_LINE_LAYER_ID,
      geojson: networksGeojson,
      lineColor: NETWORK_COLOR,
      lineWidth: NETWORK_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: BUILDABLE_AREA_SOURCE_ID,
      fillLayerId: BUILDABLE_AREA_FILL_LAYER_ID,
      lineLayerId: BUILDABLE_AREA_LINE_LAYER_ID,
      geojson: buildableAreaGeojson,
      fillColor: BUILDABLE_AREA_FILL_COLOR,
      fillOpacity: BUILDABLE_AREA_FILL_OPACITY,
      lineColor: BUILDABLE_AREA_LINE_COLOR,
      lineWidth: BUILDABLE_AREA_LINE_WIDTH,
      lineDasharray: BUILDABLE_AREA_LINE_DASH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: PARCEL_SOURCE_ID,
      fillLayerId: PARCEL_FILL_LAYER_ID,
      lineLayerId: PARCEL_LINE_LAYER_ID,
      geojson: parcelGeojson,
      fillColor: PARCEL_FILL_COLOR,
      fillOpacity: PARCEL_FILL_OPACITY,
      lineColor: PARCEL_LINE_COLOR,
      lineWidth: PARCEL_LINE_WIDTH,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: AREA_PARTS_SOURCE_ID,
      fillLayerId: `${AREA_PARTS_LINE_LAYER_ID}-unused-fill`,
      lineLayerId: AREA_PARTS_LINE_LAYER_ID,
      geojson: areaPartsGeojson,
      lineColor: AREA_PARTS_LINE_COLOR,
      lineWidth: AREA_PARTS_LINE_WIDTH,
      lineDasharray: AREA_PARTS_LINE_DASH,
    });
    layersReadyRef.current = true;

    return () => {
      removeGeojsonLayer(map, {
        sourceId: AREA_PARTS_SOURCE_ID,
        fillLayerId: `${AREA_PARTS_LINE_LAYER_ID}-unused-fill`,
        lineLayerId: AREA_PARTS_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: PARCEL_SOURCE_ID,
        fillLayerId: PARCEL_FILL_LAYER_ID,
        lineLayerId: PARCEL_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: BUILDABLE_AREA_SOURCE_ID,
        fillLayerId: BUILDABLE_AREA_FILL_LAYER_ID,
        lineLayerId: BUILDABLE_AREA_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: NETWORK_SOURCE_ID,
        fillLayerId: NETWORK_FILL_LAYER_ID,
        lineLayerId: NETWORK_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: PROTECTION_ZONE_SOURCE_ID,
        fillLayerId: PROTECTION_ZONE_FILL_LAYER_ID,
        lineLayerId: PROTECTION_ZONE_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: NATURE_SOURCE_ID,
        fillLayerId: NATURE_FILL_LAYER_ID,
        lineLayerId: NATURE_LINE_LAYER_ID,
        circleLayerId: NATURE_POINT_LAYER_ID,
        labelLayerId: NATURE_LABEL_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: FLOOD_SOURCE_ID,
        fillLayerId: FLOOD_FILL_LAYER_ID,
        lineLayerId: FLOOD_LINE_LAYER_ID,
        circleLayerId: FLOOD_POINT_LAYER_ID,
        labelLayerId: FLOOD_LABEL_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: BUILDINGS_SOURCE_ID,
        fillLayerId: BUILDINGS_FILL_LAYER_ID,
        lineLayerId: BUILDINGS_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: POWER_LINES_SOURCE_ID,
        fillLayerId: POWER_LINES_FILL_LAYER_ID,
        lineLayerId: POWER_LINES_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: LANDSLIDES_SOURCE_ID,
        fillLayerId: LANDSLIDES_FILL_LAYER_ID,
        lineLayerId: LANDSLIDES_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: GEOLOGY_SOURCE_ID,
        fillLayerId: GEOLOGY_FILL_LAYER_ID,
        lineLayerId: GEOLOGY_LINE_LAYER_ID,
        circleLayerId: GEOLOGY_POINT_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: SPECIAL_ZONES_CPK_SOURCE_ID,
        fillLayerId: SPECIAL_ZONES_CPK_FILL_LAYER_ID,
        lineLayerId: SPECIAL_ZONES_CPK_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: SPECIAL_ZONES_CEMETERIES_SOURCE_ID,
        fillLayerId: SPECIAL_ZONES_CEMETERIES_FILL_LAYER_ID,
        lineLayerId: SPECIAL_ZONES_CEMETERIES_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: NUISANCES_ASBESTOS_SOURCE_ID,
        fillLayerId: NUISANCES_ASBESTOS_FILL_LAYER_ID,
        lineLayerId: NUISANCES_ASBESTOS_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: HERITAGE_SOURCE_ID,
        fillLayerId: HERITAGE_FILL_LAYER_ID,
        lineLayerId: HERITAGE_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: ROAD_LINK_SOURCE_ID,
        fillLayerId: ROAD_LINK_FILL_LAYER_ID,
        lineLayerId: ROAD_LINK_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: ROAD_SOURCE_ID,
        fillLayerId: ROAD_FILL_LAYER_ID,
        lineLayerId: ROAD_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: MPZP_ACT_SOURCE_ID,
        fillLayerId: MPZP_ACT_FILL_LAYER_ID,
        lineLayerId: MPZP_ACT_LINE_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: MPZP_ACT_BOUNDARY_SOURCE_ID,
        fillLayerId: `${MPZP_ACT_BOUNDARY_LAYER_ID}-unused-fill`,
        lineLayerId: MPZP_ACT_BOUNDARY_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: LAND_COVER_SOURCE_ID,
        fillLayerId: LAND_COVER_FILL_LAYER_ID,
        lineLayerId: LAND_COVER_LINE_LAYER_ID,
      });
      layersReadyRef.current = false;
    };
  }, [
    map,
    parcelGeojson,
    buildableAreaGeojson,
    networksGeojson,
    protectionZonesGeojson,
    floodGeojson,
    natureGeojson,
    mpzpActGeojson,
    mpzpActBoundaryGeojson,
    roadAxisGeojson,
    roadLinkGeojson,
    buildingsGeojson,
    powerLinesGeojson,
    landslidesGeojson,
    heritageGeojson,
    geologyGeojson,
    specialZonesCpkGeojson,
    specialZonesCemeteriesGeojson,
    nuisancesAsbestosGeojson,
    coverGeojson,
    areaPartsGeojson,
  ]);

  useEffect(() => {
    if (!map || !parcelGeojson) return;
    const resultKey =
      result.analysis_id ??
      result.parcel?.parcel_identifier ??
      result.analyzed_at;
    if (
      fittedResultRef.current?.map === map &&
      fittedResultRef.current.resultKey === resultKey
    ) {
      return;
    }

    const bounds = geojsonBounds(parcelGeojson);
    if (!bounds) return;
    map.fitBounds(bounds, {
      padding: 64,
      maxZoom: 18,
      duration: 550,
    });
    fittedResultRef.current = { map, resultKey };
  }, [map, parcelGeojson, result.analysis_id, result.analyzed_at, result.parcel]);

  // Widoczność każdej warstwy wynikowej to stan przełącznika; efekt działa też po ponownym dodaniu warstw
  // (zmiana wyniku), więc wyłączona warstwa nie wraca po odświeżeniu geometrii.
  useEffect(() => {
    if (!map || !layersReadyRef.current) return;
    for (const id of RESULT_LAYER_IDS) setLayerVisibility(map, [...RESULT_MAP_LAYER_IDS[id]], visible[id]);
  }, [
    map,
    visible,
    parcelGeojson,
    buildableAreaGeojson,
    networksGeojson,
    protectionZonesGeojson,
    floodGeojson,
    natureGeojson,
    mpzpActGeojson,
    mpzpActBoundaryGeojson,
    roadAxisGeojson,
    roadLinkGeojson,
    buildingsGeojson,
    powerLinesGeojson,
    landslidesGeojson,
    heritageGeojson,
    geologyGeojson,
    specialZonesCpkGeojson,
    specialZonesCemeteriesGeojson,
    nuisancesAsbestosGeojson,
    coverGeojson,
  ]);

  // Dostępność geometrii każdej warstwy: brak geometrii to osobny stan z przyczyną, a nie pusta warstwa.
  const availability: Record<ResultLayerId, LayerAvailability> = {
    parcel: { present: Boolean(parcelGeojson), noteCode: "parcel" },
    buildable_area: { present: Boolean(buildableAreaGeojson), noteCode: "buildable_area" },
    networks: { present: Boolean(networksGeojson), noteCode: "networks" },
    protection_zones: { present: Boolean(protectionZonesGeojson), noteCode: "protection_zones" },
    risk_flood: {
      present: Boolean(floodGeojson) && floodInfo.hasGeometry,
      noteCode: floodInfo.noteCode ?? "risk_no_geometry",
      state: floodInfo.state ?? undefined,
    },
    risk_nature: {
      present: Boolean(natureGeojson) && natureInfo.hasGeometry,
      noteCode: natureInfo.noteCode ?? "risk_no_geometry",
      state: natureInfo.state ?? undefined,
    },
    mpzp_acts: { present: Boolean(mpzpActGeojson || mpzpActBoundaryGeojson), noteCode: "mpzp_acts" },
    road_context: { present: Boolean(roadAxisGeojson), noteCode: "road_context" },
    neighbour_buildings: { present: Boolean(buildingsGeojson), noteCode: "neighbour_buildings" },
    power_lines: { present: Boolean(powerLinesGeojson), noteCode: "power_lines" },
    landslides: { present: Boolean(landslidesGeojson), noteCode: "landslides" },
    heritage: { present: Boolean(heritageGeojson), noteCode: "heritage" },
    geology_objects: { present: Boolean(geologyGeojson), noteCode: "geology_objects" },
    special_zones_cpk: { present: Boolean(specialZonesCpkGeojson), noteCode: "special_zones_cpk" },
    special_zones_cemeteries: { present: Boolean(specialZonesCemeteriesGeojson), noteCode: "special_zones_cemeteries" },
    nuisances_asbestos: { present: Boolean(nuisancesAsbestosGeojson), noteCode: "nuisances_asbestos" },
    land_cover: { present: Boolean(coverGeojson), noteCode: "land_cover" },
  };

  // Kolejność przełączników = kolejność w `RESULT_LAYER_IDS`, ale ryzyka stoją po budynkach jak dotąd.
  const toggleItems: LayerToggleItem[] = RESULT_LAYER_IDS.map((id) => {
    const entry = availability[id];
    return {
      id,
      label: LAYER_LEGEND[id].label,
      color: LAYER_LEGEND[id].color,
      checked: entry.present && visible[id],
      disabled: !entry.present,
      noGeometry: !entry.present,
      disabledReason: entry.present ? undefined : layerNote(entry.noteCode),
      state: entry.present ? undefined : entry.state,
    };
  });

  function handleToggleChange(id: string, checked: boolean) {
    if ((RESULT_LAYER_IDS as readonly string[]).includes(id)) {
      setVisible((current) => ({ ...current, [id as ResultLayerId]: checked }));
    }
  }

  return { toggleItems, handleToggleChange };
}
