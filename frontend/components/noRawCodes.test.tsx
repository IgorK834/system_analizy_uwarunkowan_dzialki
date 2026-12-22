/**
 * AU-302: test akceptacyjny „koniec surowych kodów”.
 *
 * Renderuje interfejs dla analiz z korpusu fixture'ów (zamrożone odpowiedzi `AnalyzeResponse` z `test/corpus`,
 * przypadki MPZP/kompletności/BDOT/terenu z `test/*Fixtures.ts`) oraz dla odpowiedzi ze WSZYSTKIMI kodami słownika
 * (typy ryzyka, przyczyny, statusy) i z kodami spoza słownika. W wyrenderowanym DOM (tekst oraz atrybuty
 * czytelne dla użytkownika: title, aria-label, alt, placeholder) nie może być dopasowania `[a-z]+_[a-z_]+`
 * (sprawdzamy także wielkie litery, np. `MPZP_ACT_FOUND`), kodu profilu `KPT-…` ani zapisu „GDOS”,
 * poza jawną, uzasadnioną listą dozwolonych tokenów.
 */
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PogFeatureInspector } from "@/components/PogFeatureInspector";
import { ResultPanel } from "@/components/ResultPanel";
import { getPogAreaSummary, getPogFeatureDetails } from "@/lib/api";
import { labelCategory } from "@/lib/labels";
import { INITIAL_TILE_ACTIVITY, derivePogLayerStatus } from "@/lib/pogLayerState";
import type { AnalyzeResponse, RiskResult, SectionQualityMatrix } from "@/lib/types";
import { BUILDINGS_CASES, POWER_LINES_CASES, ROAD_CASES } from "@/test/bdotFixtures";
import { GEOLOGY_CASES } from "@/test/geologyFixtures";
import { SOILS_CASES } from "@/test/soilsFixtures";
import { NUISANCES_CASES } from "@/test/nuisancesFixtures";
import { SPECIAL_ZONES_CASES } from "@/test/specialZonesFixtures";
import { HERITAGE_CASES } from "@/test/heritageFixtures";
import { COMPLETENESS_CASES } from "@/test/completenessFixtures";
import multizone from "@/test/corpus/multizone.json";
import project from "@/test/corpus/project.json";
import { buildAnalyzeResponse, buildQualityMatrix } from "@/test/fixtures";
import { MPZP_ACTS_CASES } from "@/test/mpzpActsFixtures";
import { buildAdditionalResult } from "@/test/additionalFixtures";
import { buildAccessibilityResult, buildPermitsResult } from "@/test/optionalFixtures";
import { buildPogState, buildZoneHit } from "@/test/pogFixtures";
import { FLAT_TERRAIN, NO_COVERAGE_TERRAIN, TIMEOUT_TERRAIN, buildRelief, buildTerrain } from "@/test/terrainFixtures";

vi.mock("@/lib/api", () => ({
  getPogFeatureDetails: vi.fn(),
  getPogAreaSummary: vi.fn(),
}));

const RAW_CODE = /[A-Za-z]+_[A-Za-z_]+/;
const PROFILE_CODE = /KPT-[A-Z-]+/;
const GDOS_WITHOUT_DIACRITIC = /\bGDOS\b(?!\.)/;

/**
 * Jawna lista dozwolonych tokenów (każdy z uzasadnieniem). Nic poza nią nie może przypominać surowego kodu.
 */
const ALLOWED_TOKENS: ReadonlyArray<{ pattern: RegExp; why: string }> = [
  {
    pattern: /^\(?DTM_PL-KRON86-NH_TIFF\b/,
    why: "Identyfikator pokrycia WCS GUGiK cytowany dosłownie jako dowód pochodzenia rastra (tak nazywa się zasób w usłudze).",
  },
];

function userVisibleStrings(container: HTMLElement): string[] {
  const values: string[] = [];
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) values.push(walker.currentNode.textContent ?? "");
  for (const element of container.querySelectorAll("[title],[aria-label],[alt],[placeholder]")) {
    for (const attribute of ["title", "aria-label", "alt", "placeholder"]) {
      const value = element.getAttribute(attribute);
      if (value) values.push(value);
    }
  }
  return values;
}

