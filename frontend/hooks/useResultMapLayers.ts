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
  LAYER_LEGEND,
  LAND_COVER_COLORS,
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
  NETWORK_COLOR,
  NETWORK_FILL_LAYER_ID,
  NETWORK_LINE_LAYER_ID,
  NETWORK_LINE_WIDTH,
  NETWORK_SOURCE_ID,
  PARCEL_FILL_COLOR,
  PARCEL_FILL_LAYER_ID,
  PARCEL_FILL_OPACITY,
  PARCEL_LINE_COLOR,
  PARCEL_LINE_LAYER_ID,
  PARCEL_LINE_WIDTH,
  PARCEL_SOURCE_ID,
  PROTECTION_ZONE_FILL_COLOR,
  PROTECTION_ZONE_FILL_LAYER_ID,
  PROTECTION_ZONE_FILL_OPACITY,
  PROTECTION_ZONE_LINE_COLOR,
  PROTECTION_ZONE_LINE_LAYER_ID,
  PROTECTION_ZONE_LINE_WIDTH,
  PROTECTION_ZONE_SOURCE_ID,
  RISK_FILL_COLOR,
  RISK_FILL_LAYER_ID,
  RISK_FILL_OPACITY,
  RISK_LINE_COLOR,
  RISK_LINE_LAYER_ID,
  RISK_LINE_WIDTH,
  RISK_POINT_LAYER_ID,
  RISK_POINT_RADIUS,
  RISK_SOURCE_ID,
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
} from "@/lib/layerStyles";
import { buildingMapFeatures, roadMapLayers } from "@/lib/bdot";
import { actMapLayers } from "@/lib/mpzpActs";
import {
  addOrUpdateGeojsonLayer,
  geojsonBounds,
  removeGeojsonLayer,
  setLayerVisibility,
  toFeatureCollection,
} from "@/lib/resultMapLayers";
import type { AnalyzeResponse } from "@/lib/types";

/**
 * Warstwy wyniku analizy na mapie: dodawanie/usuwanie źródeł GeoJSON, dopasowanie widoku do działki i stan
 * przełączników warstw. Zwraca pozycje legendy przełączników i obsługę ich zmiany.
 */
