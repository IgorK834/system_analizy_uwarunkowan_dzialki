import {
  additionalOrUnknown,
  additionalReasonLabel,
  additionalStatusLabel,
  formatDbClass,
  formatHours,
  formatRatio,
  formatSharePct,
  formatSqm,
  noiseIndicatorLabel,
} from "@/lib/additional";
import type { AdditionalCategory, AdditionalConstraintsResult } from "@/lib/types";

function Values({ item }: { item: AdditionalCategory }) {
  if (item.hydrogeology.length > 0) {
    return (
      <ul>
        {item.hydrogeology.map((hit) => (
          <li key={`${hit.layer}-${hit.number}-${hit.name}`}>
            {hit.layer_label} nr {hit.number ?? "nie określono"} „{hit.name ?? "nie określono"}” (
            {hit.rank ?? "nie określono"}, {hit.documentation_state ?? "nie określono"}
            {hit.documentation_year ? `, rok ${hit.documentation_year}` : ""}): {formatSqm(hit.overlap_sqm)} ={" "}
            {hit.overlap_share_pct.toFixed(1).replace(".", ",")}% działki
            {hit.depth_from_m !== null && hit.depth_to_m !== null ? `; głębokość ${hit.depth_from_m}–${hit.depth_to_m} m` : ""}
          </li>
        ))}
      </ul>
    );
  }
  if (item.noise && item.noise.length > 0) {
    return (
      <ul data-testid="noise-values">
        {item.noise.map((hit) => (
          <li key={`${hit.source_kind}-${hit.indicator}-${hit.db_low}`}>
            {hit.source_label}, {noiseIndicatorLabel(hit.indicator)}: {formatDbClass(hit.db_low, hit.db_high)} — {formatSqm(hit.overlap_sqm)} ={" "}
            {formatSharePct(hit.overlap_share_pct)} działki (mapa {hit.map_year})
          </li>
        ))}
      </ul>
    );
  }
  if (item.geology && item.geology.length > 0) {
    return (
      <ul data-testid="geology-values">
        {item.geology.map((hit, index) => (
          <li key={`${hit.layer}-${index}`}>
            {hit.layer_label}
            {Object.entries(hit.attributes)
              .filter(([, value]) => value !== null && value !== "")
              .map(([name, value]) => `; ${name}: ${value}`)
              .join("")}{" "}
            — {formatSqm(hit.overlap_sqm)} = {formatSharePct(hit.overlap_share_pct)} działki
          </li>
        ))}
      </ul>
    );
  }
  if (item.air_quality) {
    const air = item.air_quality;
    return (
      <div data-testid="air-values">
        <ul>
          {air.stations.map((station) => (
            <li key={station.station_id}>
              {station.name}
              {station.city ? `, ${station.city}` : ""} — {station.distance_km.toFixed(1).replace(".", ",")} km; indeks:{" "}
              {station.index_category ?? "brak indeksu"}
              {station.index_calculated_at ? ` (obliczony ${station.index_calculated_at})` : ""}
            </li>
          ))}
        </ul>
        <p className="result-preview">
          Stacje w promieniu {air.radius_km} km: {air.stations_in_radius}. {air.note}
        </p>
      </div>
    );
  }
  if (item.forest) {
    const forest = item.forest;
    return (
      <p>
        Las na działce:{" "}
        {forest.forest_on_parcel_sqm !== null && forest.forest_on_parcel_share_pct !== null
          ? `${formatSqm(forest.forest_on_parcel_sqm)} (${forest.forest_on_parcel_share_pct.toFixed(1).replace(".", ",")}% działki)`
          : "nie określono"}
        ; najbliższy las:{" "}
        {forest.nearest_forest_distance_m !== null ? `${Math.round(forest.nearest_forest_distance_m)} m` : "nie określono"}.
      </p>
    );
  }
  if (item.sunlight) {
    return (
      <div className="result-table-scroll" role="region" aria-label="Model nasłonecznienia">
        <table className="result-table">
          <caption>
            Model nasłonecznienia ({item.sunlight.model_version}), szerokość {item.sunlight.latitude_deg.toFixed(2).replace(".", ",")}°N
          </caption>
          <thead>
            <tr>
              <th scope="col">Dzień</th>
              <th scope="col">Długość dnia</th>
              <th scope="col">Słońce w południe</th>
              <th scope="col">Współczynnik nachylenia</th>
            </tr>
          </thead>
          <tbody>
            {item.sunlight.days.map((day) => (
              <tr key={day.date}>
                <td>
                  {day.label} ({day.date})
                </td>
                <td>{day.polar ?? formatHours(day.day_length_h)}</td>
                <td>{day.solar_noon_altitude_deg.toFixed(1).replace(".", ",")}°</td>
                <td>{formatRatio(day.tilt_ratio)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="result-preview">Założenia modelu: {item.sunlight.assumptions.join("; ")}.</p>
      </div>
    );
  }
  return null;
}

/**
 * Dodatkowe uwarunkowania (BK-805): macierz ośmiu klas. Klasy bez potwierdzonego kontraktu mają status „research” i są
 * wyłączone z wniosków; brak danych i awaria usługi nie oznaczają braku ograniczenia.
 */
export function AdditionalConstraints({ value }: { value: AdditionalConstraintsResult | null | undefined }) {
  const { categories, unknown } = additionalOrUnknown(value);
  return (
    <section className="result-section" aria-label="Dodatkowe uwarunkowania" data-testid="additional-constraints">
      <h3>Dodatkowe uwarunkowania (macierz ośmiu klas)</h3>
      {unknown && (
        <p className="manual-review" data-testid="additional-unknown">
          Zapis sprzed tej sekcji — dodatkowych uwarunkowań nie ustalono. Brak danych nie oznacza braku ograniczeń.
        </p>
      )}
      {categories.length > 0 && (
        <ul className="additional-list">
          {categories.map((item) => {
            const reason = additionalReasonLabel(item.reason_code);
            return (
              <li key={item.key} data-testid={`additional-${item.key}`} data-enablement={item.enablement}>
                <strong>{item.label}</strong> — {additionalStatusLabel(item.status)}
                {reason ? ` (${reason})` : ""}
                <Values item={item} />
                {item.warnings.map((warning) => (
                  <p className="manual-review" key={warning}>
                    {warning}
                  </p>
                ))}
                <details>
                  <summary>Źródło, kontrakt i ograniczenia</summary>
                  <dl>
                    <dt>Źródło</dt>
                    <dd>{item.source_description}</dd>
                    <dt>Jednostka i skala/czas</dt>
                    <dd>
                      {item.unit}; {item.scale_time}
                    </dd>
                    <dt>Kontrakt</dt>
                    <dd>{item.contract}</dd>
                    <dt>Licencja</dt>
                    <dd>{item.license}</dd>
                    <dt>Możliwość obliczenia</dt>
                    <dd>{item.computable}</dd>
                    <dt>Ograniczenia</dt>
                    <dd>{item.limitations}</dd>
                    <dt>Weryfikacja źródła</dt>
                    <dd>{item.verified_on}</dd>
                  </dl>
                </details>
              </li>
            );
          })}
        </ul>
      )}
      {value?.warnings.map((warning) => (
        <p className="manual-review" key={warning}>
          {warning}
        </p>
      ))}
      <p className="result-preview" role="note">
        {value?.interpretation_note ??
          "Dodatkowe uwarunkowania są informacją pomocniczą; klasy research nie zostały ocenione."}
      </p>
    </section>
  );
}
