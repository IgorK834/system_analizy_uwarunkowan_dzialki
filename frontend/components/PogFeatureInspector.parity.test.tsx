/**
 * Parytet inspektora POG z kartą strefy wg urzędowych odpowiedzi Rejestru Urbanistycznego (issue 335).
 *
 * Dane wejściowe (`ru-inspector-parity-bielsko.json`) generuje backend z zamrożonych odpowiedzi WFS `app-pog` dla pięciu
 * punktów w Bielsku-Białej (JPT 246101): `tile` to atrybuty kafla, `details` — odpowiedź `GET …/features/{id}`, a
 * `official` — wartości odczytane wprost z XML RU. Test sprawdza, że inspektor pokazuje komplet pól karty: oznaczenie i
 * nazwę, cztery wskaźniki, profile podstawowe i dodatkowe, uchwałę z odnośnikiem, datę publikacji i „obowiązuje od”.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PogFeatureInspector } from "@/components/PogFeatureInspector";
import { getPogAreaSummary, getPogFeatureDetails } from "@/lib/api";
import { label as codeLabel, labelCategory } from "@/lib/labels";
import { INITIAL_TILE_ACTIVITY, derivePogLayerStatus } from "@/lib/pogLayerState";
import type { PogFeatureDetails, PogInspectorHit, PogZoneTileProperties } from "@/lib/types";
import parity from "@/test/fixtures/ru-inspector-parity-bielsko.json";
import { buildPogState, buildZoneHit } from "@/test/pogFixtures";

vi.mock("@/lib/api", () => ({
  getPogFeatureDetails: vi.fn(),
  getPogAreaSummary: vi.fn(),
}));

const detailsMock = vi.mocked(getPogFeatureDetails);
const NUMBER = new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 2 });
const STATUS = derivePogLayerStatus({
  state: { status: "available", state: buildPogState(), checkedAt: "2026-12-19T10:00:00Z" },
  tiles: { ...INITIAL_TILE_ACTIVITY, sourceLoaded: true, anyTileLoaded: true },
  viewport: [19.0, 49.8, 19.1, 49.85],
});

function zoneHit(tile: Record<string, unknown>): PogInspectorHit {
  // Atrybut `null` nie występuje w kaflu MVT (jest pomijany) — tak samo jak w produkcji.
  const properties = Object.fromEntries(
    Object.entries(tile).filter(([, value]) => value !== null),
  ) as unknown as PogZoneTileProperties;
  return { ...buildZoneHit({}, Number(tile.pk)), properties } as PogInspectorHit;
}

function renderZone(hit: PogInspectorHit) {
  return render(
    <PogFeatureInspector
      query={{ lon: 19.05, lat: 49.82, stateId: 42, queried: true, hits: [hit] }}
      layerStatus={STATUS}
      statusFilter="all"
      statusFilterLabel="Wszystkie akty"
      onAnalyze={() => undefined}
      onClose={() => undefined}
    />,
  );
}

function plDate(iso: string): string {
  const [year, month, day] = iso.split("-");
  return `${day}.${month}.${year}`;
}

describe("inspektor POG: parytet z kartą strefy wg RU (Bielsko-Biała, 5 punktów)", () => {
  beforeEach(() => {
    detailsMock.mockReset();
    vi.mocked(getPogAreaSummary).mockReset().mockReturnValue(new Promise(() => undefined));
  });

  it("fixtura pochodzi z pięciu punktów i jednej uchwały", () => {
    expect(parity.cases).toHaveLength(5);
    expect(new Set(parity.cases.map((item) => item.details.act.resolution_number))).toEqual(new Set(["XXV/529/2026"]));
    expect(Object.keys(parity.manifest_sha256).length).toBeGreaterThanOrEqual(7);
  });

  it.each(parity.cases.map((item) => [item.point, item] as const))("%s: komplet pól karty", async (_point, item) => {
    detailsMock.mockResolvedValueOnce(item.details as unknown as PogFeatureDetails);
    renderZone(zoneHit(item.tile));
    const zone = screen.getByTestId("pog-inspector-zone");
    const { official } = item;

    // Nazwa i oznaczenie strefy.
    expect(within(zone).getByRole("heading")).toHaveTextContent(`${official.designation}: `);
    expect(within(zone).getByRole("heading")).toHaveTextContent(official.zone_name);

    // Uchwała z numerem i datą, „obowiązuje od”, data publikacji — w jednej linii nagłówka.
    const line = await within(zone).findByTestId("pog-inspector-act-line");
    expect(line).toHaveTextContent(
      `Uchwała ${official.act.resolution_number} z dnia ${plDate(official.act.resolution_date)} · ` +
        `obowiązuje od ${plDate(official.act.valid_from)} · opublikowano ${plDate(official.act.publish_date)}`,
    );

    // Cztery wskaźniki z jednostkami; brak wartości w źródle to „brak danych”, nigdy 0.
    const expected = {
      max_overground_floor_area_ratio: official.max_overground_floor_area_ratio,
      max_building_height_m: official.max_building_height_m,
      max_building_coverage_pct: official.max_building_coverage_pct,
      min_biologically_active_pct: official.min_biologically_active_pct,
    };
    const units = {
      max_overground_floor_area_ratio: "",
      max_building_height_m: " m",
      max_building_coverage_pct: "%",
      min_biologically_active_pct: "%",
    };
    for (const [name, value] of Object.entries(expected)) {
      expect(within(zone).getByTestId(`pog-inspector-${name}`).textContent).toBe(
        value === null ? "brak danych" : `${NUMBER.format(value)}${units[name as keyof typeof units]}`,
      );
    }

    // Profile podstawowe i dodatkowe jako etykiety, w kolejności źródła.
    expect(within(zone).getByTestId("pog-inspector-primary-profiles").textContent).toBe(official.primary_profiles.join("; "));
    expect(within(zone).getByTestId("pog-inspector-additional-profiles").textContent).toBe(
      official.additional_profiles.join("; "),
    );

    // Odnośnik do uchwały i dziennik urzędowy.
    expect(within(zone).getByRole("link", { name: "Tekst uchwały" })).toHaveAttribute("href", official.act.document_link);
    expect(within(zone).getByTestId("pog-inspector-journal")).toHaveTextContent(official.act.official_journal);
    expect(within(zone).getByText(/Plan ogólny Bielska-Białej/)).toBeInTheDocument();
    expect(zone.textContent).not.toMatch(/KPT-/);
  });
});

describe("inspektor POG: brak surowych kodów KPT-* (issue 335)", () => {
  const CODES = Object.keys(labelCategory("profile"));

  beforeEach(() => {
    detailsMock.mockReset();
    vi.mocked(getPogAreaSummary).mockReset().mockReturnValue(new Promise(() => undefined));
  });

  it("słownik zawiera 42 kody z urzędowych odpowiedzi RU, każdy z czytelną etykietą", () => {
    expect(CODES.length).toBeGreaterThanOrEqual(42);
    for (const code of CODES) {
      expect(code).toMatch(/^KPT-MPZP-/);
      expect(codeLabel("profile", code)).toMatch(/^teren /);
    }
  });

  it("szczegóły dostępne, ale bez etykiet w danych: wszystkie kody pokazane słownikiem", async () => {
    const base = parity.cases[0].details as unknown as PogFeatureDetails;
    const profiles = CODES.map((code) => ({ code, label: null, dictionary_source: "KPT" }));
    detailsMock.mockResolvedValueOnce({ ...base, primary_profiles: profiles, additional_profiles: profiles });
    renderZone(zoneHit({ ...parity.cases[0].tile, primary_profiles: CODES.join(",") }));
    const zone = screen.getByTestId("pog-inspector-zone");
    await waitFor(() => expect(within(zone).getByTestId("pog-inspector-act-line")).toBeInTheDocument());
    expect(zone.textContent).not.toMatch(/KPT-/);
    for (const code of CODES) expect(zone.textContent).toContain(codeLabel("profile", code));
  });

  it("szczegóły niedostępne: kody z kafla zamienione na etykiety słownika", async () => {
    detailsMock.mockRejectedValueOnce(new Error("503"));
    renderZone(zoneHit({ ...parity.cases[0].tile, primary_profiles: CODES.join(","), additional_profiles: CODES.join(",") }));
    const zone = screen.getByTestId("pog-inspector-zone");
    await screen.findByText(/Szczegóły niedostępne/);
    expect(zone.textContent).not.toMatch(/KPT-/);
    for (const code of CODES) expect(zone.textContent).toContain(codeLabel("profile", code));
  });

  it("brak profili w danych to „brak danych”, a brak daty publikacji jest nazwany wprost", async () => {
    const base = parity.cases[0].details as unknown as PogFeatureDetails;
    detailsMock.mockResolvedValueOnce({ ...base, act: { ...base.act, ru_publish_date: null } });
    const tile = { ...parity.cases[0].tile, primary_profiles: null, additional_profiles: null };
    renderZone(zoneHit(tile));
    const zone = screen.getByTestId("pog-inspector-zone");
    expect(within(zone).getByTestId("pog-inspector-additional-profiles")).toHaveTextContent("brak danych");
    expect(await within(zone).findByTestId("pog-inspector-published")).toHaveTextContent("opublikowano: brak danych");
  });
});
