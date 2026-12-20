"use client";

import type { AnalysisJobStatus, AnalysisSectionStatus } from "@/lib/types";

const STATUS_LABELS: Record<AnalysisSectionStatus, string> = {
  pending: "oczekuje",
  running: "w toku",
  done: "gotowe",
  failed: "błąd",
  cancelled: "anulowano",
};

const STATUS_MARKS: Record<AnalysisSectionStatus, string> = {
  pending: "○",
  running: "◐",
  done: "✓",
  failed: "✕",
  cancelled: "–",
};

type Props = {
  /** Stan zadania z pollingu; `null`, gdy analiza idzie ścieżką synchroniczną (jeszcze bez postępu). */
  progress: AnalysisJobStatus | null;
  onCancel?: () => void;
};

/** Identyfikator i powierzchnia działki z wyniku cząstkowego sekcji „Działka” — pierwsze, co użytkownik widzi przed końcem analizy. */
function partialParcelSummary(progress: AnalysisJobStatus): string | null {
  const parcel = progress.partial_results.parcel?.parcel as
    | { parcel_identifier?: string; metrics?: { area_sqm?: number } }
    | undefined;
  if (!parcel?.parcel_identifier) return null;
  const area = parcel.metrics?.area_sqm;
  const areaText =
    typeof area === "number" ? ` · ${new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 0 }).format(area)} m²` : "";
  return `Działka ${parcel.parcel_identifier}${areaText}`;
}

/** Karta „Trwa analiza” z postępem per sekcja i przyciskiem anulowania (#338). */
export function AnalysisProgress({ progress, onCancel }: Props) {
  const summary = progress ? partialParcelSummary(progress) : null;
  const queued = progress?.status === "queued";

  return (
    <div
      className="analysis-card analysis-loading analysis-progress"
      role="status"
      aria-live="polite"
      data-testid="analysis-progress"
    >
      <div className="analysis-progress-head">
        <span className="spinner" aria-hidden="true" />
        <span>{queued ? "Analiza czeka w kolejce…" : "Trwa analiza działki…"}</span>
        {onCancel && (
          <button type="button" className="secondary-button analysis-progress-cancel" onClick={onCancel}>
            Anuluj
          </button>
        )}
      </div>
      {summary && <p className="analysis-progress-parcel">{summary}</p>}
      {progress && (
        <ol className="analysis-progress-list" aria-label="Postęp analizy">
          {progress.sections.map((section) => (
            <li key={section.key} className={`analysis-progress-item is-${section.status}`} data-status={section.status}>
              <span className="analysis-progress-mark" aria-hidden="true">
                {STATUS_MARKS[section.status]}
              </span>
              <span className="analysis-progress-label">{section.label}</span>
              <span className="analysis-progress-state">{STATUS_LABELS[section.status]}</span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
