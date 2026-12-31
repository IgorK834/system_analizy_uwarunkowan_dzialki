"use client";

import type * as maplibregl from "maplibre-gl";

import { AccessibilityContext } from "@/components/AccessibilityContext";
import { AdditionalConstraints } from "@/components/AdditionalConstraints";
import { AreaCompositionCard } from "@/components/AreaCompositionCard";
import { BuildingsCard } from "@/components/BuildingsCard";
import { CollapsibleSection } from "@/components/CollapsibleSection";
import { CompatibilityAssessmentCard } from "@/components/CompatibilityAssessmentCard";
import { CompletenessBar } from "@/components/CompletenessBar";
import { EgibCard } from "@/components/EgibCard";
import { LandCoverCard } from "@/components/LandCoverCard";
import { LayerToggle } from "@/components/LayerToggle";
import { MarketContext } from "@/components/MarketContext";
import { PermitContext } from "@/components/PermitContext";
import { ResultDownloads } from "@/components/ResultDownloads";
import { GeometrySection } from "@/components/ResultGeometrySection";
import { InfrastructureSection } from "@/components/ResultInfrastructureSection";
import { MpzpSection } from "@/components/ResultMpzpSection";
import { PogSection } from "@/components/ResultPogSection";
import { RisksSection } from "@/components/ResultRisksSection";
import { SourcesSection } from "@/components/ResultSourcesSection";
import { ResultSummary } from "@/components/ResultSummary";
import { WarningsSection } from "@/components/ResultWarningsSection";
import { GeologyCard } from "@/components/GeologyCard";
import { SoilsCard } from "@/components/SoilsCard";
import { NuisancesCard } from "@/components/NuisancesCard";
import { SpecialZonesCard } from "@/components/SpecialZonesCard";
import { LandslidesCard } from "@/components/LandslidesCard";
import { HeritageCard } from "@/components/HeritageCard";
import { PowerLinesCard } from "@/components/PowerLinesCard";
import { RoadContextCard } from "@/components/RoadContextCard";
import { SectionQualityMatrix } from "@/components/SectionQualityMatrix";
import { TerrainCard } from "@/components/TerrainCard";
import { useResultMapLayers } from "@/hooks/useResultMapLayers";
import type { AnalyzeResponse } from "@/lib/types";

export type ResultPanelProps = {
  result: AnalyzeResponse;
  /** Instancja mapy współdzielona z MapView przez page.tsx (patrz onMapReady). */
  map: maplibregl.Map | null;
};

/**
 * Panel wyniku analizy (AU-301): nagłówek i status nagłówkowy, karta podsumowania (rozwinięta), zwarta grupa
 * pobierania, przełączniki warstw i sekcje tematyczne; dane techniczne (geometria, macierz jakości, źródła,
 * ostrzeżenia) są w zwijanych sekcjach, domyślnie zwiniętych. Warstwy na mapie obsługuje `useResultMapLayers`.
 */
export function ResultPanel({ result, map }: ResultPanelProps) {
  const { toggleItems, handleToggleChange } = useResultMapLayers(result, map);

  return (
    <section className="analysis-card result-card" aria-live="polite">
      <div className="result-heading">
        <div>
          <span className="eyebrow">Wynik analizy</span>
          <h2>{result.area_composition?.display_name ?? result.parcel?.parcel_identifier ?? "Działka"}</h2>
        </div>
      </div>

      <CompletenessBar completeness={result.completeness} status={result.status} />

      <p className="result-disclaimer">
        Wynik ma charakter informacyjny i nie zastępuje dokumentów planistycznych
        ani decyzji administracyjnej.
      </p>
      {result.mpzp_zones.some((zone) => zone.assignment_method === "manual_user_input") && (
        <p className="manual-review" role="note" data-testid="manual-zone-result-note">
          Symbol strefy podano ręcznie — wynik jest częściowy, udział strefy w
          powierzchni działki jest nieustalony, a zależne parametry wymagają weryfikacji.
        </p>
      )}

      <ResultSummary result={result} />
      <ResultDownloads result={result} />

      <LayerToggle items={toggleItems} onChange={handleToggleChange} legendLabel="Warstwy na mapie" />

      <AreaCompositionCard composition={result.area_composition} />
      <MpzpSection
        zones={result.mpzp_zones}
        discovery={result.mpzp_discovery ?? null}
        acts={result.mpzp_acts ?? []}
        status={result.mpzp_status ?? null}
        generalProvisions={result.mpzp_general_provisions ?? []}
      />
      <PogSection result={result} />
      {result.pog && (
        <CompatibilityAssessmentCard assessment={result.pog.compatibility_assessment} />
      )}
      <InfrastructureSection items={result.infrastructure} />
      <RisksSection items={result.risks} sections={result.risk_sections ?? []} />
      <TerrainCard terrain={result.terrain} />
      <RoadContextCard road={result.road_context} />
      <BuildingsCard buildings={result.neighbour_buildings} />
      <PowerLinesCard value={result.power_lines} />
      <LandslidesCard value={result.landslides} />
      <GeologyCard value={result.geology} />
      <SoilsCard value={result.soils} />
      <SpecialZonesCard value={result.special_zones} />
      <NuisancesCard value={result.nuisances} />
      <HeritageCard value={result.heritage} />
      <LandCoverCard value={result.land_cover} />
      <EgibCard value={result.egib} />
      <MarketContext value={result.market} />
      <AccessibilityContext value={result.accessibility} />
      <PermitContext value={result.permits} />
      <AdditionalConstraints value={result.additional_constraints} />

      <GeometrySection result={result} />
      <CollapsibleSection title="Kompletność i świeżość danych" testId="section-quality">
        <SectionQualityMatrix matrix={result.section_quality} embedded />
      </CollapsibleSection>
      <SourcesSection sources={result.sources} />
      <WarningsSection warnings={result.warnings} />
    </section>
  );
}
