import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AdditionalConstraints } from "@/components/AdditionalConstraints";
import { buildAdditionalResult } from "@/test/additionalFixtures";

describe("AdditionalConstraints", () => {
  it("pokazuje wszystkie osiem klas; klasy research są wyłączone z wniosków", () => {
    render(<AdditionalConstraints value={buildAdditionalResult()} />);
    for (const key of ["noise", "air_quality", "geology", "hydrogeology", "soils", "forests", "sunlight", "landslides"]) {
      expect(screen.getByTestId(`additional-${key}`)).toBeInTheDocument();
    }
    const noise = screen.getByTestId("additional-noise");
    expect(noise).toHaveAttribute("data-enablement", "research");
    expect(noise).toHaveTextContent("research — poza wnioskami");
    expect(noise).toHaveTextContent("brak oceny nie oznacza braku ograniczenia");
    expect(screen.getByTestId("additional-landslides")).toHaveTextContent("research");
  });

  it("hydrogeologia: numer, nazwa, ranga, stan, rok, powierzchnia, udział i głębokość", () => {
    render(<AdditionalConstraints value={buildAdditionalResult()} />);
    const item = screen.getByTestId("additional-hydrogeology");
    expect(item).toHaveTextContent("GZWP udokumentowany nr 216 „Sandr Kurpie” (główny, udokumentowany, rok 1998)");
    expect(item).toHaveTextContent(/3\s?600 m² = 100,0% działki/);
    expect(item).toHaveTextContent("głębokość 2–10 m");
  });

  it("lasy i nasłonecznienie: wartości z jednostkami, założenia modelu i brak współczynnika jako „nie określono”", () => {
    render(<AdditionalConstraints value={buildAdditionalResult()} />);
    expect(screen.getByTestId("additional-forests")).toHaveTextContent(/Las na działce: 400 m² \(40,0% działki\); najbliższy las: 120 m/);
    const sunlight = screen.getByTestId("additional-sunlight");
    const table = within(sunlight).getByRole("table");
    expect(table).toHaveTextContent("16 h 47 min");
    expect(table).toHaveTextContent("7 h 42 min");
    expect(table).toHaveTextContent("0,97");
    expect(table).toHaveTextContent("nie określono"); // zimowy współczynnik null
    expect(sunlight).toHaveTextContent("Założenia modelu: bezchmurne niebo; brak zacienienia przez otoczenie");
  });

  it("źródło, kontrakt, licencja i ograniczenia są w rozwijanym panelu każdej klasy", () => {
    render(<AdditionalConstraints value={buildAdditionalResult()} />);
    const details = within(screen.getByTestId("additional-hydrogeology")).getByText("Źródło, kontrakt i ograniczenia").closest("details") as HTMLElement;
    expect(details).toHaveTextContent("potwierdzony");
    expect(details).toHaveTextContent("brak warunków");
    expect(details).toHaveTextContent("nie jest decyzją");
    expect(details).toHaveTextContent("2026-11-04");
  });

  it("niedostępność i brak danych nie są brakiem ograniczenia, a brak sekcji to „nie ustalono”", () => {
    const base = buildAdditionalResult();
    const failed = {
      ...base,
      categories: base.categories.map((item) =>
        item.key === "hydrogeology"
          ? { ...item, status: "unavailable" as const, reason_code: "ADDITIONAL_SERVICE_TIMEOUT", hydrogeology: [], warnings: ["Nie sprawdzono warstw: LZWP"] }
          : item,
      ),
    };
    const { rerender } = render(<AdditionalConstraints value={failed} />);
    const item = screen.getByTestId("additional-hydrogeology");
    expect(item).toHaveTextContent("usługa niedostępna (usługa źródłowa nie odpowiedziała w limicie czasu)");
    expect(item).toHaveTextContent("Nie sprawdzono warstw: LZWP");
    expect(item).not.toHaveTextContent("brak przecięcia");
    rerender(<AdditionalConstraints value={null} />);
    expect(screen.getByTestId("additional-unknown")).toHaveTextContent("Brak danych nie oznacza braku ograniczeń");
    expect(screen.queryByTestId("additional-noise")).not.toBeInTheDocument();
  });

  it("sprawdzone „brak przecięcia” jest odrębnym stanem od awarii", () => {
    const base = buildAdditionalResult();
    const none = {
      ...base,
      categories: base.categories.map((item) =>
        item.key === "hydrogeology" ? { ...item, status: "no_match" as const, hydrogeology: [] } : item,
      ),
    };
    render(<AdditionalConstraints value={none} />);
    expect(screen.getByTestId("additional-hydrogeology")).toHaveTextContent("brak przecięcia");
  });

  it("hałas, geologia i jakość powietrza: klasy, udziały, stacje — jako kontekst, nie wartość dla działki", () => {
    const base = buildAdditionalResult();
    const result = {
      ...base,
      categories: base.categories.map((item) => {
        if (item.key === "noise")
          return {
            ...item, enablement: "enabled" as const, status: "available" as const, reason_code: null, value_kind: "vector_intersection" as const,
            noise: [{ source_kind: "agg_road", source_label: "aglomeracja — ruch drogowy", indicator: "Lden" as const, scope: "agglomeration" as const, db_low: 70, db_high: 74, map_year: 2017, overlap_sqm: 400, overlap_share_pct: 100 }],
          };
        if (item.key === "geology")
          return {
            ...item, enablement: "enabled" as const, status: "available" as const, reason_code: null, value_kind: "vector_intersection" as const,
            geology: [{ layer: "soil_series", layer_label: "Serie gruntów na głębokości 2 m p.p.t.", atlas: "Atlas Krakowa", attributes: { "seria gruntów": "grunty antropogeniczne, nierozdzielone", przydatność: "małokorzystne", "symbol serii": null }, overlap_sqm: 3600, overlap_share_pct: 100 }],
          };
        if (item.key === "air_quality")
          return {
            ...item, enablement: "enabled" as const, status: "available" as const, reason_code: null, value_kind: "point_context" as const,
            air_quality: { stations: [{ station_id: 400, name: "Kraków, Aleja Krasińskiego", city: "Kraków", distance_km: 1.234, index_category: null, index_calculated_at: "2026-11-05 10:20:21", pollutant_categories: {} }], radius_km: 25, stations_in_radius: 4, note: "Stacja pomiarowa to punkt, a indeks to stan z chwili odczytu — nie wartość dla działki ani średnia roczna." },
          };
        return item;
      }),
    };
    render(<AdditionalConstraints value={result} />);
    expect(screen.getByTestId("noise-values")).toHaveTextContent("aglomeracja — ruch drogowy, Lden (doba): 70–74 dB — 400 m² = 100,0% działki (mapa 2017)");
    const geology = screen.getByTestId("geology-values");
    expect(geology).toHaveTextContent("seria gruntów: grunty antropogeniczne, nierozdzielone");
    expect(geology).toHaveTextContent("przydatność: małokorzystne");
    expect(geology).not.toHaveTextContent("symbol serii"); // brak wartości nie jest pokazywany jako pusta wartość
    const air = screen.getByTestId("air-values");
    expect(air).toHaveTextContent("Kraków, Aleja Krasińskiego, Kraków — 1,2 km; indeks: brak indeksu");
    expect(air).toHaveTextContent("nie wartość dla działki");
    expect(air).toHaveTextContent("Stacje w promieniu 25 km: 4");
  });

  it("brak zasięgu atlasu i brak stacji mają własne komunikaty, a klasa hałasu bez granicy nie jest 0 dB", () => {
    const base = buildAdditionalResult();
    const result = {
      ...base,
      categories: base.categories.map((item) =>
        item.key === "geology"
          ? { ...item, enablement: "enabled" as const, status: "no_coverage" as const, reason_code: "ADDITIONAL_NO_COVERAGE" }
          : item.key === "air_quality"
            ? { ...item, enablement: "enabled" as const, status: "no_match" as const, reason_code: "ADDITIONAL_NO_STATION_IN_RADIUS" }
            : item,
      ),
    };
    render(<AdditionalConstraints value={result} />);
    expect(screen.getByTestId("additional-geology")).toHaveTextContent("brak pokrycia (działka leży poza zasięgiem źródła");
    expect(screen.getByTestId("additional-air_quality")).toHaveTextContent("nie oznacza czystego powietrza");
  });
});
