"use client";

import { type KeyboardEvent, type MouseEvent, useEffect, useId, useRef, useState } from "react";

import { PogAreaSummary } from "@/components/PogAreaSummary";
import { PogSwatch } from "@/components/PogLegend";
import { getPogFeatureDetails } from "@/lib/api";
import type { PogStatusFilter } from "@/lib/pogLayers";
import {
  type PogLayerStatus,
  inspectorEmptyMessage,
  layerMinZoom,
  layersLoadedAtZoom,
} from "@/lib/pogLayerState";
import { formatPlDate, legalStatusShort } from "@/lib/pogStatus";
import { verifiedHttpsHref } from "@/lib/safeLink";
import {
  POG_PARAMETER_BY_THEME,
  type PogParameterName,
  type PogThemeId,
  formatThemeValue,
  themeById,
} from "@/lib/pogThemes";
import { legalStatusStyle, overlayStyle, zoneLabel } from "@/lib/pogZones";
import type {
  PogActTileProperties,
  PogFeatureDetails,
  PogInspectorHit,
  PogPointQuery,
  PogZoneTileProperties,
} from "@/lib/types";
import { hasLabel, label as codeLabel } from "@/lib/labels";

/**
 * Jedno sformułowanie braku danych w inspektorze (parametr bez wartości, brak profili, brak daty). Legenda mapy i raport
 * zachowują etykietę `null_style.label` z `shared/pog-presentation.json` („brak wartości w danych”) — jej zmiana zmienia
 * skrót semantyczny referencyjnych map raportu.
 */
const MISSING_DATA = "brak danych";

type ObjectHit = Exclude<PogInspectorHit, { layer: "act_boundary" }>;
type ActHit = Extract<PogInspectorHit, { layer: "act_boundary" }>;

type DetailsEntry =
  | { status: "loading" }
  | { status: "ready"; details: PogFeatureDetails }
  | { status: "error" };

/**
 * Szczegóły spoza kafla MVT dla trafień obiektów (strefy, OUZ/OZS/OSDIS) — pobierane w tle ze stanu krajowego, z
 * którego pochodzi mapa. Panel pokazuje dane z kafla natychmiast; błąd szczegółów niczego nie zeruje. Granica aktu
 * (przegląd krajowy) nie ma osobnych szczegółów — jej atrybuty są w kaflu.
 */
function useFeatureDetails(hits: PogInspectorHit[], stateId: number | null): Record<string, DetailsEntry> {
  const [entries, setEntries] = useState<Record<string, DetailsEntry>>({});
  useEffect(() => {
    const controller = new AbortController();
    const objects = hits.filter((hit): hit is ObjectHit => hit.layer !== "act_boundary");
    if (stateId === null) {
      setEntries({});
      return () => controller.abort();
    }
    setEntries(Object.fromEntries(objects.map((hit) => [hit.key, { status: "loading" }])));
    for (const hit of objects) {
      void getPogFeatureDetails(stateId, hit.properties.feature_id, { signal: controller.signal })
        .then((details) => {
          if (controller.signal.aborted) return;
          setEntries((current) => ({ ...current, [hit.key]: { status: "ready", details } }));
        })
        .catch(() => {
          if (controller.signal.aborted) return;
          setEntries((current) => ({ ...current, [hit.key]: { status: "error" } }));
        });
    }
    return () => controller.abort();
  }, [hits, stateId]);
  return entries;
}

function LegalStatusLine({ status }: { status: PogZoneTileProperties["legal_status"] }) {
  const style = legalStatusStyle(status);
  return (
    <p className="pog-inspector-status">
      Status aktu: <strong>{legalStatusShort(status)}</strong>
      {style.badge && (
        <span className="pog-non-binding-badge pog-inline-badge" data-testid="pog-inspector-badge">
          <PogSwatch color="#fff4dc" outline="#3d3d3d" pattern={style.pattern} dash={style.line_dasharray} />{" "}
          {style.badge}
        </span>
      )}
    </p>
  );
}

