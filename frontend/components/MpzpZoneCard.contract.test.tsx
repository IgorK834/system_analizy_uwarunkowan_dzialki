import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MpzpZoneCard } from "@/components/MpzpZoneCard";
import type {
  MpzpDescriptiveProvision,
  MpzpParameterStatus,
  MpzpStatedValue,
  MpzpZoneResult,
} from "@/lib/types";

const CATALOG = [
  "max_building_height_m",
  "max_storeys",
  "max_building_coverage_percent",
  "min_biologically_active_percent",
  "min_intensity",
  "max_intensity",
  "roof_angle_min_deg",
  "roof_angle_max_deg",
  "setback_m",
];

function missing(parameter: string, overrides: Partial<MpzpParameterStatus> = {}): MpzpParameterStatus {
  return {
    parameter,
    api_field: null,
    status: "not_stated_in_text",
    reason_code: "NOT_IN_SECTION_OR_REFERENCED_TEXT",
    reason: "Sekcja strefy została znaleziona i przeczytana, a parametru w niej nie ma.",
    values: [],
    basis_quote: "z podstawowym przeznaczeniem na plac miejski",
    basis_page_number: 87,
    references_followed: false,
    manual_review_required: false,
    ...overrides,
  };
}

function value(overrides: Partial<MpzpStatedValue>): MpzpStatedValue {
  return {
    value: 6,
    unit: "m",
    raw_value: null,
    quote: "dla dachu płaskiego 6 m",
    page_number: 4,
    conditions: [],
    value_kind: "unconditional",
    scope_kind: "zone_section",
    manual_review_required: false,
    review_status: null,
    parameter_index: 0,
    ...overrides,
  };
}

function provision(overrides: Partial<MpzpDescriptiveProvision>): MpzpDescriptiveProvision {
  return {
    kind: "primary_use",
    text: "plac miejski",
    quote: "z podstawowym przeznaczeniem na plac miejski",
    page_number: 87,
    legal_unit_id: null,
    conditions: [],
    scope_kind: "zone_section",
    manual_review_required: false,
    review_status: null,
    parameter_index: 0,
    ...overrides,
  };
}

function zone(overrides: Partial<MpzpZoneResult> = {}): MpzpZoneResult {
  return {
    zone_symbol: "KP.1",
    primary_use: null,
    supplementary_use: null,
    max_building_height_m: null,
    max_floors: null,
    min_biologically_active_pct: null,
    max_floor_area_ratio: null,
    min_floor_area_ratio: null,
    max_building_coverage_pct: null,
    intersection_area_sqm: null,
    intersection_pct: null,
    is_dominant: false,
    source: {
      source_name: "MPZP_BIP",
      source_url: null,
      fetched_at: "2026-11-20T08:00:00Z",
      response_status: null,
      confidence: 0.8,
      manual_review_required: false,
    },
    assignment_method: "document_candidate",
    parameters: [],
    manual_review_required: false,
    ...overrides,
  };
}