function violations(container: HTMLElement): string[] {
  const found: string[] = [];
  for (const value of userVisibleStrings(container)) {
    for (const token of value.split(/\s+/)) {
      const clean = token.replace(/[.,;:]+$/, "");
      if (ALLOWED_TOKENS.some((entry) => entry.pattern.test(clean))) continue;
      if (RAW_CODE.test(clean) || PROFILE_CODE.test(clean) || GDOS_WITHOUT_DIACRITIC.test(clean)) {
        found.push(clean);
      }
    }
  }
  return [...new Set(found)];
}

function hydrate(response: AnalyzeResponse): AnalyzeResponse {
  // Zamrożony korpus pochodzi sprzed pól `nearest_distance_m` / `proximities` sekcji ryzyka.
  const copy = JSON.parse(JSON.stringify(response)) as AnalyzeResponse;
  for (const section of copy.risk_sections ?? []) {
    (section as { nearest_distance_m?: number | null }).nearest_distance_m ??= null;
    (section as { proximities?: unknown[] }).proximities ??= [];
  }
  return copy;
}

const CORPUS = {
  multizone: hydrate((multizone as unknown as { response: AnalyzeResponse }).response),
  project: hydrate((project as unknown as { response: AnalyzeResponse }).response),
};

function renderViolations(result: AnalyzeResponse): string[] {
  const { container, unmount } = render(<ResultPanel result={result} map={null} />);
  const found = violations(container);
  unmount();
  return found;
}

function riskFor(code: string): RiskResult {
  return {
    risk_type: code,
    description: "Opis ryzyka z backendu.",
    geometry_geojson: null,
    source: null,
  } as unknown as RiskResult;
}

function matrixWithAllReasons(): SectionQualityMatrix {
  const matrix = buildQualityMatrix();
  const reasons = Object.keys(labelCategory("reason"));
  matrix.sections = matrix.sections.map((row, index) => ({
    ...row,
    reason_codes: reasons.filter((_, position) => position % matrix.sections.length === index),
    source_id: "pog_app",
    source_name: "pog_app",
  }));
  matrix.sections[0] = { ...matrix.sections[0], reason_codes: [...matrix.sections[0].reason_codes, "KOD_SPOZA_SLOWNIKA"] };
  return matrix;
}