/**
 * Profile funkcjonalne jako etykiety słownika (np. „teren usług”), nie surowe kody `KPT-*` (issue 335). Do czasu pobrania
 * szczegółów pokazujemy komunikat ładowania; kody są ostatecznością, gdy szczegóły są niedostępne albo słownik nie zna
 * kodu — wtedy z jawnym dopiskiem.
 */
/** Nazwa profilu: słownik wspólny (jedna nazwa w UI i PDF), potem etykieta z danych, na końcu etykieta zastępcza. */
function profileLabel(code: string, fromData: string | null | undefined): string {
  return hasLabel("profile", code) ? codeLabel("profile", code) : (fromData ?? codeLabel("profile", code));
}

function profileText(
  codes: string | undefined,
  details: PogFeatureDetails["primary_profiles"] | undefined,
  state: DetailsEntry["status"] | "unavailable",
) {
  if (details && details.length > 0) {
    return details.map((profile) => profileLabel(profile.code, profile.label)).join("; ");
  }
  if (!codes) return MISSING_DATA;
  if (state === "loading") return "Wczytywanie nazw profili…";
  const list = codes.split(",").map((code) => code.trim()).filter(Boolean);
  const known = list.filter((code) => hasLabel("profile", code)).map((code) => codeLabel("profile", code));
  const unknown = list.length - known.length;
  const parts = unknown > 0 ? [...known, `profile bez nazwy w słowniku: ${unknown}`] : known;
  return `${parts.join("; ")} (nazwy profili niedostępne)`;
}

function DetailsNote({ entry, stateId }: { entry: DetailsEntry | undefined; stateId: number | null }) {
  if (!entry || entry.status === "ready") return null;
  return (
    <p className="layer-toggle-status" data-testid="pog-inspector-details-state">
      {entry.status === "loading"
        ? `Pobieranie szczegółów ze stanu #${stateId}…`
        : `Szczegóły niedostępne — powyżej dane z kafla stanu #${stateId}.`}
    </p>
  );
}

function ExternalLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}

/**
 * Linia nagłówka karty strefy: „Uchwała … · obowiązuje od … · opublikowano …” (parytet z kartą RPOG). Brakujące
 * elementy pomijamy; gdy szczegółów nie ma wcale, linii nie ma.
 */
function ActHeaderLine({ act }: { act: PogFeatureDetails["act"] }) {
  const resolution = act.resolution_number
    ? `${act.resolution_number}${act.resolution_date ? ` z dnia ${formatPlDate(act.resolution_date)}` : ""}`
    : null;
  const validFrom = formatPlDate(act.legal_valid_from);
  const validTo = formatPlDate(act.legal_valid_to);
  const published = formatPlDate(act.ru_publish_date);
  const parts: Array<{ key: string; text: string; testId?: string }> = [
    { key: "resolution", text: resolution ? `Uchwała ${resolution}` : `Uchwała: ${MISSING_DATA}`, testId: "pog-inspector-resolution" },
    {
      key: "valid",
      text: validFrom ? `obowiązuje od ${validFrom}${validTo ? ` do ${validTo}` : ""}` : `obowiązuje od: ${MISSING_DATA}`,
      testId: "pog-inspector-valid-from",
    },
    {
      key: "published",
      text: published ? `opublikowano ${published}` : `opublikowano: ${MISSING_DATA}`,
      testId: "pog-inspector-published",
    },
  ];
  return (
    <p className="pog-inspector-label" data-testid="pog-inspector-act-line">
      {parts.map((part, index) => (
        <span key={part.key} data-testid={part.testId}>
          {index > 0 ? " · " : ""}
          {part.text}
        </span>
      ))}
    </p>
  );
}

