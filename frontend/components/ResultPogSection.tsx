import { ConfidenceBadge } from "@/components/ConfidenceBadge";
import { ImportRequestButton } from "@/components/CoverageLayer";
import { PogOfficialSources } from "@/components/PogOfficialSources";
import { PogZoneShareChart } from "@/components/PogZoneShareChart";
import { evidenceReference, label as codeLabel } from "@/lib/labels";
import {
  areaMembershipLabel,
  coverageStatusLabel,
  dataAvailabilityLabel,
  formatPlDate,
  legalStatusLabel,
  pogStatusNotes,
} from "@/lib/pogStatus";
import { verifiedHttpsHref } from "@/lib/safeLink";
import type { AnalyzeResponse, PogZoneResult } from "@/lib/types";

/** Kod gminy (6 cyfr) do zlecenia importu POG; dla terenu z działek — pierwszej działki, dla wielokąta — brak. */
function pogImportTerc(result: AnalyzeResponse): string {
  const composition = result.area_composition;
  if (composition) return composition.parts.find((part) => part.parcel_identifier)?.parcel_identifier?.slice(0, 6) ?? "";
  return result.parcel?.parcel_identifier.slice(0, 6) ?? "";
}

export function PogSection({ result }: { result: AnalyzeResponse }) {
  const pog = result.pog;
  const legalDisclaimer =
    pog?.raw_attributes && typeof pog.raw_attributes === "object"
      ? (pog.raw_attributes as { scenario?: { legal_disclaimer?: string | null } })
          .scenario?.legal_disclaimer ?? null
      : null;

  return (
    <section className="result-section" aria-label="Plan Ogólny Gminy i OUZ">
      <h3>Plan Ogólny Gminy (POG)</h3>
      {result.warnings.some((warning) => warning.code === "NO_LOCAL_RELEASE") && <p className="manual-review">
        Brak lokalnych danych (≠ brak planu). <a href="#coverage-panel">Sprawdź pokrycie</a>{" "}
        {pogImportTerc(result) && <ImportRequestButton terc={pogImportTerc(result)} />}
      </p>}
      {!pog && (
        <p className="section-empty">
          Niedostępne — brak danych POG dla tej działki.
        </p>
      )}
      {pog && (
        <>
          <dl className="result-summary" aria-label="Status POG">
            <div>
              <dt>Status prawny aktu</dt>
              <dd data-testid="pog-legal-status">{legalStatusLabel(pog.legal_status)}</dd>
            </div>
            <div>
              <dt>Zakres danych przestrzennych</dt>
              <dd data-testid="pog-coverage-status">{coverageStatusLabel(pog.coverage_status)}</dd>
            </div>
            <div>
              <dt>Aktualność źródła</dt>
              <dd data-testid="pog-data-availability">
                {dataAvailabilityLabel(pog.data_availability)}
                {pog.status_confirmed_at
                  ? ` (potwierdzono ${formatPlDate(pog.status_confirmed_at)})`
                  : ""}
              </dd>
            </div>
            {pog.legal_status_evidence && (
              <div>
                <dt>Podstawa statusu</dt>
                <dd>
                  {codeLabel("source", pog.legal_status_evidence.source_name)}
                  {pog.legal_status_evidence.raw_value
                    ? ` — kod ${pog.legal_status_evidence.raw_value}`
                    : ""}
                </dd>
              </div>
            )}
            {pog.coverage_evidence && (
              <div>
                <dt>Potwierdzenie braku aktu</dt>
                <dd>
                  {codeLabel("source", pog.coverage_evidence.source_name)}
                  {pog.coverage_evidence.reference ? ` — ${evidenceReference(pog.coverage_evidence.reference)}` : ""}
                </dd>
              </div>
            )}
            <div>
              <dt>Strefa planistyczna</dt>
              <dd>{pog.zone_type ?? pog.planning_zone ?? "—"}</dd>
            </div>
            <div>
              <dt>Obszar uzupełnienia zabudowy (OUZ)</dt>
              <dd>{areaMembershipLabel(pog.in_ouz, pog.coverage_status)}</dd>
            </div>
            <div>
              <dt>Obszar śródmiejski</dt>
              <dd>{areaMembershipLabel(pog.in_downtown_area, pog.coverage_status)}</dd>
            </div>
          </dl>
          <PogZoneShareChart zones={pog.zones} />
          {pog.zones.length > 0 && (
            <div className="result-table-scroll">
              <table className="result-table">
                <caption>Strefy POG przecinające działkę</caption>
                <thead>
                  <tr>
                    <th>Strefa</th><th>Powierzchnia</th><th>Udział</th>
                    <th>Intensywność</th><th>Wysokość</th>
                    <th>Zabudowa</th><th>Biologicznie czynna</th><th>Źródło</th>
                  </tr>
                </thead>
                <tbody>
                  {pog.zones.map((zone) => (
                    <tr key={zone.id}>
                      <th scope="row">{zone.symbol ?? zone.type}{zone.label ? ` — ${zone.label}` : ""}</th>
                      <td>{zone.area_sqm.toFixed(1)} m²</td>
                      <td>{zone.area_pct.toFixed(1)}%</td>
                      <td>{formatOptional(zone.max_overground_floor_area_ratio)}</td>
                      <td>{formatOptional(zone.max_building_height_m, "m")}</td>
                      <td>{formatOptional(zone.max_building_coverage_pct, "%")}</td>
                      <td>{formatOptional(zone.min_biologically_active_pct, "%")}</td>
                      <td>
                        <ZoneSourceLink href={verifiedHttpsHref(zone.gml_url, zone.gml_url_verified)} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {(pog.topological_slivers?.length ?? 0) > 0 && (
            <p className="field-hint pog-sliver-note" data-testid="pog-sliver-note">
              {sliverNote(pog.topological_slivers ?? [])}
            </p>
          )}
          {pog.social_infrastructure_standard_areas.length > 0 && (
            <p className="result-preview">
              Standardy dostępności infrastruktury społecznej: {pog.social_infrastructure_standard_areas.length}
            </p>
          )}
          {pogStatusNotes(pog).map((note) => (
            <p key={note} className="field-hint pog-status-note">
              {note}
            </p>
          ))}
          {pog.manual_review_required && (
            <p className="manual-review">Wynik POG wymaga ręcznej weryfikacji.</p>
          )}
          {pog.act && <PogOfficialSources act={pog.act} />}
          {legalDisclaimer && <p className="legal-disclaimer">{legalDisclaimer}</p>}
          <ConfidenceBadge source={pog.source} />
        </>
      )}
    </section>
  );
}

const SLIVER_FORMAT = new Intl.NumberFormat("pl-PL", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Nota o pominiętych artefaktach styku stref: liczba, łączne pole i udział (zachowane w zapisie analizy). */
function sliverNote(slivers: PogZoneResult[]): string {
  const area = slivers.reduce((sum, zone) => sum + zone.area_sqm, 0);
  const share = slivers.reduce((sum, zone) => sum + zone.area_pct, 0);
  const noun = slivers.length === 1 ? "artefakt" : slivers.length < 5 ? "artefakty" : "artefaktów";
  return (
    `Pominięto ${slivers.length} ${noun} styku sąsiednich stref (łącznie ${SLIVER_FORMAT.format(area)} m², ` +
    `${SLIVER_FORMAT.format(share)}% działki) — nie są strefami planistycznymi działki i nie wchodzą do tabeli; ` +
    "zachowano je w zapisie analizy."
  );
}

function ZoneSourceLink({ href }: { href: string | null }) {
  return href ? (
    <a href={href} target="_blank" rel="noopener noreferrer">
      GML
    </a>
  ) : (
    <>—</>
  );
}

function formatOptional(value: number | null, unit = ""): string {
  return value === null ? "—" : `${value}${unit ? ` ${unit}` : ""}`;
}