describe("brak surowych kodów w interfejsie (AU-302)", () => {
  it.each(Object.entries(CORPUS))("korpus %s: 0 surowych kodów i brak „GDOS”", (_name, response) => {
    expect(renderViolations(response)).toEqual([]);
  });

  it("korpus z macierzą jakości, ze wszystkimi kodami przyczyn i kodem spoza słownika", () => {
    const result = { ...CORPUS.multizone, section_quality: matrixWithAllReasons() };
    expect(renderViolations(result)).toEqual([]);
  });

  it.each(Object.entries(MPZP_ACTS_CASES))("stan MPZP %s", (_name, value) => {
    expect(renderViolations({ ...CORPUS.multizone, ...value } as AnalyzeResponse)).toEqual([]);
  });

  it.each(Object.entries(COMPLETENESS_CASES))("kompletność %s", (_name, completeness) => {
    expect(renderViolations({ ...CORPUS.multizone, completeness } as AnalyzeResponse)).toEqual([]);
  });

  it("odpowiedź bez paska kompletności pokazuje etykietę statusu, nie kod", () => {
    expect(renderViolations(buildAnalyzeResponse({ status: "waiting_for_zone_symbol" as never }))).toEqual([]);
  });

  it("teren: pomiar, spadek, klasy, ekspozycja, brak pokrycia i błąd usługi", () => {
    const terrains = [buildTerrain({ relief: buildRelief() }), FLAT_TERRAIN, NO_COVERAGE_TERRAIN, TIMEOUT_TERRAIN];
    for (const terrain of terrains) {
      expect(renderViolations({ ...CORPUS.multizone, terrain })).toEqual([]);
    }
  });

  it("każdy typ ryzyka i forma ochrony ze słownika oraz nieznane kody", () => {
    const codes = [
      ...Object.keys(labelCategory("risk_type")),
      ...Object.keys(labelCategory("protection_type")),
      "obszar_chroniony_nowy",
      "nature_protection_x",
    ];
    expect(renderViolations({ ...CORPUS.multizone, risks: codes.map(riskFor) })).toEqual([]);
  });

  it("sekcje ryzyka niedostępne z kodami przyczyn (także spoza słownika) i ostrzeżenia", () => {
    const all = Object.keys(labelCategory("reason"));
    // Dwie sekcje na odpowiedź (klucze list muszą być unikalne): każda przyczyna trafia do jednej z nich.
    const reasons = [...all.filter((_, index) => index % 9 === 0), "ISOK_TIMEOUT"];
    const warnings = [...all, "ISOK_TIMEOUT"].map((code) => ({
      code,
      message: "Komunikat ostrzeżenia.",
      severity: "warning",
      source_name: "mpzp",
    }));
    for (let index = 0; index < reasons.length; index += 2) {
      const risk_sections = [0, 1].map((offset) => ({
        ...(CORPUS.multizone.risk_sections?.[offset] as object),
        status: "unavailable",
        reason_code: reasons[index + offset] ?? "ISOK_TIMEOUT",
      }));
      const result = { ...CORPUS.multizone, risk_sections, warnings } as unknown as AnalyzeResponse;
      expect(renderViolations(result)).toEqual([]);
    }
  });

  it("źródła o surowych nazwach (REJESTR_URBANISTYCZNY_WMS, pog_app, NMT_WCS) i nieznane", () => {
    const names = ["REJESTR_URBANISTYCZNY_WMS", "REJESTR_URBANISTYCZNY_WFS", "pog_app", "NMT_WCS", "nowe_zrodlo_bez_etykiety", "POG_APP_VECTOR"];
    const sources = names.map((source_name) => ({
      source_name,
      source_url: null,
      fetched_at: null,
      confidence: 0.9,
      manual_review_required: false,
      response_status: 200,
    }));
    expect(renderViolations({ ...CORPUS.multizone, sources } as unknown as AnalyzeResponse)).toEqual([]);
  });

  it("sekcje opcjonalne: BDOT, dostępność, pozwolenia i ograniczenia dodatkowe", () => {
    const result = buildAnalyzeResponse({
      road_context: ROAD_CASES.available,
      neighbour_buildings: BUILDINGS_CASES.available,
      power_lines: POWER_LINES_CASES.available,
      heritage: HERITAGE_CASES.partial,
      geology: GEOLOGY_CASES.partial,
      soils: SOILS_CASES.partial,
      special_zones: SPECIAL_ZONES_CASES.partial,
      nuisances: NUISANCES_CASES.partial,
      accessibility: buildAccessibilityResult(),
      permits: buildPermitsResult(),
      additional: buildAdditionalResult(),
    } as Partial<AnalyzeResponse>);
    expect(renderViolations(result)).toEqual([]);
  });

  it("inspektor POG: profile spoza słownika nie pokazują kodu KPT (szczegóły niedostępne)", async () => {
    vi.mocked(getPogFeatureDetails).mockReset().mockRejectedValue(new Error("503"));
    vi.mocked(getPogAreaSummary).mockReset().mockRejectedValue(new Error("503"));
    const hit = buildZoneHit({ primary_profiles: "KPT-MPZP-XX,KPT-MPZP-U" });
    const layerStatus = derivePogLayerStatus({
      state: { status: "available", state: buildPogState(), checkedAt: "2026-09-28T10:00:00Z" },
      tiles: { ...INITIAL_TILE_ACTIVITY, sourceLoaded: true, anyTileLoaded: true },
      viewport: [18.52, 54.42, 18.58, 54.46],
    });
    const { container, findByText, unmount } = render(
      <PogFeatureInspector
        query={{ lon: 18.55, lat: 54.45, stateId: 42, queried: true, hits: [hit] }}
        layerStatus={layerStatus}
        statusFilter="all"
        statusFilterLabel="Wszystkie akty"
        onAnalyze={() => undefined}
        onClose={() => undefined}
      />,
    );
    await findByText(/teren usług/);
    expect(violations(container)).toEqual([]);
    unmount();
  });
});