export function useResultMapLayers(
  result: AnalyzeResponse,
  map: maplibregl.Map | null,
): { toggleItems: LayerToggleItem[]; handleToggleChange: (id: string, checked: boolean) => void } {
  const [parcelVisible, setParcelVisible] = useState(true);
  const [buildableAreaVisible, setBuildableAreaVisible] = useState(true);
  const [networksVisible, setNetworksVisible] = useState(true);
  const [protectionZonesVisible, setProtectionZonesVisible] = useState(true);
  const [risksVisible, setRisksVisible] = useState(true);
  const [mpzpActsVisible, setMpzpActsVisible] = useState(true);
  const [roadVisible, setRoadVisible] = useState(true);
  const [coverVisible, setCoverVisible] = useState(true);
  const [buildingsVisible, setBuildingsVisible] = useState(true);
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
  const risksGeojson = useMemo(
    () => toFeatureCollection(result.risks.map((item) => item.geometry_geojson)),
    [result.risks],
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

  // Warstwy GeoJSON (obrys działki, obszar zabudowy) są dodawane/usuwane na
  // istniejącej instancji mapy przekazanej z page.tsx — nigdy nie tworzymy
  // tu drugiej instancji MapLibre, zgodnie ze wzorcem z MapView.tsx.
  useEffect(() => {
    if (!map) return;

    // Kolejność dodawania jest równocześnie kolejnością renderowania. WMS-y są
    // dodawane wcześniej przez PreviewOverlays, a warstwy wynikowe układamy od
    // powierzchniowych ryzyk do najważniejszego obrysu działki na samej górze.
    addOrUpdateGeojsonLayer(map, {
      sourceId: "land-cover-source", fillLayerId: "land-cover-fill", lineLayerId: "land-cover-line",
      geojson: coverGeojson, fillColor: ["match", ["get", "class_code"],
        ...Object.entries(LAND_COVER_COLORS).flat(), "#34732d"] as unknown as maplibregl.ExpressionSpecification, fillOpacity: 0.25, lineColor: "#426529", lineWidth: 1,
    });
    addOrUpdateGeojsonLayer(map, {
      sourceId: RISK_SOURCE_ID,
      fillLayerId: RISK_FILL_LAYER_ID,
      lineLayerId: RISK_LINE_LAYER_ID,
      circleLayerId: RISK_POINT_LAYER_ID,
      geojson: risksGeojson,
      fillColor: RISK_FILL_COLOR,
      fillOpacity: RISK_FILL_OPACITY,
      lineColor: RISK_LINE_COLOR,
      lineWidth: RISK_LINE_WIDTH,
      circleColor: RISK_FILL_COLOR,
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
        sourceId: RISK_SOURCE_ID,
        fillLayerId: RISK_FILL_LAYER_ID,
        lineLayerId: RISK_LINE_LAYER_ID,
        circleLayerId: RISK_POINT_LAYER_ID,
      });
      removeGeojsonLayer(map, {
        sourceId: BUILDINGS_SOURCE_ID,
        fillLayerId: BUILDINGS_FILL_LAYER_ID,
        lineLayerId: BUILDINGS_LINE_LAYER_ID,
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
      removeGeojsonLayer(map, {sourceId: "land-cover-source", fillLayerId: "land-cover-fill", lineLayerId: "land-cover-line"});
      layersReadyRef.current = false;
    };
  }, [
    map,
    parcelGeojson,
    buildableAreaGeojson,
    networksGeojson,
    protectionZonesGeojson,
    risksGeojson,
    mpzpActGeojson,
    mpzpActBoundaryGeojson,
    roadAxisGeojson,
    roadLinkGeojson,
    buildingsGeojson,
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

  useEffect(() => {
    if (!map || !layersReadyRef.current) return;
    setLayerVisibility(map, [PARCEL_FILL_LAYER_ID, PARCEL_LINE_LAYER_ID], parcelVisible);
  }, [map, parcelVisible]);

  useEffect(() => {
    if (!map || !layersReadyRef.current) return;
    setLayerVisibility(
      map,
      [BUILDABLE_AREA_FILL_LAYER_ID, BUILDABLE_AREA_LINE_LAYER_ID],
      buildableAreaVisible,
    );
  }, [map, buildableAreaVisible]);

  useEffect(() => {
    if (!map || !layersReadyRef.current) return;
    setLayerVisibility(map, [NETWORK_LINE_LAYER_ID], networksVisible);
  }, [map, networksVisible]);

  useEffect(() => {
    if (!map || !layersReadyRef.current) return;
    setLayerVisibility(
      map,
      [PROTECTION_ZONE_FILL_LAYER_ID, PROTECTION_ZONE_LINE_LAYER_ID],
      protectionZonesVisible,
    );
  }, [map, protectionZonesVisible]);

  useEffect(() => {
    if (!map || !layersReadyRef.current) return;
    setLayerVisibility(
      map,
      [RISK_FILL_LAYER_ID, RISK_LINE_LAYER_ID, RISK_POINT_LAYER_ID],
      risksVisible,
    );
  }, [map, risksVisible]);

  useEffect(() => {
    if (!map || !layersReadyRef.current) return;
    setLayerVisibility(
      map,
      [MPZP_ACT_FILL_LAYER_ID, MPZP_ACT_LINE_LAYER_ID, MPZP_ACT_BOUNDARY_LAYER_ID],
      mpzpActsVisible,
    );
  }, [map, mpzpActsVisible]);

  useEffect(() => {
    if (!map || !layersReadyRef.current) return;
    setLayerVisibility(map, [ROAD_LINE_LAYER_ID, ROAD_LINK_LINE_LAYER_ID], roadVisible);
  }, [map, roadVisible]);

  useEffect(() => {
    if (!map || !layersReadyRef.current) return;
    setLayerVisibility(map, [BUILDINGS_FILL_LAYER_ID, BUILDINGS_LINE_LAYER_ID], buildingsVisible);
  }, [map, buildingsVisible]);

  useEffect(() => {
    if (map) setLayerVisibility(map, ["land-cover-fill", "land-cover-line"], coverVisible);
  }, [map, coverVisible, coverGeojson]);

  const toggleItems: LayerToggleItem[] = [
    {
      id: "parcel",
      label: LAYER_LEGEND.parcel.label,
      color: LAYER_LEGEND.parcel.color,
      checked: Boolean(parcelGeojson) && parcelVisible,
      disabled: !parcelGeojson,
      disabledReason: !parcelGeojson ? "Brak geometrii działki w wyniku analizy." : undefined,
    },
    {
      id: "buildable_area",
      label: LAYER_LEGEND.buildable_area.label,
      color: LAYER_LEGEND.buildable_area.color,
      checked: Boolean(buildableAreaGeojson) && buildableAreaVisible,
      disabled: !buildableAreaGeojson,
      disabledReason: !buildableAreaGeojson
        ? "Geometria obszaru zabudowy jest niedostępna dla tej działki (odsunięcie zredukowało obszar do zera)."
        : undefined,
    },
    {
      id: "networks",
      label: LAYER_LEGEND.networks.label,
      color: LAYER_LEGEND.networks.color,
      checked: Boolean(networksGeojson) && networksVisible,
      disabled: !networksGeojson,
      disabledReason: !networksGeojson
        ? "Brak geometrii sieci dla tej analizy."
        : undefined,
    },
    {
      id: "protection_zones",
      label: LAYER_LEGEND.protection_zones.label,
      color: LAYER_LEGEND.protection_zones.color,
      checked: Boolean(protectionZonesGeojson) && protectionZonesVisible,
      disabled: !protectionZonesGeojson,
      disabledReason: !protectionZonesGeojson
        ? "Brak efektywnych stref ochronnych dla tej analizy."
        : undefined,
    },
    {
      id: "mpzp_acts",
      label: LAYER_LEGEND.mpzp_acts.label,
      color: LAYER_LEGEND.mpzp_acts.color,
      checked: Boolean(mpzpActGeojson || mpzpActBoundaryGeojson) && mpzpActsVisible,
      disabled: !mpzpActGeojson && !mpzpActBoundaryGeojson,
      disabledReason:
        !mpzpActGeojson && !mpzpActBoundaryGeojson
          ? "Brak granicy aktu MPZP dla tej analizy (akt znany tylko z KIMPZP nie ma granicy w źródle)."
          : undefined,
    },
    {
      id: "road_context",
      label: LAYER_LEGEND.road_context.label,
      color: LAYER_LEGEND.road_context.color,
      checked: Boolean(roadAxisGeojson) && roadVisible,
      disabled: !roadAxisGeojson,
      disabledReason: !roadAxisGeojson
        ? "Brak osi najbliższej drogi dla tej analizy (brak pokrycia danymi BDOT10k, pusty zasięg albo awaria zapytania)."
        : undefined,
    },
    {
      id: "land_cover", label: LAYER_LEGEND.land_cover.label, color: LAYER_LEGEND.land_cover.color,
      checked: Boolean(coverGeojson) && coverVisible, disabled: !coverGeojson,
      disabledReason: !coverGeojson ? "Brak geometrii pokrycia terenu dla tej analizy." : undefined,
    },
    {
      id: "neighbour_buildings",
      label: LAYER_LEGEND.neighbour_buildings.label,
      color: LAYER_LEGEND.neighbour_buildings.color,
      checked: Boolean(buildingsGeojson) && buildingsVisible,
      disabled: !buildingsGeojson,
      disabledReason: !buildingsGeojson
        ? "Brak obrysów budynków dla tej analizy (brak pokrycia danymi BDOT10k albo brak budynków w sąsiedztwie)."
        : undefined,
    },
    {
      id: "risks",
      label: LAYER_LEGEND.risks.label,
      color: LAYER_LEGEND.risks.color,
      checked: Boolean(risksGeojson) && risksVisible,
      disabled: !risksGeojson,
      disabledReason: !risksGeojson
        ? "Brak geometrii ryzyk dla tej analizy."
        : undefined,
    },
  ];

  function handleToggleChange(id: string, checked: boolean) {
    if (id === "parcel") setParcelVisible(checked);
    if (id === "buildable_area") setBuildableAreaVisible(checked);
    if (id === "networks") setNetworksVisible(checked);
    if (id === "protection_zones") setProtectionZonesVisible(checked);
    if (id === "risks") setRisksVisible(checked);
    if (id === "mpzp_acts") setMpzpActsVisible(checked);
    if (id === "road_context") setRoadVisible(checked);
    if (id === "land_cover") setCoverVisible(checked);
    if (id === "neighbour_buildings") setBuildingsVisible(checked);
  }

  return { toggleItems, handleToggleChange };
}
