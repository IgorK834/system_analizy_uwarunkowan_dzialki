import { formatPlDate } from "@/lib/pogStatus";
import {
  aspectDescription,
  formatDegrees,
  formatMeters,
  formatNumber,
  formatPercent,
  profileChart,
  reasonLabel,
  terrainOrUnknown,
  terrainStatusLabel,
  terrainStatusNote,
} from "@/lib/terrain";
import type {
  SourceMetadata,
  TerrainEarthworksResult,
  TerrainReliefResult,
  TerrainResult,
  TerrainSunlightResult,
} from "@/lib/types";
import { label as codeLabel } from "@/lib/labels";

const PROFILE_WIDTH = 320;
const PROFILE_HEIGHT = 110;

/**
 * Rzeźba terenu działki (BK-301) i pochodne rastra NMT (BK-302).
 *
 * Wysokości są pokazywane wyłącznie dla zmierzonego wyniku. Brak pokrycia,
 * niedostępność usługi i zapis bez danych mają osobne komunikaty i nigdy nie są
 * prezentowane jako płaski teren.
 */
export function TerrainCard({ terrain }: { terrain: TerrainResult | null | undefined }) {
  const value = terrainOrUnknown(terrain);
  const note = terrainStatusNote(value);
  const reason = value.status === "available" ? null : reasonLabel(value.reason_code);

  return (
    <section className="result-section" aria-label="Rzeźba terenu (NMT)">
      <h3>Rzeźba terenu (NMT)</h3>
      <dl className="result-summary terrain-summary">
        <div>
          <dt>Status pomiaru</dt>
          <dd data-testid="terrain-status" data-status={value.status}>
            {terrainStatusLabel(value.status)}
            {reason ? ` (${reason})` : ""}
          </dd>
        </div>
        {value.status === "available" && (
          <>
            <div>
              <dt>Najniższa wysokość (Hmin)</dt>
              <dd data-testid="terrain-min">{formatMeters(value.min_height_m)}</dd>
            </div>
            <div>
              <dt>Najwyższa wysokość (Hmax)</dt>
              <dd data-testid="terrain-max">{formatMeters(value.max_height_m)}</dd>
            </div>
            <div>
              <dt>Deniwelacja</dt>
              <dd data-testid="terrain-height-difference">
                {formatMeters(value.height_difference_m)}
              </dd>
            </div>
          </>
        )}
        {value.grid_size_m != null && (
          <div>
            <dt>Siatka próbkowania</dt>
            <dd>{formatMeters(value.grid_size_m)}</dd>
          </div>
        )}
        {value.sampled_points != null && (
          <div>
            <dt>Punkty siatki</dt>
            <dd>{value.sampled_points.toLocaleString("pl-PL")}</dd>
          </div>
        )}
      </dl>
      {note && (
        <p
          className={value.status === "available" ? "result-preview" : "manual-review"}
          data-testid="terrain-note"
        >
          {note}
        </p>
      )}
      {value.elevation_note && <p className="field-hint">{value.elevation_note}</p>}
      <SourceLine source={value.source} testId="terrain-source" />
      {value.warnings.map((warning) => (
        <p key={warning} className="field-hint">
          {warning}
        </p>
      ))}
      <ReliefSection relief={value.relief} />
    </section>
  );
}