/** Akt, uchwała, dziennik urzędowy, daty i odnośniki — z kafla (identyfikator) i ze szczegółów (reszta). */
function ActDetails({
  actId,
  entry,
}: {
  actId: string;
  entry?: DetailsEntry;
}) {
  const act = entry?.status === "ready" ? entry.details.act : null;
  const effective = formatPlDate(act?.effective_date);
  const versionStarted = formatPlDate(act?.version_started_on);
  const cardHref = verifiedHttpsHref(act?.ru_act_url, true);
  const documentHref = verifiedHttpsHref(act?.document_link, true);
  return (
    <>
      <dt>Akt</dt>
      <dd>
        <span className="pog-inspector-id">{actId}</span>
        {act?.name && <span>. {act.name}</span>}
      </dd>
      {act?.official_journal && (
        <>
          <dt>Dziennik Urzędowy</dt>
          <dd data-testid="pog-inspector-journal">{act.official_journal}</dd>
        </>
      )}
      {(effective || versionStarted) && (
        <>
          <dt>Daty</dt>
          <dd data-testid="pog-inspector-dates">
            {[
              effective ? `wejście w życie ${effective}` : null,
              versionStarted ? `wersja aktu od ${versionStarted}` : null,
            ]
              .filter(Boolean)
              .join("; ")}
          </dd>
        </>
      )}
      {(cardHref || documentHref) && (
        <>
          <dt>Źródło</dt>
          <dd data-testid="pog-inspector-links">
            {cardHref && <ExternalLink href={cardHref}>Karta aktu w Rejestrze Urbanistycznym</ExternalLink>}
            {cardHref && documentHref && " · "}
            {documentHref && <ExternalLink href={documentHref}>Tekst uchwały</ExternalLink>}
          </dd>
        </>
      )}
      {act?.data_release_id != null && (
        <>
          <dt>Wydanie danych</dt>
          <dd data-testid="pog-inspector-release">
            #{act.data_release_id}
            {act.release_label ? ` (${act.release_label})` : ""}
          </dd>
        </>
      )}
    </>
  );
}

function ZoneHit({
  hit,
  entry,
  stateId,
}: {
  hit: Extract<PogInspectorHit, { layer: "zones" }>;
  entry?: DetailsEntry;
  stateId: number | null;
}) {
  const zone = hit.properties;
  const headingId = useId();
  const [showSummary, setShowSummary] = useState(false);
  const details = entry?.status === "ready" ? entry.details : null;
  return (
    <article className="pog-inspector-hit" aria-labelledby={headingId} data-testid="pog-inspector-zone">
      <h3 id={headingId}>
        {zone.designation ?? zone.symbol ? `${zone.designation ?? zone.symbol}: ` : ""}
        {zoneLabel(zone.zone_code)}
      </h3>
      {(details?.label ?? zone.label) && <p className="pog-inspector-label">{details?.label ?? zone.label}</p>}
      {details && <ActHeaderLine act={details.act} />}
      <LegalStatusLine status={zone.legal_status} />
      <dl className="pog-inspector-list">
        {(Object.entries(POG_PARAMETER_BY_THEME) as Array<[Exclude<PogThemeId, "zones">, PogParameterName]>).map(
          ([themeId, property]) => {
            const theme = themeById(themeId);
            return (
              <div key={property} className="pog-inspector-row">
                <dt>{theme.label}</dt>
                <dd data-testid={`pog-inspector-${property}`}>
                  {zone[property] == null ? MISSING_DATA : formatThemeValue(theme, zone[property])}
                </dd>
              </div>
            );
          },
        )}
        <dt>Profil podstawowy</dt>
        <dd data-testid="pog-inspector-primary-profiles">
          {profileText(zone.primary_profiles, details?.primary_profiles, entry?.status ?? "unavailable")}
        </dd>
        <dt>Profil dodatkowy</dt>
        <dd data-testid="pog-inspector-additional-profiles">{profileText(zone.additional_profiles, details?.additional_profiles, entry?.status ?? "unavailable")}</dd>
        <ActDetails actId={zone.act_id} entry={entry} />
        {zone.feature_version && (
          <>
            <dt>Wersja obiektu</dt>
            <dd>{zone.feature_version}</dd>
          </>
        )}
      </dl>
      {zone.parameters_informational && (
        <p className="layer-toggle-status">Parametry mają charakter informacyjny (PDF/uzasadnienie).</p>
      )}
      <DetailsNote entry={entry} stateId={stateId} />
      <button
        type="button"
        className="secondary-button"
        aria-expanded={showSummary}
        onClick={() => setShowSummary((value) => !value)}
      >
        {showSummary ? "Ukryj strukturę stref" : "Struktura stref aktu i gminy"}
      </button>
      {showSummary && stateId !== null && (
        <PogAreaSummary
          stateId={stateId}
          actId={zone.act_id}
          teryt={zone.teryt ?? null}
          legalStatus={zone.legal_status}
        />
      )}
    </article>
  );
}

