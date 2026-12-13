import { CollapsibleSection } from "@/components/CollapsibleSection";
import { ExportDownloads } from "@/components/ExportDownloads";
import { ReportDownloadButton } from "@/components/ReportDownloadButton";
import type { AnalyzeResponse } from "@/lib/types";

/**
 * Jedna, zwarta grupa pobierania wyniku (AU-301): raport PDF i pakiet audytowy jako dwa przyciski, a pliki z obrysem
 * (GPX, KML, CSV, TXT, GeoJSON) w zwijanym przełączniku tej samej grupy. Długie opisy plików są schowane za przełącznikiem.
 */
export function ResultDownloads({ result }: { result: AnalyzeResponse }) {
  return (
    <div className="result-downloads" role="group" aria-label="Pobieranie wyniku">
      <ReportDownloadButton
        key={result.analysis_id ?? "unsaved-analysis"}
        analysisId={result.analysis_id}
        accessToken={result.access_token}
        parcelIdentifier={result.parcel?.parcel_identifier ?? null}
        areaName={result.area_composition?.display_name ?? null}
      />
      {result.parcel && result.analysis_id != null && (
        <CollapsibleSection title="Pliki z obrysem" headingLevel="none" testId="section-exports">
          <ExportDownloads analysisId={result.analysis_id} accessToken={result.access_token} />
        </CollapsibleSection>
      )}
    </div>
  );
}