describe("MpzpZoneCard — kontrakt stanu parametrów (ADR-035)", () => {
  it("pokazuje ustalenia opisowe z cytatem i stroną oraz jawny powód braku wskaźników", () => {
    render(
      <ul>
        <MpzpZoneCard
          zone={zone({
            contract_version: "1.0",
            descriptive_provisions: [
              provision({}),
              provision({
                kind: "prohibition",
                text: "zakaz lokalizacji nowej zabudowy",
                quote: "zakaz lokalizacji nowej zabudowy",
                page_number: 88,
              }),
            ],
            parameter_statuses: CATALOG.map((name) => missing(name)),
          })}
        />
      </ul>,
    );

    const provisions = screen.getByTestId("descriptive-provisions");
    expect(within(provisions).getByText("Przeznaczenie podstawowe")).toBeInTheDocument();
    expect(within(provisions).getByText("Zakaz")).toBeInTheDocument();
    expect(within(provisions).getByText(/zakaz lokalizacji nowej zabudowy/, { selector: "blockquote" })).toBeInTheDocument();
    expect(within(provisions).getByText(/str\. 88/)).toBeInTheDocument();

    const statuses = screen.getByTestId("parameter-statuses");
    expect(within(statuses).getByText(/0 z wartością, 9 bez wartości/)).toBeInTheDocument();
    const row = within(statuses).getByText("Maksymalna wysokość zabudowy").closest("tr") as HTMLElement;
    expect(row).toHaveAttribute("data-status", "not_stated_in_text");
    expect(within(row).getByText("nie podano w tekście sekcji strefy")).toBeInTheDocument();
    expect(within(row).getByTestId("missing-reason")).toHaveTextContent("Sekcja strefy została znaleziona");
    expect(within(row).getByTestId("status-basis")).toHaveTextContent("str. 87");
  });

  it("pokazuje kilka wartości z warunkami jako osobne wartości, nie jako sprzeczność", () => {
    render(
      <ul>
        <MpzpZoneCard
          zone={zone({
            contract_version: "1.0",
            parameter_statuses: [
              {
                ...missing("max_building_height_m"),
                status: "stated",
                reason_code: "CONDITIONAL_VALUES_ONLY",
                reason: "Uchwała podaje wartości zależne od warunków; nie ma jednej wartości dla całej strefy.",
                basis_quote: null,
                basis_page_number: null,
                values: [
                  value({
                    value: 6,
                    value_kind: "conditional",
                    conditions: [{ kind: "roof_type", label: "dach płaski", quote: "dla dachu płaskiego" }],
                  }),
                  value({
                    value: 9,
                    value_kind: "conditional",
                    parameter_index: 1,
                    conditions: [{ kind: "roof_type", label: "dach stromy", quote: "dla dachu stromego" }],
                  }),
                ],
              },
            ],
          })}
        />
      </ul>,
    );

    const row = screen.getByText("Maksymalna wysokość zabudowy").closest("tr") as HTMLElement;
    const items = within(row).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("6 m — dach płaski");
    expect(items[1]).toHaveTextContent("9 m — dach stromy");
    expect(within(row).getByText("podano w uchwale")).toBeInTheDocument();
    expect(within(row).queryByText(/sprzecz/i)).not.toBeInTheDocument();
  });

  it("odróżnia „nie sprawdzono” i „nierozstrzygnięte” od braku w tekście i oznacza ustalenia spoza sekcji", () => {
    render(
      <ul>
        <MpzpZoneCard
          zone={zone({
            contract_version: "1.0",
            descriptive_provisions: [provision({ scope_kind: "general_clause", manual_review_required: true })],
            parameter_statuses: [
              missing("max_building_height_m", {
                status: "not_checked",
                reason_code: "SCANNED_NO_OCR",
                reason: "Dokument jest skanem bez czytelnej warstwy tekstowej.",
                basis_quote: null,
                basis_page_number: null,
              }),
              missing("max_storeys", {
                status: "unresolved",
                reason_code: "SECTION_UNCERTAIN",
                reason: "Parser nie rozstrzygnął, która sekcja dotyczy strefy.",
                basis_quote: null,
                basis_page_number: null,
              }),
            ],
          })}
        />
      </ul>,
    );

    expect(screen.getByText("nie sprawdzono")).toBeInTheDocument();
    expect(screen.getByText("nierozstrzygnięte")).toBeInTheDocument();
    expect(screen.queryByTestId("status-basis")).not.toBeInTheDocument();
    expect(screen.getByTestId("provision-outside-section")).toBeInTheDocument();
    expect(screen.getByTestId("provision-review")).toBeInTheDocument();
  });

  it("odpowiedź sprzed kontraktu wygląda jak dotąd (bez list stanu i ustaleń)", () => {
    render(
      <ul>
        <MpzpZoneCard zone={zone()} />
      </ul>,
    );
    expect(screen.queryByTestId("parameter-statuses")).not.toBeInTheDocument();
    expect(screen.queryByTestId("descriptive-provisions")).not.toBeInTheDocument();
  });
});