function OverlayHit({ hit, entry }: { hit: Exclude<ObjectHit, { layer: "zones" }>; entry?: DetailsEntry }) {
  const style = overlayStyle(hit.layer);
  const overlay = hit.properties;
  const details = entry?.status === "ready" ? entry.details : null;
  return (
    <li className="pog-inspector-overlay" data-testid="pog-inspector-overlay" data-layer={hit.layer}>
      <PogSwatch color="#ffffff" pattern={style.pattern} outline={style.outline} dash={style.line_dasharray} />
      <span>
        <strong>{style.short_label}</strong> — {style.label}
        {overlay.symbol ? ` (${overlay.symbol})` : ""}
        {(details?.label ?? overlay.label) ? `: ${details?.label ?? overlay.label}` : ""}.{" "}
        Status: {legalStatusShort(overlay.legal_status)}
        {details?.act.resolution_number ? `; uchwała ${details.act.resolution_number}` : ""}.
      </span>
    </li>
  );
}

/** Granica aktu z przeglądu krajowego: status, uchwała i daty z kafla; strefy pojawiają się po przybliżeniu. */
function ActBoundaryHit({
  hit,
  stateId,
  zonesMinZoom,
}: {
  hit: ActHit;
  stateId: number | null;
  zonesMinZoom: number | null;
}) {
  const act: PogActTileProperties = hit.properties;
  const headingId = useId();
  const [showSummary, setShowSummary] = useState(false);
  const resolution = act.resolution_number
    ? `${act.resolution_number}${act.resolution_date ? ` z dnia ${formatPlDate(act.resolution_date)}` : ""}`
    : null;
  const effective = formatPlDate(act.effective_date);
  const validFrom = formatPlDate(act.valid_from);
  const versionStarted = formatPlDate(act.version_started_on);
  return (
    <article className="pog-inspector-hit" aria-labelledby={headingId} data-testid="pog-inspector-act">
      <h3 id={headingId}>{act.label ?? act.act_id}</h3>
      <LegalStatusLine status={act.legal_status} />
      <dl className="pog-inspector-list">
        <dt>Akt</dt>
        <dd>
          <span className="pog-inspector-id">{act.act_id}</span>
          {act.act_version ? `, wersja ${act.act_version}` : ""}
        </dd>
        {resolution && (
          <>
            <dt>Uchwała</dt>
            <dd data-testid="pog-inspector-resolution">{resolution}</dd>
          </>
        )}
        {(effective || validFrom || versionStarted) && (
          <>
            <dt>Daty</dt>
            <dd data-testid="pog-inspector-dates">
              {[
                effective ? `wejście w życie ${effective}` : null,
                validFrom ? `obowiązuje od ${validFrom}` : null,
                versionStarted ? `wersja aktu od ${versionStarted}` : null,
              ]
                .filter(Boolean)
                .join("; ")}
            </dd>
          </>
        )}
      </dl>
      <p className="layer-toggle-status">
        Przybliż mapę{zonesMinZoom !== null ? ` (od ${zonesMinZoom})` : ""}, aby zobaczyć strefy planistyczne tego aktu i ich
        parametry.
      </p>
      {stateId !== null && (
        <button
          type="button"
          className="secondary-button"
          aria-expanded={showSummary}
          onClick={() => setShowSummary((value) => !value)}
        >
          {showSummary ? "Ukryj strukturę stref" : "Struktura stref aktu i gminy"}
        </button>
      )}
      {showSummary && stateId !== null && (
        <PogAreaSummary
          stateId={stateId}
          actId={act.act_id}
          teryt={act.teryt ?? null}
          legalStatus={act.legal_status}
        />
      )}
    </article>
  );
}