function ReliefSection({ relief }: { relief: TerrainReliefResult | null }) {
  if (!relief) {
    return (
      <p className="section-empty" data-testid="relief-missing">
        Nie liczono spadku, ekspozycji ani profilu dla tej analizy.
      </p>
    );
  }
  const reason = relief.status === "available" ? null : reasonLabel(relief.reason_code);
  return (
    <div className="terrain-relief" data-testid="terrain-relief" data-status={relief.status}>
      <h4>Spadek, ekspozycja i profil (raster NMT)</h4>
      {relief.status !== "available" && (
        <p className="manual-review" data-testid="relief-unavailable">
          Spadku, ekspozycji i profilu nie policzono — {terrainStatusLabel(relief.status)}
          {reason ? ` (${reason})` : ""}. Brak statystyk nie oznacza płaskiego terenu.
        </p>
      )}
      {relief.status === "available" && relief.slope && (
        <>
          <dl className="result-summary terrain-summary">
            <div>
              <dt>Rozdzielczość danych</dt>
              <dd data-testid="relief-resolution">{formatMeters(relief.resolution_m)}</dd>
            </div>
            <div>
              <dt>Zmierzona część działki</dt>
              <dd>{formatPercent(relief.valid_area_share_pct)}</dd>
            </div>
            <div>
              <dt>Ekspozycja</dt>
              <dd data-testid="relief-aspect">
                {relief.aspect ? aspectDescription(relief.aspect) : "—"}
              </dd>
            </div>
          </dl>
          <div className="result-table-scroll">
            <table className="result-table">
              <caption>Spadek terenu w obrysie działki</caption>
              <thead>
                <tr>
                  <th>Miara</th>
                  <th>Stopnie</th>
                  <th>Procent</th>
                </tr>
              </thead>
              <tbody>
                {(
                  [
                    ["Średni", relief.slope.mean_deg, relief.slope.mean_pct],
                    ["Mediana", relief.slope.median_deg, relief.slope.median_pct],
                    ["P90", relief.slope.p90_deg, relief.slope.p90_pct],
                    ["Maksymalny", relief.slope.max_deg, relief.slope.max_pct],
                  ] as const
                ).map(([label, degrees, percent]) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    <td>{formatDegrees(degrees)}</td>
                    <td>{formatPercent(percent)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="result-table-scroll">
            <table className="result-table" data-testid="relief-classes">
              <caption>Klasy nachylenia ({relief.slope_classes_version})</caption>
              <thead>
                <tr>
                  <th>Klasa</th>
                  <th>Powierzchnia</th>
                  <th>Udział</th>
                </tr>
              </thead>
              <tbody>
                {relief.slope_classes.map((item) => (
                  <tr key={item.class_id}>
                    <th scope="row">{item.label}</th>
                    <td>{formatNumber(item.area_sqm, 0)} m²</td>
                    <td>{formatPercent(item.share_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ProfileChart relief={relief} />
          <SunlightSection sunlight={relief.sunlight} />
          <EarthworksSection earthworks={relief.earthworks} />
          {relief.raster && (
            <p className="field-hint" data-testid="relief-raster">
              Raster {relief.raster.coverage_id}
              {relief.raster.vertical_datum ? `, układ wysokości ${relief.raster.vertical_datum}` : ""},{" "}
              {relief.raster.width_px}×{relief.raster.height_px} px (bufor{" "}
              {formatMeters(relief.raster.buffer_m)}); algorytm {relief.algorithm_version}
              {relief.raster.gdal_version ? `; ${relief.raster.gdal_version}` : ""}.
            </p>
          )}
        </>
      )}
      <SourceLine source={relief.source} testId="relief-source" />
      {relief.warnings.map((warning) => (
        <p key={warning} className="field-hint">
          {warning}
        </p>
      ))}
    </div>
  );
}

const formatHours = (value: number | null) =>
  value == null ? "nie policzono" : `${formatNumber(value, 1)} h`;
const formatCubic = (value: number | null) =>
  value == null ? "nie policzono" : `${formatNumber(value, 1)} m³`;

/** Nasłonecznienie sezonowe z NMT (#321): godziny Słońca w 4 datach; brak wyniku to nie 0 h. */
function SunlightSection({ sunlight }: { sunlight: TerrainSunlightResult | null | undefined }) {
  if (!sunlight) return null;
  if (sunlight.status !== "available") {
    return (
      <p className="manual-review" data-testid="terrain-sunlight-unavailable">
        Nasłonecznienia sezonowego nie policzono ({reasonLabel(sunlight.reason_code) ?? terrainStatusLabel(sunlight.status)}) — brak
        wyniku nie oznacza 0 godzin Słońca.
      </p>
    );
  }
  return (
    <div data-testid="terrain-sunlight">
      <table className="result-table">
        <caption>Nasłonecznienie sezonowe z NMT (godziny bezpośredniego Słońca na dobę)</caption>
        <thead>
          <tr>
            <th scope="col">Data</th>
            <th scope="col">Dzień</th>
            <th scope="col">Średnio</th>
            <th scope="col">Najmniej</th>
            <th scope="col">Najwięcej</th>
          </tr>
        </thead>
        <tbody>
          {sunlight.days.map((day) => (
            <tr key={day.label} data-testid="terrain-sunlight-day">
              <th scope="row">
                {day.label} ({day.day}.{String(day.month).padStart(2, "0")})
                {day.polar ? ` — ${day.polar}` : ""}
              </th>
              <td>{formatHours(day.day_length_h)}</td>
              <td>{formatHours(day.mean_sun_hours)}</td>
              <td>{formatHours(day.min_sun_hours)}</td>
              <td>{formatHours(day.max_sun_hours)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="field-hint">
        Model z założeniami ({sunlight.model_version}): {sunlight.assumptions.join("; ")}. {sunlight.relation_note}
      </p>
    </div>
  );
}

/** Objętość robót ziemnych z NMT (#321): wykop i nasyp [m³]; brak wyniku to nie 0 m³. */
function EarthworksSection({ earthworks }: { earthworks: TerrainEarthworksResult | null | undefined }) {
  if (!earthworks) return null;
  if (earthworks.status !== "available") {
    return (
      <p className="manual-review" data-testid="terrain-earthworks-unavailable">
        Objętości robót ziemnych nie policzono ({reasonLabel(earthworks.reason_code) ?? terrainStatusLabel(earthworks.status)}) — brak
        wyniku nie oznacza 0 m³.
      </p>
    );
  }
  return (
    <div data-testid="terrain-earthworks">
      <table className="result-table">
        <caption>Objętość robót ziemnych z NMT (wyrównanie działki)</caption>
        <thead>
          <tr>
            <th scope="col">Scenariusz</th>
            <th scope="col">Wykop</th>
            <th scope="col">Nasyp</th>
            <th scope="col">Maks. głębokość wykopu</th>
            <th scope="col">Maks. wysokość nasypu</th>
          </tr>
        </thead>
        <tbody>
          {earthworks.scenarios.map((item) => (
            <tr key={item.scenario_id} data-testid="terrain-earthworks-scenario">
              <th scope="row">
                {item.label}
                {item.plane_slope_pct != null ? ` (spadek płaszczyzny ${formatNumber(item.plane_slope_pct, 2)}%)` : ""}
              </th>
              <td>{formatCubic(item.cut_m3)}</td>
              <td>{formatCubic(item.fill_m3)}</td>
              <td>{formatMeters(item.max_cut_depth_m)}</td>
              <td>{formatMeters(item.max_fill_height_m)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="field-hint">
        Zmierzone piksele: {earthworks.pixel_count} ({formatNumber(earthworks.analysed_area_m2, 0)} m²,{" "}
        {formatPercent(earthworks.valid_area_share_pct)} pikseli działki); to pole rastra, nie ewidencyjne. {earthworks.method}{" "}
        Założenia: {earthworks.assumptions.join("; ")}.
      </p>
    </div>
  );
}

function ProfileChart({ relief }: { relief: TerrainReliefResult }) {
  const profile = relief.profile;
  if (!profile) return null;
  const chart = profileChart(profile, PROFILE_WIDTH, PROFILE_HEIGHT);
  const description =
    `Profil wysokościowy wzdłuż dłuższej osi działki: długość ${formatMeters(profile.length_m)}, ` +
    `krok ${formatMeters(profile.step_m)}, ${profile.samples.length} próbek` +
    (chart.missingCount ? `, w tym ${chart.missingCount} bez danych` : "") +
    (chart.minHeight != null
      ? `; wysokości od ${formatMeters(chart.minHeight)} do ${formatMeters(chart.maxHeight)}.`
      : "; brak wysokości do narysowania.");
  return (
    <figure className="terrain-profile" data-testid="relief-profile">
      {chart.segments.length > 0 && (
        <svg
          viewBox={`0 0 ${PROFILE_WIDTH} ${PROFILE_HEIGHT}`}
          role="img"
          aria-label={description}
          width="100%"
          height={PROFILE_HEIGHT}
        >
          <rect x="0" y="0" width={PROFILE_WIDTH} height={PROFILE_HEIGHT} className="terrain-profile-bg" />
          {chart.segments.map((points) => (
            <polyline key={points} points={points} className="terrain-profile-line" />
          ))}
        </svg>
      )}
      <figcaption className="field-hint">{description}</figcaption>
    </figure>
  );
}

function SourceLine({ source, testId }: { source: SourceMetadata | null; testId: string }) {
  if (!source) {
    return (
      <p className="section-empty" data-testid={testId}>
        Brak metadanych źródła NMT.
      </p>
    );
  }
  const fetched = formatPlDate(source.fetched_at);
  return (
    <p className="field-hint" data-testid={testId}>
      Źródło: {codeLabel("source", source.source_name)}
      {source.source_version ? ` (${source.source_version})` : ""}
      {fetched ? `, pobrano ${fetched}` : ""} · pewność {(source.confidence * 100).toFixed(0)}%
      {source.manual_review_required ? " · wymaga weryfikacji" : ""}
    </p>
  );
}