export type PogFeatureInspectorProps = {
  query: PogPointQuery;
  layerStatus: PogLayerStatus;
  statusFilter: PogStatusFilter;
  statusFilterLabel: string;
  analyzing?: boolean;
  onAnalyze: (lon: number, lat: number) => void;
  onClose: () => void;
};

const COORDINATE = new Intl.NumberFormat("pl-PL", { minimumFractionDigits: 5, maximumFractionDigits: 5 });

/**
 * Inspektor wskazanego punktu mapy POG (BK-404). Pokazuje natychmiast dane
 * wszystkich wyrenderowanych obiektów w punkcie (strefy, OUZ/OZS/OSDIS, a na
 * przeglądzie krajowym granica aktu) z przypiętego stanu krajowego — bez
 * uruchamiania analizy. Pełną analizę działki
 * uruchamia wyłącznie osobny przycisk. Brak trafień jest opisany w kontekście
 * stanu warstwy i pokrycia, nigdy jako „brak planu”.
 */
export function PogFeatureInspector({
  query,
  layerStatus,
  statusFilter,
  statusFilterLabel,
  analyzing = false,
  onAnalyze,
  onClose,
}: PogFeatureInspectorProps) {
  const headingRef = useRef<HTMLHeadingElement | null>(null);
  const returnFocus = useRef<Element | null>(null);
  const headingId = useId();
  const entries = useFeatureDetails(query.hits, query.stateId);

  useEffect(() => {
    if (returnFocus.current === null && typeof document !== "undefined") {
      returnFocus.current = document.activeElement;
    }
    headingRef.current?.focus();
  }, [query]);

  const close = () => {
    onClose();
    const target = returnFocus.current;
    if (target instanceof HTMLElement && target.isConnected) target.focus();
  };

  const zones = query.hits.filter(
    (hit): hit is Extract<PogInspectorHit, { layer: "zones" }> => hit.layer === "zones",
  );
  const overlays = query.hits.filter(
    (hit): hit is Exclude<ObjectHit, { layer: "zones" }> => hit.layer !== "zones" && hit.layer !== "act_boundary",
  );
  // Granica aktu jest pokazywana osobno tylko wtedy, gdy w punkcie nie ma stref (przegląd krajowy, mały zoom).
  const acts = zones.length === 0 ? query.hits.filter((hit): hit is ActHit => hit.layer === "act_boundary") : [];
  const stateId = query.stateId;
  // Strefy i obszary OUZ/OZS/OSDIS są w kaflach dopiero od progów zoomu ze stanu — poniżej nich pusta lista nie jest „brakiem”.
  const registry = layerStatus.registry;
  const zonesLoaded = layersLoadedAtZoom(registry, ["zones"], query.zoom);
  const overlaysLoaded = layersLoadedAtZoom(registry, ["ouz", "downtown", "social_infrastructure_standard"], query.zoom);
  const zonesMinZoom = layerMinZoom(registry, ["zones"]);
  const overlaysMinZoom = layerMinZoom(registry, ["ouz", "downtown", "social_infrastructure_standard"]);
  const empty = inspectorEmptyMessage(
    layerStatus,
    query,
    statusFilter === "all" ? null : statusFilterLabel,
  );

  return (
    // Kliknięcie i Escape w inspektorze nie mogą dotrzeć do mapy (nie uruchamiają analizy ani zamknięcia);
    // sama sekcja nie jest kontrolką — działanie wykonują przyciski wewnątrz.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
    <section
      className="analysis-card pog-inspector"
      aria-labelledby={headingId}
      data-testid="pog-inspector"
      onClick={(event: MouseEvent) => event.stopPropagation()}
      onKeyDown={(event: KeyboardEvent) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          close();
        }
      }}
    >
      <header className="pog-inspector-header">
        <h2 id={headingId} ref={headingRef} tabIndex={-1}>
          Plan ogólny w punkcie {COORDINATE.format(query.lat)}, {COORDINATE.format(query.lon)}
        </h2>
        <button type="button" className="secondary-button" onClick={close} aria-label="Zamknij inspektor (Escape)">
          Zamknij
        </button>
      </header>
      <p className="pog-inspector-source">
        Dane z kafli mapy{stateId !== null ? ` — stan krajowy #${stateId}` : ""}; podgląd bez
        uruchamiania analizy działki.
      </p>

      {query.hits.length === 0 ? (
        <p className="pog-inspector-empty" data-testid="pog-inspector-empty" data-kind={empty.kind}>
          {empty.text}
        </p>
      ) : (
        <>
          {zones.length > 1 && (
            <p className="layer-toggle-status">W punkcie nakłada się {zones.length} stref — pokazano wszystkie.</p>
          )}
          {zones.length === 0 && acts.length === 0 && (
            <p
              className="pog-inspector-empty"
              data-testid="pog-inspector-no-zone"
              data-kind={empty.kind === "no_object" && !zonesLoaded ? "zoom" : empty.kind}
            >
              {empty.kind === "no_object"
                ? zonesLoaded
                  ? `W tym punkcie stan #${stateId} nie zawiera strefy planistycznej (luka w danych aktu). ` +
                    "To nie jest urzędowe potwierdzenie braku planu."
                  : `Strefy planistyczne są w kaflach od przybliżenia ${zonesMinZoom} — przybliż mapę, aby je sprawdzić w tym punkcie.`
                : empty.text}
            </p>
          )}
          {acts.map((hit) => (
            <ActBoundaryHit key={hit.key} hit={hit} stateId={stateId} zonesMinZoom={zonesMinZoom} />
          ))}
          {zones.map((hit) => (
            <ZoneHit key={hit.key} hit={hit} entry={entries[hit.key]} stateId={stateId} />
          ))}
          <section className="pog-inspector-overlays" aria-label="OUZ, OZS i OSDIS w punkcie">
            <h3>OUZ / OZS / OSDIS w punkcie</h3>
            {overlays.length > 0 ? (
              <ul className="pog-legend-list">
                {overlays.map((hit) => (
                  <OverlayHit key={hit.key} hit={hit} entry={entries[hit.key]} />
                ))}
              </ul>
            ) : (
              <p
                className="layer-toggle-status"
                data-testid="pog-inspector-no-overlays"
                data-kind={empty.kind === "no_object" && !overlaysLoaded ? "zoom" : empty.kind}
              >
                {empty.kind === "no_object"
                  ? overlaysLoaded
                    ? `W tym punkcie stan #${stateId} nie zawiera obszarów OUZ, OZS ani OSDIS.`
                    : `Obszary OUZ, OZS i OSDIS są w kaflach od przybliżenia ${overlaysMinZoom} — przybliż mapę, aby je sprawdzić w tym punkcie.`
                  : empty.text}
              </p>
            )}
          </section>
        </>
      )}

      <div className="pog-inspector-actions">
        <button
          type="button"
          className="primary-button"
          disabled={analyzing}
          onClick={(event: MouseEvent) => {
            event.stopPropagation();
            onAnalyze(query.lon, query.lat);
          }}
        >
          Analizuj działkę w tym punkcie
        </button>
        <p className="layer-toggle-status">
          Pełna analiza (działka ULDK, MPZP, POG, ryzyka) uruchamia się dopiero po kliknięciu przycisku.
        </p>
      </div>
    </section>
  );
}
